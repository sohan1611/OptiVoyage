"""Download and aggregate the US BTS quarterly DB1B Market survey."""

import argparse
import hashlib
import json
import shutil
import tempfile
from datetime import date
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zipfile import ZipFile, is_zipfile

import duckdb
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from rich.console import Console

from optivoyage.data.public.sources import source_fingerprint

BASE_URL = "https://transtats.bts.gov/PREZIP/"
LATEST_QUARTERS = ((2024, 3), (2024, 4), (2025, 1), (2025, 2))
DEFAULT_ROOT = Path("artifacts/public-data/db1b")
ATTRIBUTION = (
    "US Department of Transportation, Bureau of Transportation Statistics, TranStats, "
    "Airline Origin and Destination Survey (DB1B Market)"
)
SOURCE_PAGE = "https://www.transtats.bts.gov/Tables.asp?QO_VQ=EFI"
SAMPLE_EXPANSION = 10
MIN_FARE_USD = 25.0
MAX_FARE_PER_FLOWN_MILE = 3.0
CSV_FIELDS = {
    "Year": "int64",
    "Quarter": "int64",
    "Origin": "str",
    "Dest": "str",
    "ItinGeoType": "float64",
    "Passengers": "float64",
    "BulkFare": "float64",
    "MktFare": "float64",
    "MktMilesFlown": "float64",
    "NonStopMiles": "float64",
    "TkCarrier": "str",
}

_AGGREGATE_SQL = """
WITH observations AS (SELECT * FROM read_parquet(?)),
market AS (
    SELECT origin, destination,
           sum(pax)::BIGINT AS sample_passengers,
           sum(pax) FILTER (WHERE fare IS NOT NULL)::BIGINT AS fared_sample_passengers,
           sum(pax * miles) / sum(pax) AS distance_miles,
           count(DISTINCT carrier) AS carrier_count,
           sum(pax * fare) / sum(pax) FILTER (WHERE fare IS NOT NULL) AS fare_mean_usd,
           sum(pax * fare * fare) / sum(pax) FILTER (WHERE fare IS NOT NULL) AS fare_mean_square
    FROM observations GROUP BY origin, destination
), histogram AS (
    SELECT origin, destination, fare, sum(pax) AS weight
    FROM observations WHERE fare IS NOT NULL GROUP BY origin, destination, fare
), distribution AS (
    SELECT origin, destination, fare,
           sum(weight) OVER (PARTITION BY origin, destination ORDER BY fare) AS cum_weight,
           sum(weight) OVER (PARTITION BY origin, destination) AS total_weight
    FROM histogram
), quantiles AS (
    SELECT origin, destination,
           min(fare) FILTER (WHERE 10 * cum_weight >= total_weight) AS fare_p10_usd,
           min(fare) FILTER (WHERE 4 * cum_weight >= total_weight) AS fare_p25_usd,
           min(fare) FILTER (WHERE 2 * cum_weight >= total_weight) AS fare_median_usd,
           min(fare) FILTER (WHERE 4 * cum_weight >= 3 * total_weight) AS fare_p75_usd,
           min(fare) FILTER (WHERE 10 * cum_weight >= 9 * total_weight) AS fare_p90_usd
    FROM distribution GROUP BY origin, destination
)
SELECT market.origin, market.destination, ? AS year, ? AS quarter,
       sample_passengers, sample_passengers * ? AS passengers,
       coalesce(fared_sample_passengers, 0) AS fared_sample_passengers,
       fare_mean_usd, fare_p10_usd, fare_p25_usd, fare_median_usd, fare_p75_usd, fare_p90_usd,
       sqrt(greatest(fare_mean_square - fare_mean_usd * fare_mean_usd, 0)) / fare_mean_usd AS fare_cv,
       distance_miles, carrier_count
FROM market LEFT JOIN quantiles USING (origin, destination)
ORDER BY market.origin, market.destination
"""


class _BTSRedirects(HTTPRedirectHandler):
    def redirect_request(
        self, req: Request, fp: object, code: int, msg: str, headers: object, newurl: str
    ) -> Request | None:
        target = urlparse(newurl)
        if (
            target.scheme != "https"
            or target.netloc not in {"transtats.bts.gov", "www.transtats.bts.gov"}
            or target.path != urlparse(req.full_url).path
            or target.query
        ):
            raise ValueError("Refusing a redirect outside the approved BTS archive URL")
        return super().redirect_request(req, fp, code, msg, headers, newurl)  # type: ignore[arg-type]


def archive_name(year: int, quarter: int) -> str:
    """Return the BTS PREZIP file name for a quarterly DB1B Market release."""
    return f"Origin_and_Destination_Survey_DB1BMarket_{year}_{quarter}.zip"


