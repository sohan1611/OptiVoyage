"""DGCA monthly city-pair observations and independent scheduled-domestic quality checks."""

import json
import posixpath
import re
import shutil
import subprocess
from calendar import month_name
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import numpy as np
import pandas as pd

from optivoyage.data.public.sources import source_fingerprint

type Cell = str | float | None
NS = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def xlsx_rows(path: Path) -> list[list[list[Cell]]]:
    """Read cached cell values from XLSX worksheets with stdlib ZIP/XML; never execute formulas."""
    with ZipFile(path) as archive:
        if sum(i.file_size for i in archive.infolist()) > 100_000_000:
            raise ValueError("Expanded XLSX exceeds 100 MB")
        strings: list[str] = []
        if "xl/sharedStrings.xml" in archive.namelist():
            strings = [
                "".join(i.itertext()) for i in ET.fromstring(archive.read("xl/sharedStrings.xml"))
            ]
        book = ET.fromstring(archive.read("xl/workbook.xml"))
        rels = {
            r.attrib["Id"]: r.attrib["Target"]
            for r in ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        }
        sheets: list[list[list[Cell]]] = []
        for sheet in book.findall("s:sheets/s:sheet", NS):
            rid = sheet.attrib[
                "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
            ]
            target = rels[rid]
            member = (
                target.lstrip("/") if target.startswith("/") else posixpath.normpath("xl/" + target)
            )
            if not member.startswith("xl/worksheets/"):
                raise ValueError("Unexpected XLSX worksheet relationship")
            rows: list[list[Cell]] = []
            for row in ET.fromstring(archive.read(member)).findall("s:sheetData/s:row", NS):
                values: list[Cell] = []
                for cell in row.findall("s:c", NS):
                    letters = re.match(r"[A-Z]+", cell.attrib["r"])
                    if letters is None:
                        raise ValueError("Invalid XLSX cell coordinate")
                    column = 0
                    for letter in letters[0]:
                        column = column * 26 + ord(letter) - ord("A") + 1
                    # Formatting-only cells can extend to XFD; these reports use A:Q.
                    if column > 64:
                        continue
                    values.extend([None] * max(0, column - len(values)))
                    kind, value = cell.get("t"), cell.findtext("s:v", namespaces=NS)
                    parsed: Cell = None
                    if kind == "inlineStr":
                        parsed = "".join(cell.find("s:is", NS).itertext())  # type: ignore[union-attr]
                    elif value is not None:
                        parsed = (
                            strings[int(value)]
                            if kind == "s"
                            else value
                            if kind in {"str", "e"}
                            else float(value)
                        )
                    values[column - 1] = parsed
                rows.append(values)
            sheets.append(rows)
        return sheets


def _text(value: Cell) -> str:
    return " ".join(str(value or "").upper().split())


def _number(value: Cell, *, dash_zero: bool = False) -> float:
    if dash_zero and _text(value) in {"-", "\u2013"}:
        return 0.0
    if value is None:
        raise ValueError("Missing numeric observation; do not impute a blank")
    try:
        number = float(str(value).replace(",", ""))
    except ValueError as exc:
        raise ValueError(f"Invalid numeric observation {value!r}") from exc
    if not np.isfinite(number) or number < 0:
        raise ValueError("Numeric observations must be finite and nonnegative")
    return number


@dataclass(frozen=True, slots=True)
class ParsedMonth:
    """Directional passenger table, reported workbook total and explicit normalization counts."""

    frame: pd.DataFrame
    reported_total: int
    dash_cells: int
    title: str
    rounded_cells: int
    duplicate_direction_rows: int
    self_route_rows: int


def parse_city_pairs(path: Path, month: str) -> ParsedMonth:
    """Parse one month to directional passengers in persons; seats/ASK/load factor are unavailable."""
    return _parse_city_rows(xlsx_rows(path), path, month)


