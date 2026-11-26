"""Offline host boundaries, catalogue visibility, immutable receipts and byte limits."""

import io
from datetime import date
from pathlib import Path
from typing import ClassVar

import pytest

from optivoyage.data.public import dgca_sources as sources


def test_catalogue_ignores_comments_and_preserves_source_path() -> None:
    html = '<tr><td>January</td><td><a data-url="one.xlsx">Click</a></td></tr><!--<tr><td>February</td><a data-url="two.xlsx">Click</a></tr>-->'
    assert sources.catalogue_rows(html) == [("January Click", ["one.xlsx"])]
    link = sources.ReportLink(
        "2024-01",
        "city_pair",
        "jsp/dgca/InventoryList/dataReports/aviationDataStatistics/airTransport/domestic/monthly/A%20B.xlsx",
        sources.PORTAL,
    )
    assert (
        link.url
        == sources.ASSETS
        + "InventoryList/dataReports/aviationDataStatistics/airTransport/domestic/monthly/A%20B.xlsx"
    )


@pytest.mark.parametrize(
    "url",
    [
        "http://www.dgca.gov.in/file",
        "https://example.org/file",
        "https://public-prd-dgca.s3.ap-south-1.amazonaws.com.evil.test/file",
        "https://user@www.dgca.gov.in/file",
    ],
)
def test_host_allowlist(url: str) -> None:
    with pytest.raises(ValueError, match="approved"):
        sources.check_url(url)


def test_download_receipts_reuse_tamper_and_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Response(io.BytesIO):
        headers: ClassVar[dict[str, str]] = {
            "Last-Modified": "Mon, 19 Feb 2024 00:00:00 GMT",
            "ETag": "test",
        }

    class Opener:
        calls = 0

        def open(self, request: object, timeout: int) -> Response:
            self.calls += 1
            return Response(b"workbook-bytes")

    opener = Opener()
    monkeypatch.setattr(sources, "build_opener", lambda *args: opener)
    kwargs = {"downloaded_on": date(2024, 2, 19), "portal_page": sources.PORTAL + "?page=year"}
    path = sources.retrieve(tmp_path, "sample.xlsx", sources.ASSETS + "sample.xlsx", **kwargs)
    assert path.read_bytes() == b"workbook-bytes"
    sources.retrieve(tmp_path, "sample.xlsx", sources.ASSETS + "sample.xlsx", **kwargs)
    assert opener.calls == 1
    sources.write_sources(tmp_path)
    manifest = (tmp_path / "SOURCES.md").read_text(encoding="utf-8")
    assert "## sample.xlsx" in manifest
    assert sources.PORTAL + "?page=year" in manifest
    assert sources.ASSETS + "sample.xlsx" in manifest
    path.write_bytes(b"tampered")
    with pytest.raises(ValueError, match="mismatch"):
        sources.retrieve(tmp_path, "sample.xlsx", sources.ASSETS + "sample.xlsx", **kwargs)
    monkeypatch.setattr(sources, "MAX_BYTES", 100_010)
    with pytest.raises(ValueError, match="150 MB"):
        sources.retrieve(tmp_path, "large.xlsx", sources.ASSETS + "large.xlsx", **kwargs)
    assert not (tmp_path / "large.xlsx.part").exists()
    (tmp_path / "existing.xlsx.part").write_bytes(b"keep")
    with pytest.raises(FileExistsError, match="existing partial"):
        sources.retrieve(tmp_path, "existing.xlsx", sources.ASSETS + "existing.xlsx", **kwargs)
    assert (tmp_path / "existing.xlsx.part").read_bytes() == b"keep"
