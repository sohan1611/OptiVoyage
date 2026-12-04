"""Write numeric plan results and diagnostics to an Excel workbook."""

import json
import unicodedata
from collections.abc import Iterable, Sequence
from datetime import UTC, date, datetime
from io import BytesIO
from itertools import chain
from math import isfinite

from openpyxl import Workbook  # type: ignore[import-untyped]
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE  # type: ignore[import-untyped]
from openpyxl.styles import Alignment, Font, PatternFill  # type: ignore[import-untyped]
from openpyxl.utils import get_column_letter  # type: ignore[import-untyped]
from openpyxl.worksheet.worksheet import Worksheet  # type: ignore[import-untyped]

from optivoyage_api import __version__
from optivoyage_api.schemas.models import (
    ConstraintDiagnostic,
    ExcludedOffer,
    PlanLine,
    PlanResponse,
)
from optivoyage_api.services.reporting.data import (
    COUNT,
    MONEY,
    NUMBER,
    PERCENT,
    TEXT,
    TITLE,
    ReportField,
    ReportProvenance,
    ReportValue,
    assumption_fields,
    binding_constraints,
    empty_reason,
    identity_fields,
    kpi_fields,
    solver_fields,
    top_line_fields,
    top_lines,
)

_LINE_FORMATS = {
    "quantity": COUNT,
    "lot_size": COUNT,
    "unit_cost": MONEY,
    "selling_price": MONEY,
    "salvage_value": MONEY,
    "spend": MONEY,
    "demand_p10": NUMBER,
    "demand_p50": NUMBER,
    "demand_p90": NUMBER,
    "expected_sales": NUMBER,
    "expected_profit": MONEY,
    "sell_through_probability": PERCENT,
    "critical_ratio": PERCENT,
}
_CONSTRAINT_FORMATS = {
    "destination_share": PERCENT,
    "supplier_share": PERCENT,
    "offer_availability": COUNT,
    "budget": MONEY,
    "lot_rounding": MONEY,
}


def _write_row(
    sheet: Worksheet, row: int, values: Iterable[ReportValue], formats: Sequence[str] = ()
) -> None:
    for column, value in enumerate(values, 1):
        if isinstance(value, datetime):
            value = value.astimezone(UTC).replace(tzinfo=None)
        elif isinstance(value, str):
            value = ILLEGAL_CHARACTERS_RE.sub("", value)
        cell = sheet.cell(row, column, value)
        if isinstance(value, str):
            # Preserve literal strings even when they look like Excel formulas or errors.
            cell.data_type = "s"
        elif isinstance(value, float) and isfinite(value):
            # Use the round-trip decimal spelling in the numeric cell. The default
            # writer limits float output to 16 significant digits.
            cell.value = repr(value)
            cell.data_type = "n"
        if isinstance(value, datetime):
            cell.number_format = 'yyyy-mm-dd hh:mm:ss" UTC"'
        elif isinstance(value, date):
            cell.number_format = "yyyy-mm-dd"
        elif column <= len(formats):
            cell.number_format = formats[column - 1]


def _header(sheet: Worksheet, names: Iterable[str], *, row: int = 1) -> None:
    for column, name in enumerate(names, 1):
        cell = sheet.cell(row, column, name)
        cell.font = Font(name="Calibri", color="FFFFFF", bold=True)
        cell.fill = PatternFill("solid", fgColor="20354A")


def _measure(value: object) -> int:
    if isinstance(value, datetime):
        return 25
    if isinstance(value, date):
        return 10
    if isinstance(value, str):
        return sum(2 if unicodedata.east_asian_width(char) in {"F", "W"} else 1 for char in value)
    return len(str(value))


def _finish(sheet: Worksheet, *, max_width: int = 45) -> None:
    sheet.freeze_panes = "A2"
    for column in sheet.columns:
        width = 12
        for cell in column:
            if cell.value is None:
                continue
            length = _measure(cell.value)
            if cell.number_format == MONEY:
                length = len(f"INR {float(cell.value):,.2f}")
            if length > max_width - 2 and cell.data_type == "s":
                cell.alignment = Alignment(wrap_text=True, vertical="top")
            width = max(width, length + 2)
        sheet.column_dimensions[get_column_letter(column[0].column)].width = min(width, max_width)


def _key_values(sheet: Worksheet, fields: Iterable[ReportField]) -> None:
    _header(sheet, ("Field", "Value"))
    for row, (key, value, number_format) in enumerate(fields, 2):
        _write_row(sheet, row, (key, value), (TEXT, number_format))
    _finish(sheet, max_width=85)


