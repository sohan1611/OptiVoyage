"""Allowlisted download receipts are verified using only in-memory responses."""

import json
from datetime import date
from io import BytesIO
from pathlib import Path
from urllib.request import Request

import pytest

from optivoyage.data.public import sources


class MemoryOpener:
    def __init__(self, payload: bytes) -> None:
        self.payload = payload

    def open(self, url: str, timeout: int) -> BytesIO:
        assert url == sources.HOTELS_URL
        assert timeout == 60
        return BytesIO(self.payload)


def test_download_receipt_reuse_and_tamper(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        sources, "build_opener", lambda *args: MemoryOpener(b"hotel,adr\nCity Hotel,100\n")
    )
    path = sources.download_hotels(tmp_path, downloaded_on=date(2026, 11, 25))
    receipt = json.loads((path.parent / "source.json").read_text())
    assert receipt["download_date"] == "2026-11-25"
    assert receipt["license"] == "CC BY 4.0"
    assert receipt["size_bytes"] == path.stat().st_size
    assert receipt["sha256"] == sources.source_fingerprint(path)["sha256"]
    assert receipt["sha256"] in (path.parent / "SOURCES.md").read_text()
    assert sources.download_hotels(tmp_path, downloaded_on=date(2026, 11, 26)) == path
    assert json.loads((path.parent / "source.json").read_text())["download_date"] == "2026-11-25"
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="differs"):
        sources.download_hotels(tmp_path, downloaded_on=date(2026, 11, 25))


def test_total_budget_and_partial_cleanup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "other.csv").write_bytes(b"x" * 100)
    monkeypatch.setattr(sources, "MAX_DOWNLOAD_BYTES", 16_500)
    monkeypatch.setattr(sources, "build_opener", lambda *args: MemoryOpener(b"y" * 20))
    with pytest.raises(ValueError, match="allowance"):
        sources.download_hotels(tmp_path, downloaded_on=date(2026, 11, 25))
    assert not list(tmp_path.rglob("*.part"))
    assert not list(tmp_path.rglob("hotels.csv"))


@pytest.mark.parametrize(
    "target", ["http://raw.githubusercontent.com/file", "https://example.com/file"]
)
def test_unapproved_redirect_rejected(target: str) -> None:
    with pytest.raises(ValueError, match="outside"):
        sources._ApprovedRedirects().redirect_request(
            Request(sources.HOTELS_URL), None, 302, "", {}, target
        )