def _parse_city_rows(sheets: list[list[list[Cell]]], path: Path, month: str) -> ParsedMonth:
    stamp = pd.Timestamp(month + "-01")
    records: list[dict[str, object]] = []
    totals: list[int] = []
    dash_cells = 0
    rounded_cells = 0
    title = ""
    for rows in sheets:
        active = False
        for raw in rows:
            row = raw + [None] * max(0, 9 - len(raw))
            label = " ".join(_text(v) for v in row)
            if "PAIR WISE" in label and "TRAFFIC STATISTICS" in label and str(stamp.year) in label:
                title = label.strip()
            if _text(row[1]) == "CITY 1" and _text(row[2]) == "CITY 2":
                if "PASSENGERS" not in _text(row[3]) or "TO CITY 2" not in _text(row[3]):
                    raise ValueError(f"Unrecognized passenger header in {path.name}")
                if "FROM CITY 2" not in _text(row[4]):
                    raise ValueError("Unrecognized reverse passenger header")
                units = " ".join(_text(v) for r in rows[:5] for v in r)
                if "IN NUMBER" not in units:
                    raise ValueError("Passenger unit changed or is unspecified")
                active = True
                continue
            if not active:
                continue
            if _text(row[0]) in {"TOTAL", "TOTALS"}:
                values = [v for v in row[3:5] if v is not None]
                if len(values) != 1:
                    raise ValueError("Ambiguous passenger total cell")
                value = _number(values[0])
                if abs(value - round(value)) > 0.000001:
                    raise ValueError("Fractional workbook total")
                totals.append(round(value))
                active = False
                continue
            if not re.fullmatch(r"[1-9]\d*(?:\.0)?", str(row[0])):
                continue
            city1, city2 = _text(row[1]), _text(row[2])
            if not city1 or not city2:
                raise ValueError(f"Invalid route labels in {path.name}")
            for origin, destination, cell in ((city1, city2, row[3]), (city2, city1, row[4])):
                passengers = _number(cell, dash_zero=True)
                dash_cells += int(_text(cell) in {"-", "\u2013"})
                if abs(passengers - round(passengers)) > 0.000001:
                    raise ValueError("Passenger counts must be whole persons")
                rounded_cells += int(passengers != round(passengers))
                records.append(
                    {
                        "month": stamp,
                        "origin": origin,
                        "destination": destination,
                        "series": origin + " → " + destination,
                        "passengers": round(passengers),
                        "seats": np.nan,
                        "asks": np.nan,
                        "load_factor": np.nan,
                        "source_file": path.name,
                    }
                )
    if not title or month_name[stamp.month][:3].upper() not in title:
        raise ValueError(f"Report title does not identify {month}: {path.name}")
    if len(totals) != 1 or not records:
        raise ValueError(f"Expected one populated city-pair table and total in {path.name}")
    frame = pd.DataFrame(records)
    duplicates = int(frame.duplicated(["month", "series"]).sum())
    self_rows = int(frame["origin"].eq(frame["destination"]).sum())
    if int(frame["passengers"].sum()) != totals[0]:
        raise ValueError(f"City-pair rows do not reconcile to workbook total in {path.name}")
    frame["passengers"] = frame["passengers"].astype("int64")
    if duplicates:
        frame = frame.groupby(
            ["month", "origin", "destination", "series", "source_file"], as_index=False
        ).agg(passengers=("passengers", "sum"))
        frame[["seats", "asks", "load_factor"]] = np.nan
    return ParsedMonth(frame, totals[0], dash_cells, title, rounded_cells, duplicates, self_rows)


def parse_pdf_text(text: str, path: Path, month: str, cities: set[str]) -> ParsedMonth:
    """Parse pdftotext -raw rows using exact known city labels; require serial continuity and total conservation."""
    if month == "2021-05":
        # The published row 103 has no text separator before its passenger count.
        text = text.replace("BIDAR AIRPORT, KARNATAKA465", "BIDAR AIRPORT, KARNATAKA 465")
    number = r"(?:[\d,]+(?:\.\d+)?|-)"
    pattern = re.compile(rf"^(\d+) (.+?) ((?:{number} ){{5}}{number})$")
    title = next((line for line in text.splitlines() if "Traffic Statistics For" in line), "")
    rows: list[list[Cell]] = [
        [title],
        ["PASSENGERS ( IN NUMBER )"],
        ["S.No.", "CITY 1", "CITY 2", "PASSENGERS TO CITY 2", "PASSENGERS FROM CITY 2"],
    ]
    serials: list[int] = []
    for line in text.splitlines():
        line = " ".join(line.split())
        match = pattern.fullmatch(line)
        if match:
            serial = int(match[1])
            label = _text(match[2])
            candidates = [
                (left, label[len(left) + 1 :])
                for left in cities
                if label.startswith(left + " ") and label[len(left) + 1 :] in cities
            ]
            if len(candidates) != 1:
                raise ValueError(f"Ambiguous PDF route label: {label}")
            left, right = candidates[0]
            values: list[Cell] = [
                v if v == "-" else float(v.replace(",", "")) for v in match[3].split()
            ]
            rows.append([float(serial), left, right, *values])
            serials.append(serial)
        elif match_total := re.fullmatch(rf"TOTAL ({number}) ({number}) ({number})", line):
            rows.append(["TOTAL", None, None, float(match_total[1].replace(",", ""))])
    if serials != list(range(1, len(serials) + 1)):
        raise ValueError("Missing, duplicated or reordered PDF rows")
    return _parse_city_rows([rows], path, month)