def _summary_fields(
    plan: PlanResponse, provenance: ReportProvenance | None
) -> Iterable[ReportField]:
    yield "Title", TITLE, TEXT
    yield from chain(
        identity_fields(plan, provenance),
        kpi_fields(plan),
        solver_fields(plan),
        assumption_fields(plan),
    )
    constraints = list(binding_constraints(plan))
    if not constraints:
        yield "Binding constraints", "None recorded", TEXT
    for constraint in constraints:
        yield f"Binding constraint {constraint.name}", constraint.detail, TEXT
    if not plan.lines:
        yield "Empty reason", empty_reason(plan), TEXT
    for rank, line in enumerate(top_lines(plan), 1):
        for key, value, number_format in top_line_fields(line):
            yield f"Top {rank} · {key}", value, number_format


def _lines(sheet: Worksheet, plan: PlanResponse) -> None:
    names = (*PlanLine.model_fields, "order_deadline")
    formats = tuple(_LINE_FORMATS.get(name, TEXT) for name in names)
    _header(sheet, names)
    for row, line in enumerate(plan.lines, 2):
        values = line.model_dump()
        values["reasons"] = json.dumps(values["reasons"], ensure_ascii=False)
        _write_row(sheet, row, (values[name] for name in names), formats)
    totals: dict[str, ReportValue] = {
        "line_id": "Totals",
        "quantity": plan.metrics.units_bought,
        "spend": plan.metrics.spend,
        "expected_profit": plan.metrics.expected_profit,
    }
    total_row = len(plan.lines) + 2
    _write_row(sheet, total_row, (totals.get(name) for name in names), formats)
    for cell in sheet[total_row]:
        cell.font = Font(name="Calibri", bold=True)
    _finish(sheet)


def _allocation(sheet: Worksheet, plan: PlanResponse) -> None:
    _header(sheet, ("Dimension", "Key", "Label", "Spend", "Units", "Expected profit"))
    dimensions = (
        ("Destination", plan.allocation.by_destination),
        ("Kind", plan.allocation.by_kind),
        ("Week", plan.allocation.by_week),
    )
    rows = ((name, entry) for name, entries in dimensions for entry in entries)
    for row, (name, entry) in enumerate(rows, 2):
        key = date.fromisoformat(entry.key) if name == "Week" else entry.key
        label = key if name == "Week" and entry.key == entry.label else entry.label
        _write_row(
            sheet,
            row,
            (name, key, label, entry.spend, entry.units, entry.expected_profit),
            (TEXT, TEXT, TEXT, MONEY, COUNT, MONEY),
        )
    _finish(sheet)


def _constraints(sheet: Worksheet, plan: PlanResponse) -> None:
    _header(sheet, ConstraintDiagnostic.model_fields)
    for row, item in enumerate(plan.constraints, 2):
        number_format = _CONSTRAINT_FORMATS[item.name]
        _write_row(
            sheet,
            row,
            (item.name, item.limit, item.used, item.slack, item.binding, item.detail),
            (TEXT, number_format, number_format, number_format),
        )
    section_row = len(plan.constraints) + 3
    sheet.cell(section_row, 1, "Excluded offers").font = Font(name="Calibri", bold=True, size=12)
    names = tuple(ExcludedOffer.model_fields)
    _header(sheet, names, row=section_row + 1)
    formats = tuple(
        MONEY if name in {"unit_cost", "expected_unit_margin"} else TEXT for name in names
    )
    for row, offer in enumerate(plan.excluded, section_row + 2):
        _write_row(sheet, row, (getattr(offer, name) for name in names), formats)
    _finish(sheet, max_width=65)


def build_xlsx(
    plan: PlanResponse, provenance: ReportProvenance | None, *, generated_at: datetime
) -> bytes:
    """Return five worksheets of saved INR amounts, inventory units, dates and metadata."""
    book = Workbook(iso_dates=True)
    summary = book.active
    assert summary is not None
    summary.title = "Summary"
    _key_values(summary, _summary_fields(plan, provenance))
    _lines(book.create_sheet("Lines"), plan)
    _allocation(book.create_sheet("Allocation"), plan)
    _constraints(book.create_sheet("Constraints"), plan)
    _key_values(
        book.create_sheet("Provenance"),
        chain(
            identity_fields(plan, provenance),
            (
                (
                    "Dataset generated at (UTC)",
                    provenance.dataset_generated_at if provenance else None,
                    TEXT,
                ),
                ("Model name", provenance.model_name if provenance else None, TEXT),
                ("Model version", provenance.model_version if provenance else None, TEXT),
                (
                    "Training data through",
                    provenance.training_data_end if provenance else None,
                    TEXT,
                ),
                ("Deadline status as-of", plan.status_as_of, TEXT),
                ("Forecast origin", provenance.forecast_origin if provenance else None, TEXT),
                ("Dataset revision", provenance.dataset_revision if provenance else None, TEXT),
                (
                    "Artifact build time (UTC)",
                    provenance.model_trained_at if provenance else None,
                    TEXT,
                ),
                ("Report generated at (UTC)", generated_at, TEXT),
                ("API version", __version__, TEXT),
            ),
            solver_fields(plan),
        ),
    )
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()
