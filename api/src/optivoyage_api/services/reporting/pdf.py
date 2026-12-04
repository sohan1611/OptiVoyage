"""Render an A4 executive report using PDF core fonts and uncompressed text streams."""

from datetime import UTC, date, datetime
from io import BytesIO
from textwrap import wrap

from optivoyage_api.schemas.models import PlanResponse
from optivoyage_api.services.reporting.data import (
    COUNT,
    MONEY,
    NUMBER,
    PERCENT,
    TITLE,
    TOP_COLUMNS,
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

_WIDTH = 595
_HEIGHT = 842
_LEFT = 40
_RIGHT = _WIDTH - _LEFT
# Conservative Helvetica advances in ems, including the bold font.
_ADVANCES = {
    **dict.fromkeys(" il,.", 0.29),
    **dict.fromkeys("-frtj", 0.41),
    **dict.fromkeys("abcdeghknopqsuvxyz", 0.62),
    **dict.fromkeys("ABCDEFGHIJKLMNOPQRSTUVWXYZw", 0.79),
    "I": 0.29,
    "M": 0.84,
    "m": 0.9,
    "W": 0.95,
}


def _winansi(value: str) -> str:
    return (
        "".join(char if char.isprintable() else " " for char in value)
        .encode("cp1252", errors="replace")
        .decode("cp1252")
    )


def _literal(value: str) -> str:
    return value.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _fit(value: str, size: float, width: float) -> str:
    used = 0.0
    end = 0
    for index, char in enumerate(value):
        used += _ADVANCES.get(char, 0.56 if char.isascii() and char.isdigit() else 1.0) * size
        if used > width:
            return value[:end] + "…"
        if used <= width - size:
            end = index + 1
    return value


def _display(value: ReportValue, number_format: str, *, with_currency: bool = True) -> str:
    if value is None:
        return "Not available"
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat(timespec="seconds")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, str):
        return value
    if number_format == MONEY:
        return ("INR " if with_currency else "") + f"{value:,.2f}"
    if number_format == PERCENT:
        return f"{value:.2%}"
    if number_format == COUNT:
        return f"{value:,d}" if isinstance(value, int) else f"{value:,.0f}"
    if number_format == NUMBER:
        return f"{value:,.4g}"
    return str(value)


class _Page:
    def __init__(self) -> None:
        self.commands: list[str] = []
        self.y = 793

    def text(
        self, x: int, value: str, *, size: float = 10, bold: bool = False, width: int | None = None
    ) -> None:
        value = _fit(_winansi(value), size, width if width is not None else _RIGHT - x)
        font = "F2" if bold else "F1"
        self.commands.append(
            f"BT /{font} {size:g} Tf 0.12 0.17 0.23 rg 1 0 0 1 {x} {self.y} Tm "
            f"({_literal(value)}) Tj ET"
        )

    def rule(self) -> None:
        self.commands.append(f"0.77 0.83 0.87 RG 0.5 w {_LEFT} {self.y} m {_RIGHT} {self.y} l S")

    def title(self, title: str) -> None:
        self.text(_LEFT, title, size=23, bold=True)
        self.y -= 27

    def heading(self, title: str) -> None:
        self.y -= 12
        self.text(_LEFT, title, size=13, bold=True)
        self.y -= 6
        self.rule()
        self.y -= 15

    def fields(self, fields: tuple[ReportField, ...]) -> None:
        for label, value, number_format in fields:
            self.text(_LEFT, label, bold=True)
            self.text(194, _display(value, number_format))
            self.y -= 16

    def paragraph(self, value: str, *, lines: int = 3) -> None:
        for line in wrap(_winansi(value), width=79, max_lines=lines, placeholder="…"):
            self.text(_LEFT, line, size=9)
            self.y -= 13

    def table_row(self, values: list[str], *, heading: bool = False) -> None:
        x = _LEFT
        widths = (108, 68, 72, 58, 33, 53, 56, 67)
        for column, (value, width) in enumerate(zip(values, widths, strict=True)):
            size = 7 if heading else 8
            available = width - 4
            value = _winansi(value)
            fitted = _fit(value, size, available)
            if not heading and fitted != value:
                if column < 3:
                    prefix = fitted[:-1]
                    first = prefix.rpartition(" ")[0] or prefix
                    self.text(x, first, size=size, width=available)
                    self.y -= 9
                    value = value[len(first) :].lstrip()
                    self.text(x, value, size=size, width=available)
                    self.y += 9
                    x += width
                    continue
                size = 6
            self.text(x, value, size=size, bold=heading, width=available)
            x += width
        self.y -= 6 if heading else 15
        self.rule()
        self.y -= 11

    def stream(self, number: int) -> bytes:
        self.y = 39
        self.rule()
        self.y -= 13
        self.text(_LEFT, "OptiVoyage | Decision support", size=8)
        self.text(505, f"{number} / 2", size=8)
        content = ("\n".join(self.commands) + "\n").encode("cp1252")
        return f"<< /Length {len(content)} >>\nstream\n".encode() + content + b"endstream"


