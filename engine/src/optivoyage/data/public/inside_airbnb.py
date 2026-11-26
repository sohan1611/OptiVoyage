"""Inside Airbnb source receipts and inclusion-filtered daily calendar snapshots."""

import argparse
import hashlib
import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from urllib.request import HTTPRedirectHandler, Request, build_opener

import numpy as np
import pandas as pd
from numpy.typing import NDArray
from rich.console import Console

from optivoyage.data.public.sources import source_fingerprint

SOURCE_PAGE = "https://insideairbnb.com/get-the-data/"
ATTRIBUTION = "Inside Airbnb"
LICENSE_URL = "https://creativecommons.org/licenses/by/4.0/"
DEFAULT_ROOT = Path("artifacts/public-data/inside-airbnb")
MAX_BYTES = 1_500_000_000
HORIZON = 366
CITY_PATHS = {
    "Bangkok": "thailand/central-thailand/bangkok",
    "Singapore": "singapore/sg/singapore",
    "London": "united-kingdom/england/london",
}
SOURCE_FILES = {"calendar.csv.gz": "data", "listings.csv": "visualisations"}


@dataclass(frozen=True, slots=True)
class Snapshot:
    """A city and its public archive's dated scrape."""

    city: str
    scraped_on: date

    def url(self, name: str) -> str:
        """Return the publisher URL for the calendar or listings summary."""
        return (
            f"https://data.insideairbnb.com/{CITY_PATHS[self.city]}/"
            f"{self.scraped_on}/{SOURCE_FILES[name]}/{name}"
        )

    def directory(self, root: Path) -> Path:
        """Return the local source directory for this city and scrape date."""
        return root / self.city.lower() / self.scraped_on.isoformat()


SNAPSHOTS = tuple(
    Snapshot(city, date.fromisoformat(day))
    for city, days in {
        "Bangkok": ("2025-12-28", "2026-03-30", "2026-06-29", "2026-09-22"),
        "Singapore": ("2025-12-29", "2026-03-30", "2026-06-29", "2026-09-23"),
        "London": ("2025-12-13", "2026-03-21", "2026-06-19", "2026-09-17"),
    }.items()
    for day in days
)


class _NoRedirects(HTTPRedirectHandler):
    def redirect_request(
        self, req: Request, fp: object, code: int, msg: str, headers: object, newurl: str
    ) -> Request | None:
        return None


def _metadata(snapshot: Snapshot, name: str) -> dict[str, str]:
    return {
        "url": snapshot.url(name),
        "snapshot_date": snapshot.scraped_on.isoformat(),
        "city": snapshot.city,
        "file": name,
        "license": "CC BY 4.0",
        "license_url": LICENSE_URL,
        "attribution": ATTRIBUTION,
        "source_page": SOURCE_PAGE,
    }


def _verified_receipt(target: Path, snapshot: Snapshot) -> dict[str, object]:
    path = target.with_name(f"{target.name}.receipt.json")
    receipt: dict[str, object] = json.loads(path.read_text(encoding="utf-8"))
    expected = _metadata(snapshot, target.name) | source_fingerprint(target)
    if any(receipt.get(key) != value for key, value in expected.items()):
        raise ValueError(f"{target} differs from its source receipt")
    return receipt


def _retrieve(
    target: Path, snapshot: Snapshot, downloaded_on: date, remaining_bytes: int
) -> dict[str, object]:
    metadata = _metadata(snapshot, target.name)
    url = metadata["url"]
    if target.exists():
        if target.stat().st_size > remaining_bytes:
            raise ValueError(f"Inside Airbnb byte cap exceeded at {url}")
        return _verified_receipt(target, snapshot)

    receipt_path = target.with_name(f"{target.name}.receipt.json")
    partial = target.with_name(f"{target.name}.part")
    digest = hashlib.sha256()
    size = 0
    output = partial.open("xb")
    try:
        try:
            with output, build_opener(_NoRedirects()).open(url, timeout=120) as response:
                length = response.headers.get("Content-Length")
                expected = int(length) if length is not None else None
                if expected is not None and expected > remaining_bytes:
                    raise ValueError(f"Inside Airbnb byte cap would be exceeded at {url}")
                while block := response.read(min(1024 * 1024, remaining_bytes - size + 1)):
                    size += len(block)
                    if size > remaining_bytes:
                        raise ValueError(f"Inside Airbnb byte cap exceeded at {url}")
                    output.write(block)
                    digest.update(block)
        except OSError as exc:
            raise OSError(f"Inside Airbnb download failed for {url}: {exc}") from exc
        if size == 0 or (expected is not None and size != expected):
            raise ValueError(f"Empty or incomplete Inside Airbnb download for {url}: {size} bytes")
        with partial.open("rb") as stream:
            header = stream.readline(4096) if target.name == "listings.csv" else stream.read(2)
        valid_header = (
            header.startswith(b"id,") and b"last_review" in header
            if target.name == "listings.csv"
            else header == b"\x1f\x8b"
        )
        if not valid_header:
            raise ValueError(f"Unexpected Inside Airbnb file header for {url}")
        receipt = metadata | {
            "download_date": downloaded_on.isoformat(),
            "size_bytes": size,
            "sha256": digest.hexdigest(),
        }
        receipt_stream = receipt_path.open("x", encoding="utf-8")
        try:
            with receipt_stream:
                json.dump(receipt, receipt_stream, indent=2)
                receipt_stream.write("\n")
            partial.rename(target)
        except OSError:
            receipt_path.unlink()
            raise
        return receipt
    finally:
        partial.unlink(missing_ok=True)