def parse_totals(path: Path, year: int) -> pd.DataFrame:
    """Read only scheduled domestic monthly totals; convert thousand ASK/RPK to kilometres and % to fraction."""
    records: list[dict[str, object]] = []
    month_map = {month_name[i][:3].upper(): i for i in range(1, 13)}
    for rows in xlsx_rows(path):
        active = False
        for raw in rows:
            row = raw + [None] * max(0, 8 - len(raw))
            label = " ".join(_text(v) for v in row)
            if "NON-SCHEDULED" in label or "NON- SCHEDULED" in label or "NONSCHEDULED" in label:
                active = False
            elif "SCHEDULED DOMESTIC SERVICES" in label:
                active = True
            if (
                active
                and _text(row[0]) == "MONTH"
                and ("IN NUMBER" not in _text(row[4]) or "IN THOUSAND" not in _text(row[6]))
            ):
                raise ValueError("Total Domestic passenger/ASK units changed")
            month = month_map.get(_text(row[0])[:3])
            if not active or month is None or row[4] is None:
                continue
            count = _number(row[4], dash_zero=True)
            if count % 1:
                raise ValueError("Fractional total passengers")
            ask = _number(row[6], dash_zero=True) * 1000
            rpk = _number(row[5], dash_zero=True) * 1000
            factor = _number(row[7], dash_zero=True) / 100
            if factor > 1 or (ask and abs(rpk / ask - factor) > 0.00011):
                raise ValueError("Published load factor differs from RPK/ASK")
            records.append(
                {
                    "month": pd.Timestamp(year=year, month=month, day=1),
                    "series": "TOTAL DOMESTIC",
                    "passengers": int(count),
                    "asks": ask,
                    "rpk": rpk,
                    "load_factor": factor,
                    "source_file": path.name,
                }
            )
    frame = pd.DataFrame(records)
    if frame.empty or frame.duplicated("month").any():
        raise ValueError(f"Missing or duplicate scheduled monthly totals in {path.name}")
    return frame