def download_db1b(root: Path, *, downloaded_on: date) -> list[dict[str, object]]:
    """Stream the four approved ZIPs to disk, recording bytes and SHA-256 per archive."""
    root.mkdir(parents=True, exist_ok=True)
    receipts = [
        _download_archive(root, archive_name(year, quarter), downloaded_on)
        for year, quarter in LATEST_QUARTERS
    ]
    lines = ["# BTS DB1B Market source receipts", "", f"Data by {ATTRIBUTION}.", ""]
    for receipt in receipts:
        lines.extend([f"## {receipt['file']}", ""])
        lines.extend(f"- {key}: {value}" for key, value in receipt.items() if key != "file")
        lines.append("")
    (root / "SOURCES.md").write_text("\n".join(lines), encoding="utf-8")
    return receipts


def _verified_receipt(target: Path) -> dict[str, object]:
    receipt_path = target.with_suffix(".zip.receipt.json")
    if not receipt_path.is_file():
        raise FileNotFoundError(f"Missing source receipt for {target.name}")
    receipt: dict[str, object] = json.loads(receipt_path.read_text(encoding="utf-8"))
    if receipt.get("url") != BASE_URL + target.name or any(
        receipt.get(key) != value for key, value in source_fingerprint(target).items()
    ):
        raise ValueError(f"Existing {target.name} differs from its source receipt")
    return receipt


def _download_archive(root: Path, name: str, downloaded_on: date) -> dict[str, object]:
    target = root / name
    if target.exists():
        return _verified_receipt(target)

    url = BASE_URL + name
    partial = target.with_suffix(".zip.part")
    receipt_path = target.with_suffix(".zip.receipt.json")
    digest = hashlib.sha256()
    size = 0
    output = partial.open("xb")
    try:
        try:
            with output, build_opener(_BTSRedirects()).open(url, timeout=120) as response:
                length = response.headers.get("Content-Length")
                expected = int(length) if length is not None else None
                if expected is not None and expected > shutil.disk_usage(root).free:
                    raise OSError(f"Insufficient disk space for {name} ({expected:,} bytes)")
                while block := response.read(1024 * 1024):
                    output.write(block)
                    digest.update(block)
                    size += len(block)
        except (URLError, TimeoutError) as exc:
            raise OSError(f"BTS download failed for {url}: {exc}") from exc
        if expected is not None and size != expected:
            raise ValueError(f"Incomplete download for {name}: got {size:,} of {expected:,} bytes")
        if not is_zipfile(partial):
            raise ValueError(f"BTS returned an invalid ZIP for {name}")
        receipt = {
            "file": name,
            "url": url,
            "download_date": downloaded_on.isoformat(),
            "size_bytes": size,
            "sha256": digest.hexdigest(),
            "license": "US federal public domain",
            "attribution": ATTRIBUTION,
            "source_page": SOURCE_PAGE,
        }
        stream = receipt_path.open("x", encoding="utf-8")
        try:
            with stream:
                json.dump(receipt, stream, indent=2)
                stream.write("\n")
            partial.rename(target)
        except OSError:
            receipt_path.unlink(missing_ok=True)
            raise
        return receipt
    finally:
        partial.unlink(missing_ok=True)


def _clean(chunk: pd.DataFrame) -> pd.DataFrame:
    passengers = chunk["Passengers"]
    distance = chunk["NonStopMiles"]
    valid = (
        chunk["ItinGeoType"].isin([1, 2])
        & chunk["Origin"].str.fullmatch("[A-Z0-9]{3}", na=False)
        & chunk["Dest"].str.fullmatch("[A-Z0-9]{3}", na=False)
        & chunk["Origin"].ne(chunk["Dest"])
        & np.isfinite(passengers)
        & passengers.gt(0)
        & passengers.mod(1).eq(0)
        & np.isfinite(distance)
        & distance.gt(0)
    )
    rows = chunk.loc[valid]
    fare = rows["MktFare"]
    flown = rows["MktMilesFlown"]
    credible = (
        rows["BulkFare"].eq(0)
        & np.isfinite(fare)
        & fare.ge(MIN_FARE_USD)
        & np.isfinite(flown)
        & flown.gt(0)
        & fare.le(MAX_FARE_PER_FLOWN_MILE * flown)
    )
    carrier = rows["TkCarrier"]
    return pd.DataFrame(
        {
            "origin": rows["Origin"],
            "destination": rows["Dest"],
            "pax": rows["Passengers"].astype("int64"),
            "miles": rows["NonStopMiles"],
            "fare": fare.where(credible),
            "carrier": carrier.where(
                carrier.str.fullmatch("[A-Z0-9]{2,3}", na=False) & carrier.ne("99")
            ),
        }
    )