def download_snapshots(
    root: Path,
    *,
    downloaded_on: date,
    snapshots: tuple[Snapshot, ...] = SNAPSHOTS,
    max_bytes: int = MAX_BYTES,
) -> list[dict[str, object]]:
    """Stream approved files under a total byte cap and record sizes and SHA-256 digests."""
    receipts: list[dict[str, object]] = []
    remaining_bytes = max_bytes
    for snapshot in snapshots:
        directory = snapshot.directory(root)
        directory.mkdir(parents=True, exist_ok=True)
        for name in SOURCE_FILES:
            target = directory / name
            receipts.append(_retrieve(target, snapshot, downloaded_on, remaining_bytes))
            remaining_bytes -= target.stat().st_size
    return receipts


def verify_sources(
    root: Path, snapshots: tuple[Snapshot, ...] = SNAPSHOTS
) -> list[dict[str, object]]:
    """Check the expected source files against their local receipts without opening the network."""
    return [
        _verified_receipt(snapshot.directory(root) / name, snapshot)
        for snapshot in snapshots
        for name in SOURCE_FILES
    ]


@dataclass(frozen=True, slots=True)
class Calendar:
    """Filtered listing IDs and their nightly states (0 missing, 1 open, 2 unavailable)."""

    snapshot: Snapshot
    listings: NDArray[np.int64]
    availability: NDArray[np.uint8]
    counts: dict[str, int]

    def aggregate(self) -> pd.DataFrame:
        """Return occupied-proxy and supply counts per observed city, stay day and scrape."""
        supply = np.count_nonzero(self.availability, axis=0)
        unavailable = np.count_nonzero(self.availability == 2, axis=0)
        observed = supply > 0
        return pd.DataFrame(
            {
                "city": self.snapshot.city,
                "snapshot_date": pd.Timestamp(self.snapshot.scraped_on),
                "stay_date": pd.Timestamp(self.snapshot.scraped_on)
                + pd.to_timedelta(np.flatnonzero(observed), unit="D"),
                "listings": supply[observed],
                "eligible_listings": len(self.listings),
                "unavailable": unavailable[observed],
                "occupancy_proxy": unavailable[observed] / supply[observed],
            }
        )


def read_calendar(root: Path, snapshot: Snapshot, *, chunk_size: int = 250_000) -> Calendar:
    """Read gzip in bounded row chunks, retaining recently reviewed listings with an open night."""
    directory = snapshot.directory(root)
    summary = pd.read_csv(
        directory / "listings.csv", usecols=["id", "last_review"], dtype={"id": "int64"}
    )
    if summary["id"].duplicated().any():
        raise ValueError(f"Duplicate listing IDs in {directory / 'listings.csv'}")
    scraped = pd.Timestamp(snapshot.scraped_on)
    review = pd.to_datetime(summary["last_review"], format="%Y-%m-%d", errors="raise")
    recent = review.between(scraped - pd.DateOffset(years=1), scraped)
    listings = pd.Index(summary.loc[recent, "id"].sort_values())
    availability = np.zeros((len(listings), HORIZON), dtype=np.uint8)
    rows = outside = 0
    fields = {"listing_id": "int64", "date": "str", "available": "str"}
    with pd.read_csv(
        directory / "calendar.csv.gz", usecols=fields, dtype=fields, chunksize=chunk_size
    ) as chunks:
        for chunk in chunks:
            rows += len(chunk)
            day = (pd.to_datetime(chunk["date"], format="%Y-%m-%d") - scraped).dt.days
            in_horizon = day.between(0, HORIZON - 1)
            outside += int((~in_horizon).sum())
            if day.isna().any() or (~chunk["available"].isin(["t", "f"])).any():
                raise ValueError(f"Invalid calendar date or availability in {directory}")
            position = listings.get_indexer(chunk["listing_id"])
            include = in_horizon.to_numpy() & (position >= 0)
            row_index = position[include]
            col_index = day.to_numpy(dtype=np.int64)[include]
            cells = row_index * HORIZON + col_index
            if np.any(availability[row_index, col_index]) or len(np.unique(cells)) != len(cells):
                raise ValueError(f"Duplicate listing and stay date in {directory}")
            availability[row_index, col_index] = np.where(chunk["available"].eq("t")[include], 1, 2)
    open_night = (availability == 1).any(axis=1)
    seen = availability.any(axis=1)
    return Calendar(
        snapshot,
        listings.to_numpy(dtype=np.int64)[open_night],
        availability[open_night],
        {
            "calendar_rows": rows,
            "calendar_rows_outside_horizon": outside,
            "summary_listings": len(summary),
            "excluded_no_recent_review": int((~recent).sum()),
            "excluded_no_calendar": int((~seen).sum()),
            "excluded_all_unavailable": int((seen & ~open_night).sum()),
            "eligible_listings": int(open_night.sum()),
        },
    )


def main() -> None:
    """Fetch the dated archive and print the per-file receipts."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--downloaded-on", required=True, type=date.fromisoformat)
    args = parser.parse_args()
    receipts = download_snapshots(args.root, downloaded_on=args.downloaded_on)
    Console().print_json(data=receipts)


if __name__ == "__main__":
    main()
