"""Bounded, allowlisted data downloads with immutable source receipts."""

import hashlib
import json
from datetime import date
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

HOTELS_URL = (
    "https://raw.githubusercontent.com/rfordatascience/tidytuesday/"
    "master/data/2020/2020-02-11/hotels.csv"
)
HOTELS_CITATION = (
    "Antonio, N., de Almeida, A., & Nunes, L. (2019). Hotel booking demand datasets. "
    "Data in Brief 22, 41-49. https://doi.org/10.1016/j.dib.2018.11.126"
)
MAX_DOWNLOAD_BYTES = 300_000_000


class _ApprovedRedirects(HTTPRedirectHandler):
    def redirect_request(
        self,
        req: Request,
        fp: object,
        code: int,
        msg: str,
        headers: object,
        newurl: str,
    ) -> Request | None:
        target = urlparse(newurl)
        if target.scheme != "https" or target.hostname != "raw.githubusercontent.com":
            raise ValueError("Refusing a redirect outside the approved raw data host")
        # The base implementation constructs the redirected Request; data is never executed.
        return super().redirect_request(req, fp, code, msg, headers, newurl)  # type: ignore[arg-type]


def source_fingerprint(path: Path) -> dict[str, str | int]:
    """Return the SHA-256 and byte length of a local data file without interpreting it."""
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
            size += len(block)
    return {"sha256": digest.hexdigest(), "size_bytes": size}


def download_hotels(raw_root: Path, *, downloaded_on: date) -> Path:
    """Download only the approved hotel CSV, with a 300 MB total raw-root byte limit.

    A dated JSON receipt and SOURCES.md preserve URL, digest, bytes, attribution and
    license. Existing bytes are reused only when their receipt still matches.
    Network errors propagate; partial downloads are removed without changing raw data.
    """
    folder = raw_root / "hotel-bookings"
    target = folder / "hotels.csv"
    receipt_path = folder / "source.json"
    if target.exists():
        if not receipt_path.is_file():
            raise FileExistsError("Existing hotels.csv has no source receipt; use a fresh raw root")
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        fingerprint = source_fingerprint(target)
        if receipt.get("url") != HOTELS_URL or any(
            receipt.get(key) != value for key, value in fingerprint.items()
        ):
            raise ValueError("Existing hotels.csv differs from its source receipt")
        return target
    occupied = sum(path.stat().st_size for path in raw_root.rglob("*") if path.is_file())
    remaining = MAX_DOWNLOAD_BYTES - occupied
    if remaining <= 0:
        raise ValueError("Raw downloads have exhausted the 300 MB limit")
    folder.mkdir(parents=True, exist_ok=True)
    partial = folder / "hotels.csv.part"
    if partial.exists():
        raise FileExistsError(
            "A partial hotel download already exists; inspect it or use a fresh root"
        )
    try:
        with (
            build_opener(_ApprovedRedirects()).open(HOTELS_URL, timeout=60) as response,
            partial.open("xb") as output,
        ):
            size = 0
            while block := response.read(1024 * 1024):
                size += len(block)
                # Leave room for the two small provenance receipts in the total limit.
                if size > remaining - 16_384:
                    raise ValueError("Download exceeds the remaining 300 MB allowance")
                output.write(block)
        partial.rename(target)
    finally:
        partial.unlink(missing_ok=True)
    receipt = {
        "url": HOTELS_URL,
        "download_date": downloaded_on.isoformat(),
        **source_fingerprint(target),
        "license": "CC BY 4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "citation": HOTELS_CITATION,
    }
    receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    (folder / "SOURCES.md").write_text(
        "# Hotel booking observations\n\n"
        + "\n".join(f"- {key}: {value}" for key, value in receipt.items())
        + "\n\nRetrieved as data only. No source content is executed.\n",
        encoding="utf-8",
    )
    return target