def _document(pages: tuple[_Page, _Page]) -> bytes:
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [5 0 R 7 0 R] /Count 2 >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
    ]
    for number, page in enumerate(pages, 1):
        stream_id = len(objects) + 2
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {_WIDTH} {_HEIGHT}] "
            f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {stream_id} 0 R >>".encode()
        )
        objects.append(page.stream(number))

    buffer = BytesIO()
    buffer.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for index, obj in enumerate(objects, 1):
        offsets.append(buffer.tell())
        buffer.write(f"{index} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = buffer.tell()
    buffer.write(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        buffer.write(f"{offset:010d} 00000 n \n".encode())
    buffer.write(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return buffer.getvalue()


def build_pdf(plan: PlanResponse, provenance: ReportProvenance | None) -> bytes:
    """Return two A4 pages of executive metrics in INR and inventory units."""
    summary = _Page()
    summary.title(TITLE)
    identity = identity_fields(plan, provenance)
    summary.text(_LEFT, str(identity[-1][1]), bold=True)
    summary.y -= 24
    summary.fields(identity[:-1])
    if provenance is not None and provenance.model_version is not None:
        summary.text(_LEFT, f"Model version {provenance.model_version}")
        summary.y -= 13
        if provenance.training_data_end is not None:
            summary.text(_LEFT, f"Training data through {provenance.training_data_end.isoformat()}")
            summary.y -= 13

    metrics = kpi_fields(plan)
    summary.heading("Portfolio overview")
    summary.fields(metrics)
    summary.heading("Solver outcome")
    solver = solver_fields(plan)
    summary.fields(solver[:-1])
    summary.paragraph(f"Fallback reason — {_display(solver[-1][1], solver[-1][2])}")
    summary.heading("Request assumptions")
    summary.fields(assumption_fields(plan))

    detail = _Page()
    detail.title("Portfolio detail")
    detail.fields((identity[0],))
    detail.heading("Top 10 lines by expected profit")
    if not plan.lines:
        detail.paragraph(f"No inventory lines. Empty reason — {empty_reason(plan)}")
    else:
        detail.paragraph("All monetary amounts in the table are in INR.")
        detail.table_row([label for label, _, _ in TOP_COLUMNS], heading=True)
        for line in top_lines(plan):
            detail.table_row(
                [
                    _display(value, number_format, with_currency=False)
                    for _, value, number_format in top_line_fields(line)
                ]
            )

    detail.heading("Risk and binding constraints")
    detail.fields(tuple(field for field in metrics if field[0] in {"VaR 95", "CVaR 95"}))
    binding = list(binding_constraints(plan))
    if binding:
        for constraint in binding:
            detail.paragraph(f"{constraint.name} — {constraint.detail}")
            detail.y -= 4
    else:
        detail.paragraph("No binding constraints recorded.")
    return _document((summary, detail))
