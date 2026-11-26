"""Official domestic-traffic catalogues and bounded, receipted report downloads."""

import hashlib
import json
import logging
from dataclasses import asdict, dataclass
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, unquote, urlencode, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from optivoyage.data.public.sources import source_fingerprint

logger = logging.getLogger(__name__)
PORTAL = "https://www.dgca.gov.in/digigov-portal/"
ASSETS = "https://public-prd-dgca.s3.ap-south-1.amazonaws.com/"
MAX_BYTES = 150_000_000
TERMS = PORTAL + "jsp/dgca/footerLink/WebsitePolicy.jsp"


@dataclass(frozen=True, slots=True)
class ReportLink:
    """A portal-listed workbook, with observation month or annual totals year."""

    period: str
    kind: str
    path: str
    portal_page: str

    @property
    def url(self) -> str:
        """Resolve only domestic inventory paths to the portal's authorized asset host."""
        prefix = "jsp/dgca/InventoryList/dataReports/aviationDataStatistics/airTransport/domestic/"
        path = unquote(self.path)
        if not path.startswith(prefix) or ".." in path.split("/"):
            raise ValueError("Report must be a listed domestic DGCA inventory path")
        return ASSETS + quote(path.removeprefix("jsp/dgca/"), safe="/,")


class CatalogueRows(HTMLParser):
    """Read visible table rows and data-url links, ignoring commented-out records."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[tuple[str, list[str]]] = []
        self.text: list[str] = []
        self.links: list[str] = []
        self.active = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "tr":
            self.text, self.links, self.active = [], [], True
        values = dict(attrs)
        if self.active and tag == "a" and (link := values.get("data-url")):
            self.links.append(link)

    def handle_data(self, data: str) -> None:
        if self.active:
            self.text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "tr" and self.active:
            self.rows.append((" ".join(" ".join(self.text).split()), self.links.copy()))
            self.active = False


def catalogue_rows(html: str) -> list[tuple[str, list[str]]]:
    """Return visible row labels and linked paths from one official catalogue HTML table."""
    parser = CatalogueRows()
    parser.feed(html)
    return parser.rows


class ApprovedRedirects(HTTPRedirectHandler):
    def redirect_request(
        self, req: Request, fp: object, code: int, msg: str, headers: object, newurl: str
    ) -> Request | None:
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)  # type: ignore[arg-type]


def check_url(url: str) -> None:
    """Reject any URL outside HTTPS DGCA and the explicitly authorized asset hostname."""
    parsed = urlparse(url)
    if (
        parsed.scheme != "https"
        or parsed.hostname not in {"dgca.gov.in", "www.dgca.gov.in", urlparse(ASSETS).hostname}
        or parsed.username
        or parsed.password
        or parsed.port not in {None, 443}
    ):
        raise ValueError("URL is outside approved DGCA hosts")


def retrieve(
    root: Path,
    name: str,
    url: str,
    *,
    downloaded_on: date,
    portal_page: str,
    body: bytes | None = None,
) -> Path:
    """Save a response plus immutable URL/date/hash/size receipt within a 150 MB raw-root cap."""
    check_url(url)
    if Path(name).name != name:
        raise ValueError("Download name must be a basename")
    root.mkdir(parents=True, exist_ok=True)
    target, receipt = root / name, root / (name + ".receipt.json")
    identity = {
        "file": name,
        "url": url,
        "portal_page": portal_page,
        "request_body": body.decode() if body else None,
    }
    if target.exists():
        if not receipt.exists():
            raise FileExistsError(f"Unreceipted existing file: {target}")
        previous = json.loads(receipt.read_text(encoding="utf-8"))
        if any(
            previous.get(k) != v
            for k, v in (identity | source_fingerprint(target)).items()
            if k != "file"
        ):
            raise ValueError(f"Receipt mismatch: {target}")
        return target
    if receipt.exists():
        raise FileExistsError(f"Orphan receipt: {receipt}")
    occupied = sum(p.stat().st_size for p in root.rglob("*") if p.is_file())
    allowance = MAX_BYTES - occupied - 100_000
    partial = root / (name + ".part")
    if partial.exists():
        raise FileExistsError(f"Inspect the existing partial download before retrying: {partial}")
    try:
        with (
            build_opener(ApprovedRedirects()).open(Request(url, data=body), timeout=45) as response,
            partial.open("xb") as stream,
        ):
            headers = {
                "last_modified": response.headers.get("Last-Modified"),
                "etag": response.headers.get("ETag"),
            }
            size = 0
            while block := response.read(65_536):
                size += len(block)
                if size > allowance:
                    raise ValueError("DGCA raw downloads would exceed 150 MB")
                stream.write(block)
        partial.rename(target)
    finally:
        partial.unlink(missing_ok=True)
    receipt.write_text(
        json.dumps(
            identity
            | source_fingerprint(target)
            | headers
            | {
                "download_date": downloaded_on.isoformat(),
                "terms_url": TERMS,
                "attribution": "Directorate General of Civil Aviation, Government of India",
                "terms": "DGCA copyright policy: accurate reproduction with prominent attribution; third-party exclusions. Separate GODL-India grant unverified.",
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return target


def record_availability(root: Path) -> None:
    """Record S3 version timestamps only when HEAD ETag MD5 matches the downloaded workbook bytes."""
    for path in sorted([*root.glob("*.xlsx"), *root.glob("*.pdf")]):
        receipt = path.with_name(path.name + ".receipt.json")
        row = json.loads(receipt.read_text(encoding="utf-8"))
        if row.get("last_modified") and row.get("version_md5_verified"):
            continue
        check_url(row["url"])
        with build_opener(ApprovedRedirects()).open(
            Request(row["url"], method="HEAD"), timeout=30
        ) as response:
            etag = response.headers.get("ETag", "").strip('"')
            digest = hashlib.md5(path.read_bytes(), usedforsecurity=False).hexdigest()
            if etag != digest:
                raise ValueError(
                    f"Cannot verify current S3 version against downloaded bytes: {path.name}"
                )
            row.update(
                file=path.name,
                last_modified=response.headers.get("Last-Modified"),
                etag=etag,
                version_md5_verified=True,
            )
        receipt.write_text(json.dumps(row, indent=2) + "\n", encoding="utf-8")
    write_sources(root)


def content(root: Path, page: str, downloaded_on: date) -> str:
    """Fetch one portal-listed content page as raw JSON and return its embedded HTML."""
    parts = page.split("/")
    nested = len(parts) == 4
    rule, cid = parts[1:3] if nested else parts[:2]
    service = "fetchRulebookContentDtlsList" if nested and parts[0] != "yearly" else "getParentData"
    body = urlencode(
        {
            "screenId": "10000001",
            "actionVal": "viewStaticData",
            "requestType": "ApplicationRH",
            "ruleBookId": rule,
            "contentId": cid,
            "serviceName": service,
        }
    ).encode()
    path = retrieve(
        root,
        f"catalogue-{rule}-{cid}-{service}.json",
        PORTAL + "scan?",
        downloaded_on=downloaded_on,
        portal_page=PORTAL + "?page=" + page,
        body=body,
    )
    result = json.loads(path.read_text(encoding="utf-8"))
    if "contentText" in result:
        return str(result["contentText"])
    return str(result["ruleBookContentDtlsList"][0]["contentText"])


def discover(root: Path, *, downloaded_on: date, first_year: int = 2019) -> list[ReportLink]:
    """Discover monthly city-pair XLSX files and annual domestic totals from official year pages."""
    from calendar import month_name

    index = content(root, "259/4184/servicename", downloaded_on)
    reports: list[ReportLink] = []
    for label, links in catalogue_rows(index):
        if not links or not (year_text := label.split()[-1]).isdigit():
            continue
        year = int(year_text)
        if not first_year <= year <= downloaded_on.year:
            continue
        page = links[0]
        operators = content(root, page, downloaded_on)
        for name, paths in catalogue_rows(operators):
            if "Total Domestic" in name:
                for path in paths:
                    if path.lower().endswith(".xlsx"):
                        reports.append(
                            ReportLink(str(year), "total", path, PORTAL + "?page=" + page)
                        )
            if "Domestic City Pair" not in name or not paths:
                continue
            city_page = paths[0]
            html = content(root, city_page, downloaded_on)
            for month_label, month_paths in catalogue_rows(html):
                months = [
                    i for i in range(1, 13) if month_name[i][:3].lower() in month_label.lower()
                ]
                if len(months) != 1:
                    continue
                for path in month_paths:
                    if path.lower().endswith(".xlsx"):
                        reports.append(
                            ReportLink(
                                f"{year}-{months[0]:02d}",
                                "city_pair",
                                path,
                                PORTAL + "?page=" + city_page,
                            )
                        )
    keys = [(r.kind, r.period) for r in reports]
    if len(set(keys)) != len(keys):
        raise ValueError("Duplicate official month links require review")
    return sorted(reports, key=lambda r: (r.kind, r.period))


def download(root: Path, *, downloaded_on: date) -> list[dict[str, str]]:
    """Download each listed monthly XLSX and annual total, recording failures without imputing gaps."""
    inventory: list[dict[str, str]] = []
    try:
        for link in discover(root, downloaded_on=downloaded_on):
            name = f"{link.kind}-{link.period}.xlsx"
            entry = asdict(link) | {"url": link.url, "file": name, "status": "downloaded"}
            try:
                retrieve(
                    root, name, link.url, downloaded_on=downloaded_on, portal_page=link.portal_page
                )
            except HTTPError as exc:
                logger.warning("DGCA %s: HTTP %s", link.period, exc.code)
                entry["status"] = f"http_{exc.code}"
                entry["xlsx_status"] = entry["status"]
                page = link.portal_page.split("?page=")[1]
                for _, paths in catalogue_rows(content(root, page, downloaded_on)):
                    if link.path not in paths:
                        continue
                    for pdf in paths:
                        if not pdf.lower().endswith(".pdf"):
                            continue
                        alternate = ReportLink(link.period, link.kind, pdf, link.portal_page)
                        pdf_name = f"{link.kind}-{link.period}.pdf"
                        retrieve(
                            root,
                            pdf_name,
                            alternate.url,
                            downloaded_on=downloaded_on,
                            portal_page=link.portal_page,
                        )
                        entry.update(
                            file=pdf_name, url=alternate.url, path=pdf, status="downloaded"
                        )
            inventory.append(entry)
    finally:
        (root / "inventory.json").write_text(
            json.dumps(inventory, indent=2) + "\n", encoding="utf-8"
        )
        write_sources(root)
    return inventory


def write_sources(root: Path) -> None:
    """Rebuild the Markdown source manifest including prior catalogue evidence and all new receipts."""
    rows: list[dict[str, object]] = []
    if (old := root / "availability.json").exists():
        rows.extend(json.loads(old.read_text(encoding="utf-8"))["sources"])
    rows.extend(
        json.loads(p.read_text(encoding="utf-8")) | {"file": p.name.removesuffix(".receipt.json")}
        for p in sorted(root.glob("*.receipt.json"))
    )
    lines = [
        "# DGCA official source receipts",
        "",
        "Attribution: Directorate General of Civil Aviation, Government of India.",
        "",
        f"Terms: {TERMS}",
        "Accurate reproduction with prominent source attribution; third-party exclusions apply. Separate GODL-India grant unverified.",
        "",
        "Only portal-linked files on the authorized asset host are downloaded. Dates are retrieval dates, not historical publication dates.",
        "",
    ]
    for row in rows:
        lines += ["## " + str(row.get("file", Path(str(row["url"])).name)), ""]
        lines.extend(f"- {k}: {v}" for k, v in row.items())
        lines.append("")
    lines += [
        "Local outputs: inventory.json records listed months and failures; availability.json preserves the earlier host-boundary audit. Receipt JSON files and this manifest are generated provenance, not source observations.",
        "",
    ]
    (root / "SOURCES.md").write_text("\n".join(lines), encoding="utf-8")