def prepare(raw_root: Path, output: Path) -> dict[str, object]:
    """Write tidy monthly Parquet and quality JSON; keep missing route/month observations missing."""
    inventory = json.loads((raw_root / "inventory.json").read_text(encoding="utf-8"))
    frames: list[pd.DataFrame] = []
    totals: list[pd.DataFrame] = []
    checks: list[dict[str, object]] = []
    for item in inventory:
        if item["status"] == "downloaded":
            source = raw_root / item["file"]
            receipt = json.loads(
                source.with_name(source.name + ".receipt.json").read_text(encoding="utf-8")
            )
            if any(receipt.get(k) != v for k, v in source_fingerprint(source).items()):
                raise ValueError(f"Source receipt mismatch: {source.name}")
    cities: set[str] = set()
    for path in sorted(raw_root.glob("city_pair-*.xlsx")):
        for rows in xlsx_rows(path):
            for row in rows:
                if len(row) >= 5 and re.fullmatch(r"[1-9]\d*(?:\.0)?", str(row[0])):
                    cities.update(_text(v) for v in row[1:3] if v)
    for item in inventory:
        if item["status"] != "downloaded":
            continue
        path = raw_root / item["file"]
        receipt = json.loads(
            path.with_name(path.name + ".receipt.json").read_text(encoding="utf-8")
        )
        if any(receipt.get(k) != v for k, v in source_fingerprint(path).items()):
            raise ValueError(f"Source receipt mismatch: {path.name}")
        if item["kind"] == "total":
            totals.append(parse_totals(path, int(item["period"])))
        else:
            if path.suffix == ".pdf":
                executable = shutil.which("pdftotext")
                if executable is None:
                    raise RuntimeError(
                        "PDF alternatives require installed pdftotext (validated with Xpdf 4.06)"
                    )
                text = subprocess.run(
                    [executable, "-raw", str(path), "-"],
                    check=True,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                ).stdout
                parsed = parse_pdf_text(text, path, item["period"], cities)
            else:
                parsed = parse_city_pairs(path, item["period"])
            if not receipt.get("version_md5_verified") or not receipt.get("last_modified"):
                raise ValueError("Record verified source version availability before preparation")
            available = pd.Timestamp(receipt["last_modified"]).tz_convert(None)
            frame = parsed.frame.copy()
            frame["available_on"] = max(
                available, pd.Timestamp(item["period"] + "-01") + pd.offsets.MonthBegin(1)
            )
            frames.append(frame)
            checks.append(
                {
                    "month": item["period"],
                    "file": path.name,
                    "passengers": parsed.reported_total,
                    "dash_passenger_cells_to_zero": parsed.dash_cells,
                    "floating_roundoff_cells": parsed.rounded_cells,
                    "duplicate_direction_rows_summed": parsed.duplicate_direction_rows,
                    "published_self_route_direction_rows": parsed.self_route_rows,
                }
            )
    if not frames or not totals:
        raise ValueError("Require city-pair reports and independent Total Domestic workbooks")
    panel = pd.concat(frames, ignore_index=True).sort_values(["month", "series"], ignore_index=True)
    total = pd.concat(totals, ignore_index=True).sort_values("month", ignore_index=True)
    monthly = (
        panel.groupby("month", as_index=False)["passengers"]
        .sum()
        .merge(
            total[["month", "passengers"]],
            on="month",
            how="outer",
            suffixes=("_city_pair", "_dgca"),
            validate="one_to_one",
        )
    )
    monthly["difference"] = monthly["passengers_city_pair"] - monthly["passengers_dgca"]
    monthly["relative_difference"] = monthly["difference"] / monthly["passengers_dgca"].replace(
        0, np.nan
    )
    first, last = panel["month"].min(), max(panel["month"].max(), total["month"].max())
    observed = pd.DatetimeIndex(panel["month"].unique())
    gaps = pd.date_range(first, last, freq="MS").difference(observed).strftime("%Y-%m").tolist()
    mismatches = monthly.loc[monthly["difference"].fillna(0).ne(0)].copy()
    quality: dict[str, object] = {
        "first_month": str(first.date()),
        "last_month": str(last.date()),
        "months": len(observed),
        "rows": len(panel),
        "directional_series": panel["series"].nunique(),
        "missing_months": gaps,
        "download_failures": [i for i in inventory if i["status"] != "downloaded"],
        "normalizations": checks,
        "manual_value_fixes": [],
        "manual_extraction_fixes": [
            "2021-05 PDF row 103: separate 'BIDAR AIRPORT, KARNATAKA465' into city label and 465 passengers; no numeric value changed."
        ]
        if any(i["file"] == "city_pair-2021-05.pdf" for i in inventory)
        else [],
        "independent_total_mismatches": json.loads(
            mismatches.to_json(orient="records", date_format="iso")
        ),
        "total_comparison": json.loads(monthly.to_json(orient="records", date_format="iso")),
        "units": "Passengers: persons int64; Total Domestic ASK/RPK: km float64 (raw thousand multiplied by 1000); load_factor: fraction (raw percent divided by 100). No city-pair seat, ASK or load-factor observations.",
        "route_absence": "Missing, never zero-filled; city labels uppercased and whitespace collapsed only, no speculative airport aliases.",
    }
    output.mkdir(parents=True, exist_ok=True)
    panel.to_parquet(output / "city_pairs.parquet", index=False)
    total.to_parquet(output / "domestic_totals.parquet", index=False)
    (output / "quality.json").write_text(
        json.dumps(quality, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    return quality
