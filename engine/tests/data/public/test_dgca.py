"""Offline report-shaped XLSX/PDF samples and passenger conservation checks."""

import json
from pathlib import Path
from xml.sax.saxutils import escape
from zipfile import ZipFile

import pandas as pd
import pytest

from optivoyage.data.public.dgca import parse_city_pairs, parse_pdf_text, parse_totals, prepare
from optivoyage.data.public.sources import source_fingerprint


def write_book(path: Path, rows: list[list[object]]) -> None:
    cells = []
    for i, row in enumerate(rows, 1):
        values = []
        for j, value in enumerate(row):
            ref = f"{chr(65 + j)}{i}"
            if value is None:
                continue
            if isinstance(value, str):
                values.append(f'<c r="{ref}" t="inlineStr"><is><t>{escape(value)}</t></is></c>')
            else:
                values.append(f'<c r="{ref}"><v>{value}</v></c>')
        cells.append("<row>" + "".join(values) + "</row>")
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    with ZipFile(path, "w") as z:
        z.writestr(
            "xl/workbook.xml",
            f'<workbook xmlns="{ns}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Traffic" sheetId="1" r:id="rId1"/></sheets></workbook>',
        )
        z.writestr(
            "xl/_rels/workbook.xml.rels",
            '<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>',
        )
        z.writestr(
            "xl/worksheets/sheet1.xml",
            f'<worksheet xmlns="{ns}"><sheetData>{"".join(cells)}</sheetData></worksheet>',
        )


def city_rows() -> list[list[object]]:
    return [
        ["City Pair wise Passenger, Freight & Mail Traffic Statistics For January 2024"],
        ["PASSENGERS ( IN NUMBER ), FREIGHT ( IN TONNE )"],
        ["S.No.", "CITY 1", "CITY 2", "PASSENGERS TO CITY 2", "PASSENGERS FROM CITY 2"],
        [1, " Delhi ", "MUMBAI", 10.0000000001, "-"],
        ["2", "MUMBAI", "KOCHI", 20, 30],
        ["TOTAL", None, None, 60],
    ]


def total_rows() -> list[list[object]]:
    return [
        ["Monthly Traffic And Operating Statistics During 2024 (Scheduled Domestic Services)"],
        [
            "MONTH",
            "AIRCRAFT",
            None,
            None,
            "PASSENGERS CARRIED (IN NUMBER)",
            "PASSENGER KMS (IN THOUSAND)",
            "AVAILABLE SEAT KILOMETRE (IN THOUSAND)",
            "PAX LOAD FACTOR (IN %)",
        ],
        ["JAN", 1, 1, 1, 60, 6, 10, 60],
        ["Monthly Traffic (Non- Scheduled Domestic Services)"],
        ["JAN", 1, 1, 1, 900, 90, 100, 90],
    ]


def test_direction_and_units_conserved(tmp_path: Path) -> None:
    path = tmp_path / "city.xlsx"
    write_book(path, city_rows())
    parsed = parse_city_pairs(path, "2024-01")
    assert parsed.reported_total == 60
    assert parsed.frame["passengers"].tolist() == [10, 0, 20, 30]
    assert parsed.frame["passengers"].dtype == "int64"
    assert parsed.frame[["seats", "asks", "load_factor"]].isna().all().all()
    assert parsed.rounded_cells == parsed.dash_cells == 1
    assert parsed.frame.iloc[0]["series"] == "DELHI → MUMBAI"
    total = tmp_path / "total.xlsx"
    write_book(total, total_rows())
    values = parse_totals(total, 2024)
    assert len(values) == 1
    assert values.iloc[0]["asks"] == 10_000
    assert values.iloc[0]["load_factor"] == 0.6


@pytest.mark.parametrize("failure", ["fraction", "negative", "blank", "unit", "total", "month"])
def test_rejects_unexplained_changes(tmp_path: Path, failure: str) -> None:
    rows = city_rows()
    if failure in {"fraction", "negative", "blank"}:
        rows[3][3] = {"fraction": 10.1, "negative": -1, "blank": None}[failure]
    elif failure == "unit":
        rows[1] = ["PASSENGERS ( IN THOUSAND )"]
    elif failure == "total":
        rows[-1][-1] = 99
    else:
        rows[0] = ["City Pair wise Traffic Statistics For February 2024"]
    path = tmp_path / "bad.xlsx"
    write_book(path, rows)
    with pytest.raises(ValueError, match=r"whole|nonnegative|Missing|unit|reconcile|title"):
        parse_city_pairs(path, "2024-01")


def test_pdf_raw_rows_require_continuity_and_total() -> None:
    text = """City Pair wise Passenger, Freight & Mail Traffic Statistics For May 2024 (Provisional)
1 DELHI MUMBAI 10 20 0.0 0.0 0.0 0.0
2 MUMBAI KOCHI 30 - 0.0 0.0 0.0 0.0
TOTAL 60 0.0 0.0
"""
    cities = {"DELHI", "MUMBAI", "KOCHI"}
    assert parse_pdf_text(text, Path("sample.pdf"), "2024-05", cities).reported_total == 60
    with pytest.raises(ValueError, match="Missing, duplicated"):
        parse_pdf_text(text.replace("2 MUMBAI", "3 MUMBAI"), Path("sample.pdf"), "2024-05", cities)
    with pytest.raises(ValueError, match="Ambiguous"):
        parse_pdf_text(text, Path("sample.pdf"), "2024-05", {"DELHI"})
    with pytest.raises(ValueError, match="reconcile"):
        parse_pdf_text(text.replace("TOTAL 60", "TOTAL 61"), Path("sample.pdf"), "2024-05", cities)


def test_prepare_totals_gaps_and_source_tamper(tmp_path: Path) -> None:
    raw, output = tmp_path / "raw", tmp_path / "out"
    raw.mkdir()
    city, total = raw / "city_pair-2024-01.xlsx", raw / "total-2024.xlsx"
    write_book(city, city_rows())
    rows = total_rows()
    rows.insert(3, ["FEB", 1, 1, 1, 60, 6, 10, 60])
    rows[2][4] = 61
    write_book(total, rows)
    inventory = []
    for path, kind, period in [(city, "city_pair", "2024-01"), (total, "total", "2024")]:
        path.with_name(path.name + ".receipt.json").write_text(
            json.dumps(
                source_fingerprint(path)
                | {"last_modified": "Mon, 19 Feb 2024 00:00:00 GMT", "version_md5_verified": True}
            ),
            encoding="utf-8",
        )
        inventory.append(
            {"file": path.name, "status": "downloaded", "kind": kind, "period": period}
        )
    (raw / "inventory.json").write_text(json.dumps(inventory), encoding="utf-8")
    quality = prepare(raw, output)
    assert quality["missing_months"] == ["2024-02"]
    assert len(quality["independent_total_mismatches"]) == 1  # type: ignore[arg-type]
    frame = pd.read_parquet(output / "city_pairs.parquet")
    assert frame["available_on"].min() == pd.Timestamp("2024-02-19")
    city.write_bytes(b"changed")
    with pytest.raises(ValueError, match="receipt mismatch"):
        prepare(raw, output)
