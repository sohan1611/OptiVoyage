"""DB1B archive receipts, passenger-weighted statistics and panel comparisons."""

import csv
import json
from datetime import date
from io import BytesIO, StringIO
from pathlib import Path
from zipfile import ZipFile

import pandas as pd
import pytest

from optivoyage.data.public import db1b, db1b_evaluate
from optivoyage.data.public.sources import source_fingerprint


def _archive(year: int, quarter: int) -> bytes:
    contents = StringIO()
    writer = csv.writer(contents)
    writer.writerow(db1b.CSV_FIELDS)
    writer.writerows(
        [
            (year, quarter, "JFK", "LAX", 2, 2, 0, 100, 2500, 2450, "AA"),
            (year, quarter, "JFK", "LAX", 2, 7, 0, 300, 2500, 2450, "DL"),
            (year, quarter, "JFK", "LAX", 2, 1, 0, 500, 2500, 2450, "AA"),
            (year, quarter, "JFK", "LAX", 2, 2, 0, 15, 2500, 2450, "99"),
            (year, quarter, "JFK", "LAX", 2, 3, 0, 7501, 2500, 2450, "99"),
            (year, quarter, "JFK", "LAX", 2, 4, 1, 400, 2500, 2450, "99"),
            (year, quarter, "JFK", "LAX", 3, 99, 0, 45, 2500, 2450, "UA"),
            (year, quarter, "LAX", "JFK", 2, 1, 0, 90, 2500, 2451, "AA"),
            (year, quarter, "ORD", "JFK", 2, 5, 0, 0, 800, 750, "AA"),
        ]
    )
    out = BytesIO()
    with ZipFile(out, "w") as archive:
        archive.writestr("market.csv", contents.getvalue())
    return out.getvalue()


class _Response(BytesIO):
    def __init__(self, payload: bytes, *, missing_bytes: int = 0) -> None:
        super().__init__(payload)
        self.headers = {"Content-Length": str(len(payload) + missing_bytes)}


class _Opener:
    def __init__(self, *, missing_bytes: int = 0) -> None:
        self.urls: list[str] = []
        self.missing_bytes = missing_bytes

    def open(self, url: str, *, timeout: int) -> _Response:
        assert timeout == 120
        self.urls.append(url)
        year, quarter = url.removesuffix(".zip").rsplit("_", 2)[1:]
        return _Response(_archive(int(year), int(quarter)), missing_bytes=self.missing_bytes)


def test_download_receipts_reuse_and_expected_quarters(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opener = _Opener()
    monkeypatch.setattr(db1b, "build_opener", lambda *_: opener)
    downloaded_on = date(2026, 11, 26)
    receipts = db1b.download_db1b(tmp_path, downloaded_on=downloaded_on)
    assert len(receipts) == 4
    assert opener.urls == [
        db1b.BASE_URL + db1b.archive_name(year, quarter) for year, quarter in db1b.LATEST_QUARTERS
    ]
    for (year, quarter), receipt in zip(db1b.LATEST_QUARTERS, receipts, strict=True):
        path = tmp_path / db1b.archive_name(year, quarter)
        saved = json.loads(path.with_suffix(".zip.receipt.json").read_text(encoding="utf-8"))
        assert saved == receipt
        assert receipt.items() >= source_fingerprint(path).items()
        assert receipt["download_date"] == downloaded_on.isoformat()
        assert receipt["license"] == "US federal public domain"
        assert receipt["attribution"] == db1b.ATTRIBUTION
    assert db1b.download_db1b(tmp_path, downloaded_on=date(2026, 11, 27)) == receipts
    assert len(opener.urls) == 4

    summary = db1b.aggregate_db1b(tmp_path)
    assert summary["rows"] == 12
    assert len(pd.read_parquet(tmp_path / "market-quarter.parquet")) == 12
    (tmp_path / db1b.archive_name(*db1b.LATEST_QUARTERS[0])).write_bytes(b"changed")
    with pytest.raises(ValueError, match="differs from its source receipt"):
        db1b.aggregate_db1b(tmp_path)


def test_incomplete_download_stops_and_cleans_partial(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opener = _Opener(missing_bytes=1)
    monkeypatch.setattr(db1b, "build_opener", lambda *_: opener)
    with pytest.raises(ValueError, match="Incomplete download"):
        db1b.download_db1b(tmp_path, downloaded_on=date(2026, 11, 26))
    assert len(opener.urls) == 1
    assert list(tmp_path.iterdir()) == []


def test_streamed_fares_and_passenger_totals(tmp_path: Path) -> None:
    archive = tmp_path / "fixture.zip"
    archive.write_bytes(_archive(2024, 3))
    markets, source_rows = db1b.aggregate_quarter(archive, 2024, 3, chunk_size=2)
    one_chunk, _ = db1b.aggregate_quarter(archive, 2024, 3, chunk_size=30)
    pd.testing.assert_frame_equal(markets, one_chunk)
    assert source_rows == 9
    assert len(markets) == 3
    indexed = markets.set_index(["origin", "destination"])
    route = indexed.loc[("JFK", "LAX"), :]
    assert route["distance_miles"] == 2450
    assert route["sample_passengers"] == 19
    assert route["passengers"] == 190
    assert route["fared_sample_passengers"] == 10
    assert route["carrier_count"] == 2
    assert route["fare_mean_usd"] == 280
    assert route["fare_cv"] == pytest.approx((11600**0.5) / 280)
    assert route[
        ["fare_p10_usd", "fare_p25_usd", "fare_median_usd", "fare_p75_usd", "fare_p90_usd"]
    ].tolist() == [100, 300, 300, 300, 300]
    assert indexed.loc[("LAX", "JFK"), "fare_mean_usd"] == 90
    assert indexed.loc[("ORD", "JFK"), "fared_sample_passengers"] == 0
    assert pd.isna(indexed.loc[("ORD", "JFK"), "fare_mean_usd"])
    assert pd.isna(indexed.loc[("ORD", "JFK"), "fare_cv"])


def test_fixed_effects_recover_within_market_and_time_slope() -> None:
    rows = []
    for market, origin in enumerate(["JFK", "LAX", "ORD"], 1):
        for time, (year, quarter) in enumerate(db1b.LATEST_QUARTERS):
            interaction = (market - 2) * (time - 1) / 10
            fare = 2 ** (market + time + interaction)
            passengers = (fare**-2.5) * (2 ** (5 * market + 3 * time))
            rows.append((origin, "TPA", year, quarter, fare, passengers))
    panel = pd.DataFrame(
        rows, columns=["origin", "destination", "year", "quarter", "fare", "passengers"]
    )
    result = db1b_evaluate.price_association(panel, "fare")
    assert result["coefficient"] == pytest.approx(-2.5)
    assert result["ci95"] == pytest.approx([-2.5, -2.5])
    assert result["markets"] == 3
    assert result["observations"] == 12
