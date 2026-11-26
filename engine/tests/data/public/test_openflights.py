"""Source integrity, Indian route parsing and DGCA join semantics."""

import csv
from datetime import date
from io import BytesIO
from pathlib import Path

import pandas as pd
import pytest

from optivoyage.data.public import openflights
from optivoyage.data.public.sources import source_fingerprint


def write_catalog(root: Path) -> None:
    with (root / "airports.dat").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        for values in [
            (1, "Indira Gandhi Airport", "Delhi", "India", "DEL", "VIDP", 28.56, 77.10),
            (2, "Mumbai, International Airport", "Mumbai", "India", "BOM", "VABB", 19.09, 72.87),
            (3, "Dabolim Airport", "Goa", "India", "GOI", "VAGO", 15.38, 73.83),
            (4, "Pune Airport", "Pune", "India", "PNQ", "VAPO", 18.58, 73.92),
            (5, "Foreign Airport", "Foreign", "Country", "FOR", "ABCD", 11, 21),
            (6, "Uncoded Airport", "Uncoded", "India", r"\N", "UNCO", 13, 22),
            (7, "Chennai International Airport", "Madras", "India", "MAA", "VOMM", 12.99, 80.17),
        ]:
            writer.writerow([*values, 0, 0, "N", "Asia/Kolkata", "airport", "OurAirports"])
    (root / "routes.dat").write_text(
        "\n".join(
            [
                "AI,1,DEL,1,BOM,2,,0,777",
                "AI,1,DEL,1,BOM,2,,0,737",
                r"6E,\N,VIDP,\N,VABB,\N,,0,320",
                "BA,3,DEL,1,BOM,2,Y,0,777",
                "AI,1,BOM,2,DEL,1,,0,777",
                "BA,3,BOM,2,GOI,3,Y,0,777",
                "AI,1,BOM,2,PNQ,4,,1,777",
                "AI,1,BOM,2,FOR,5,,0,777",
                "AI,1,BOM,2,DEL,5,,0,777",
                "AI,1,DEL,1,UNCO,6,,0,777",
            ]
        ),
        encoding="utf-8",
    )


def test_catalog_counts_domestic_directional_operating_carriers(tmp_path: Path) -> None:
    write_catalog(tmp_path)
    catalog = openflights.load_catalog(tmp_path)
    assert len(catalog.airports) == 6
    assert catalog.airports["iata"].isna().sum() == 1
    assert catalog.routes.set_index(["origin_iata", "destination_iata"])[
        "openflights_operating_airlines"
    ].to_dict() == {("DEL", "BOM"): 2, ("BOM", "DEL"): 1, ("BOM", "GOI"): 0}


def test_routes_keep_original_keys_and_unresolved_names(tmp_path: Path) -> None:
    write_catalog(tmp_path)
    panel = pd.DataFrame(
        [
            ("a", "Delhi", "Mumbai, International Airport"),
            ("a", "Delhi", "Mumbai, International Airport"),
            ("b", "BOM", "Chennai"),
            ("c", "Delhi", "Goa"),
            ("d", "Mumbai (Mumbai)", "GOA (DABOLIM, SOUTH GOA)"),
            ("self", "Delhi", "Delhi"),
        ],
        columns=["series", "origin", "destination"],
    )
    features = openflights.dgca_route_features(panel, openflights.load_catalog(tmp_path))
    frame = features.frame.set_index("series")
    assert frame.loc["a", "openflights_distance_km"] == pytest.approx(1_139, abs=3)
    assert frame.loc["a", "openflights_origin_hub_degree"] == 1
    assert frame.loc["a", "openflights_destination_hub_degree"] == 2
    assert frame.loc["a", "openflights_metro_pair"] == 1
    assert frame.loc["b", "openflights_destination_hub_degree"] == 0
    assert frame.loc["b", "openflights_operating_airlines"] == 0
    assert frame.loc["b", "destination_iata"] == "MAA"
    assert pd.isna(frame.loc["c", "openflights_distance_km"])
    assert pd.isna(frame.loc["c", "openflights_operating_airlines"])
    assert not frame.loc["b", "listed_in_routes"]
    assert frame.loc["d", "listed_in_routes"]
    assert features.match_report() == {
        "directional_series": 4,
        "resolved_both_endpoints": 3,
        "endpoint_match_rate": 0.75,
        "present_in_route_snapshot": 2,
        "route_snapshot_match_rate": 0.5,
        "unmatched_names": ["Goa"],
    }
    assert features.match_report(pd.Index(["a", "d"]))["route_snapshot_match_rate"] == 1


class MockOpener:
    def __init__(self) -> None:
        self.urls: list[str] = []

    def open(self, url: str, *, timeout: int) -> BytesIO:
        assert timeout == 60
        self.urls.append(url)
        return BytesIO(url.encode())


def test_download_receipts_and_cached_file_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opener = MockOpener()
    monkeypatch.setattr(openflights, "build_opener", lambda _: opener)
    retrieved = date(2026, 11, 26)
    receipts = openflights.download_openflights(tmp_path, downloaded_on=retrieved)
    assert opener.urls == [openflights.BASE_URL + name for name in openflights.SOURCE_FILES]
    for receipt, filename in zip(receipts, openflights.SOURCE_FILES, strict=True):
        assert receipt["download_date"] == "2026-11-26"
        assert receipt["license"] == "ODbL 1.0"
        assert receipt["attribution"] == openflights.ATTRIBUTION
        assert receipt["sha256"] == source_fingerprint(tmp_path / filename)["sha256"]
    assert openflights.download_openflights(tmp_path, downloaded_on=date(2026, 11, 27)) == receipts
    assert len(opener.urls) == 2
    (tmp_path / "routes.dat").write_bytes(b"altered")
    with pytest.raises(ValueError, match="differs from its source receipt"):
        openflights.download_openflights(tmp_path, downloaded_on=retrieved)
    assert not list(tmp_path.glob("*.part"))
