import gzip
import hashlib
from datetime import date
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock
from urllib.error import HTTPError

import pytest

from optivoyage.data.public import inside_airbnb as airbnb

SNAPSHOT = airbnb.Snapshot("Bangkok", date(2026, 6, 29))
SUMMARY = (
    b"id,last_review,room_type\n"
    b"1,2025-06-29,Entire home\n2,2026-06-24,Private room\n"
    b"3,2025-06-28,Entire home\n4,,Entire home\n5,2026-07-01,Private room\n"
    b"6,2026-06-24,Private room\n7,2026-06-24,Private room\n"
)
CALENDAR = (
    b"listing_id,date,available,price\n"
    b"1,2026-06-28,t,15\n1,2026-06-29,f,15\n1,2026-06-30,t,15\n"
    b"2,2026-06-29,f,15\n2,2026-06-30,f,15\n3,2026-06-30,t,15\n"
    b"4,2026-06-30,t,15\n5,2026-06-30,t,15\n8,2026-06-30,t,15\n"
    b"7,2026-06-29,t,15\n"
)


def _mock_sources(monkeypatch: pytest.MonkeyPatch, *, send_length: bool = True) -> Mock:
    data = {
        SNAPSHOT.url("calendar.csv.gz"): gzip.compress(CALENDAR),
        SNAPSHOT.url("listings.csv"): SUMMARY,
    }

    def open_source(url: str, *, timeout: int) -> BytesIO:
        body = data[url]
        response = BytesIO(body)
        response.headers = {"Content-Length": str(len(body))} if send_length else {}  # type: ignore[attr-defined]
        return response

    opener = Mock()
    opener.open.side_effect = open_source
    monkeypatch.setattr(airbnb, "build_opener", lambda *_args: opener)
    return opener


def test_download_receipts_cache_and_filter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opener = _mock_sources(monkeypatch)
    options = {"downloaded_on": date(2026, 11, 26), "snapshots": (SNAPSHOT,)}
    receipts = airbnb.download_snapshots(tmp_path, **options)
    assert airbnb.download_snapshots(tmp_path, **options) == receipts
    assert airbnb.verify_sources(tmp_path, (SNAPSHOT,)) == receipts
    assert opener.open.call_count == 2
    assert [receipt["url"] for receipt in receipts] == [
        SNAPSHOT.url("calendar.csv.gz"),
        SNAPSHOT.url("listings.csv"),
    ]
    for receipt in receipts:
        target = SNAPSHOT.directory(tmp_path) / str(receipt["file"])
        assert receipt["sha256"] == hashlib.sha256(target.read_bytes()).hexdigest()
        assert receipt["size_bytes"] == target.stat().st_size
        assert receipt["snapshot_date"] == "2026-06-29"
        assert receipt["license"] == "CC BY 4.0"
        assert receipt["attribution"] == "Inside Airbnb"

    calendar = airbnb.read_calendar(tmp_path, SNAPSHOT, chunk_size=2)
    assert calendar.counts == {
        "calendar_rows": 10,
        "calendar_rows_outside_horizon": 1,
        "summary_listings": 7,
        "excluded_no_recent_review": 3,
        "excluded_no_calendar": 1,
        "excluded_all_unavailable": 1,
        "eligible_listings": 2,
    }
    assert calendar.listings.tolist() == [1, 7]
    daily = calendar.aggregate()
    assert daily["listings"].tolist() == [2, 1]
    assert daily["unavailable"].tolist() == [1, 0]
    assert daily["occupancy_proxy"].tolist() == [0.5, 0.0]

    (SNAPSHOT.directory(tmp_path) / "listings.csv").write_bytes(SUMMARY + b"9,,Private room\n")
    with pytest.raises(ValueError, match="differs from its source receipt"):
        airbnb.download_snapshots(tmp_path, **options)


@pytest.mark.parametrize("send_length", [True, False])
def test_byte_cap_stops_mid_batch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, send_length: bool
) -> None:
    _mock_sources(monkeypatch, send_length=send_length)
    with pytest.raises(ValueError, match="byte cap"):
        airbnb.download_snapshots(
            tmp_path,
            downloaded_on=SNAPSHOT.scraped_on,
            snapshots=(SNAPSHOT,),
            max_bytes=len(gzip.compress(CALENDAR)) + len(SUMMARY) - 1,
        )
    assert sorted(path.name for path in SNAPSHOT.directory(tmp_path).iterdir()) == [
        "calendar.csv.gz",
        "calendar.csv.gz.receipt.json",
    ]


def test_forbidden_source_stops_download(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    opener = _mock_sources(monkeypatch)
    url = SNAPSHOT.url("calendar.csv.gz")
    opener.open.side_effect = HTTPError(url, 403, "Forbidden", {}, None)
    with pytest.raises(OSError, match="403"):
        airbnb.download_snapshots(
            tmp_path, downloaded_on=SNAPSHOT.scraped_on, snapshots=(SNAPSHOT,)
        )
    assert opener.open.call_count == 1
    assert not list(SNAPSHOT.directory(tmp_path).iterdir())


def test_duplicate_calendar_cell_across_chunks(tmp_path: Path) -> None:
    directory = SNAPSHOT.directory(tmp_path)
    directory.mkdir(parents=True)
    (directory / "listings.csv").write_bytes(SUMMARY)
    (directory / "calendar.csv.gz").write_bytes(gzip.compress(CALENDAR + b"1,2026-06-30,t,15\n"))
    with pytest.raises(ValueError, match="Duplicate listing and stay date"):
        airbnb.read_calendar(tmp_path, SNAPSHOT, chunk_size=2)