_PARQUET_SCHEMA = pa.schema(
    [
        ("origin", pa.string()),
        ("destination", pa.string()),
        ("pax", pa.int64()),
        ("miles", pa.float64()),
        ("fare", pa.float64()),
        ("carrier", pa.string()),
    ]
)


def aggregate_quarter(
    archive: Path, year: int, quarter: int, *, chunk_size: int = 200_000
) -> tuple[pd.DataFrame, int]:
    """Return domestic directional market rows and the count of raw source rows.

    Read one CSV chunk at a time, spool projected observations to temporary Parquet,
    and allow DuckDB to spill the exact passenger-weighted fare histogram to disk.
    Distances are nonstop miles and fares are USD per traveler. Passenger totals
    include eligible records with screened fares, which are excluded from fare statistics.
    """
    raw_rows = 0
    with tempfile.TemporaryDirectory(prefix="ov-db1b-") as scratch, ZipFile(archive) as source:
        members = [entry for entry in source.infolist() if entry.filename.lower().endswith(".csv")]
        if len(members) != 1:
            raise ValueError(f"Expected one market CSV in {archive.name}, found {len(members)}")
        observations = Path(scratch) / "observations.parquet"
        with (
            source.open(members[0]) as stream,
            pd.read_csv(
                stream, usecols=list(CSV_FIELDS), dtype=CSV_FIELDS, chunksize=chunk_size
            ) as chunks,
            pq.ParquetWriter(observations, _PARQUET_SCHEMA) as writer,
        ):
            for chunk in chunks:
                if not (chunk["Year"].eq(year) & chunk["Quarter"].eq(quarter)).all():
                    raise ValueError(f"Unexpected release quarter in {archive.name}")
                raw_rows += len(chunk)
                clean = _clean(chunk)
                writer.write_table(
                    pa.Table.from_pandas(clean, schema=_PARQUET_SCHEMA, preserve_index=False)
                )
        with duckdb.connect(
            config={"threads": 4, "memory_limit": "512MB", "temp_directory": scratch}
        ) as connection:
            result = connection.execute(
                _AGGREGATE_SQL, [str(observations), year, quarter, SAMPLE_EXPANSION]
            ).df()
    return result, raw_rows


def aggregate_db1b(root: Path) -> dict[str, object]:
    """Verify all four source receipts and publish one combined market-quarter Parquet."""
    archives = [root / archive_name(year, quarter) for year, quarter in LATEST_QUARTERS]
    receipts = [_verified_receipt(archive) for archive in archives]
    quarterly = []
    for (year, quarter), archive in zip(LATEST_QUARTERS, archives, strict=True):
        frame, raw_rows = aggregate_quarter(archive, year, quarter)
        if frame.empty or not frame["fared_sample_passengers"].any():
            raise ValueError(f"No domestic fare data retained from {archive.name}")
        quarterly.append((frame, raw_rows))
    markets = pd.concat([frame for frame, _ in quarterly], ignore_index=True)
    target = root / "market-quarter.parquet"
    partial = target.with_suffix(".parquet.part")
    output = partial.open("xb")
    try:
        with output:
            markets.to_parquet(output, index=False)
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
    return {
        "sources": receipts,
        "aggregate": {"file": target.name, **source_fingerprint(target)},
        "quarters": [
            {
                "year": year,
                "quarter": quarter,
                "raw_rows": raw_rows,
                "markets": len(frame),
                "sample_passengers": int(frame["sample_passengers"].sum()),
                "fared_sample_passengers": int(frame["fared_sample_passengers"].sum()),
            }
            for (year, quarter), (frame, raw_rows) in zip(LATEST_QUARTERS, quarterly, strict=True)
        ],
        "rows": len(markets),
        "sample_expansion": SAMPLE_EXPANSION,
        "min_fare_usd": MIN_FARE_USD,
        "max_fare_usd_per_flown_mile": MAX_FARE_PER_FLOWN_MILE,
    }


def main() -> None:
    """Download the dated source archives or aggregate previously verified archives."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    commands = parser.add_subparsers(dest="command", required=True)
    download = commands.add_parser("download")
    download.add_argument("--downloaded-on", type=date.fromisoformat, required=True)
    commands.add_parser("aggregate")
    args = parser.parse_args()
    result = (
        download_db1b(args.root, downloaded_on=args.downloaded_on)
        if args.command == "download"
        else aggregate_db1b(args.root)
    )
    Console().print_json(data=result)


if __name__ == "__main__":
    main()
