"""Binary plan reports, saved provenance and spreadsheet data safety."""

import re
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

from optivoyage_api.schemas.models import PlanLine, PlanResponse
from optivoyage_api.services.plans import PlanCache
from optivoyage_api.services.reporting.xlsx import _write_row

PLANS = "/api/v1/plans"
PAISA = Decimal("0.01")


@pytest.fixture
def plan(client: TestClient) -> PlanResponse:
    response = client.post(PLANS, json={"budget": 50_000_000, "max_supplier_share": 0.01})
    assert response.status_code == 201, response.text
    result = PlanResponse.model_validate(response.json())
    assert result.lines
    return result


def _values(workbook: Workbook, sheet: str) -> dict:
    return dict(workbook[sheet].values)


def _assert_pdf(content: bytes) -> None:
    assert content.startswith(b"%PDF-1.4")
    assert content.count(b"/MediaBox [0 0 595 842]") == 2
    xref = re.search(rb"startxref\n(\d+)\n%%EOF", content)
    assert xref is not None
    assert content[int(xref[1]) :].startswith(b"xref\n")


def test_report_downloads_reconcile(client: TestClient, plan: PlanResponse) -> None:
    meta = client.get("/api/v1/meta").json()["dataset"]
    url = f"{PLANS}/{plan.plan_id}/report"
    pdf = client.get(f"{url}.pdf")
    assert pdf.status_code == 200
    assert pdf.headers["Content-Type"] == "application/pdf"
    basename = f"optivoyage-plan-{plan.plan_id}-{meta['as_of']}"
    assert pdf.headers["Content-Disposition"] == f'attachment; filename="{basename}.pdf"'
    _assert_pdf(pdf.content)
    for value in (plan.metrics.spend, plan.metrics.expected_profit):
        assert f"(INR {value:,.2f}) Tj".encode() in pdf.content
    assert b"Simulated data \x97 decision support, not executed orders" in pdf.content
    assert f"({meta['as_of']}) Tj".encode() in pdf.content
    assert b"Top 10 lines by expected profit" in pdf.content
    assert b"Risk and binding constraints" in pdf.content

    xlsx = client.get(f"{url}.xlsx")
    assert xlsx.status_code == 200
    assert xlsx.headers["Content-Type"] == (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert xlsx.headers["Content-Disposition"] == f'attachment; filename="{basename}.xlsx"'
    book = load_workbook(BytesIO(xlsx.content))
    assert book.sheetnames == ["Summary", "Lines", "Allocation", "Constraints", "Provenance"]
    assert all(sheet.freeze_panes == "A2" for sheet in book.worksheets)
    rows = list(book["Lines"].values)
    columns = rows[0]
    assert columns == (*PlanLine.model_fields, "order_deadline")
    lines = [dict(zip(columns, row, strict=True)) for row in rows[1:-1]]
    totals = dict(zip(columns, rows[-1], strict=True))
    assert len(lines) == len(plan.lines) == plan.metrics.lines
    assert totals["line_id"] == "Totals"
    assert (
        sum(line["quantity"] for line in lines) == totals["quantity"] == plan.metrics.units_bought
    )
    assert lines[0]["travel_week"] == plan.lines[0].travel_week
    assert lines[0]["buy_by"] == plan.lines[0].buy_by
    assert lines[0]["order_deadline"] == plan.lines[0].order_deadline
    assert lines[0]["deadline_status"] == plan.lines[0].deadline_status
    for key in ("spend", "expected_profit"):
        values = [line[key] for line in lines]
        expected = getattr(plan.metrics, key)
        assert values == [getattr(line, key) for line in plan.lines]
        assert sum(Decimal(str(value)) for value in values).quantize(PAISA) == Decimal(
            f"{expected:.2f}"
        )
        assert totals[key] == expected
        total_cell = book["Lines"].cell(len(rows), columns.index(key) + 1)
        assert total_cell.data_type == "n"
        assert "INR" in total_cell.number_format

    summary = _values(book, "Summary")
    assert summary["Plan ID"] == plan.plan_id
    assert summary["Dataset"] == meta["preset"]
    assert summary["Actual method"] == plan.solver.actual
    assert summary["As-of / forecast cutoff"] == date.fromisoformat(meta["as_of"])
    ranked = sorted(plan.lines, key=lambda line: line.expected_profit, reverse=True)[:10]
    assert [summary[f"Top {rank} · Product"] for rank in range(1, len(ranked) + 1)] == [
        line.product_name for line in ranked
    ]
    allocation = list(book["Allocation"].values)[1:]
    assert {row[0] for row in allocation} == {"Destination", "Kind", "Week"}
    assert all(isinstance(row[1], date) for row in allocation if row[0] == "Week")
    diagnostics = list(book["Constraints"].values)
    assert [row[0] for row in diagnostics[1 : len(plan.constraints) + 1]] == [
        item.name for item in plan.constraints
    ]
    assert plan.excluded
    assert diagnostics[-1][0] == plan.excluded[-1].offer_id
    provenance = _values(book, "Provenance")
    assert isinstance(provenance["Report generated at (UTC)"], datetime)
    assert provenance["Model name"] == "seasonal_naive"
    assert provenance["Model version"]
    assert provenance["API version"]


@pytest.mark.parametrize("prefix", ["=", "+", "-", "@", "\t", "\r"])
def test_xlsx_data_text_is_literal(prefix: str) -> None:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    value = prefix + 'HYPERLINK("https://example.test")'
    _write_row(sheet, 1, (value, -10, 0.5))
    stream = BytesIO()
    book.save(stream)
    cells = list(load_workbook(BytesIO(stream.getvalue())).active.rows)[-1]
    # XML readers normalize literal carriage returns to newlines.
    assert cells[0].value.replace("\r", "\n") == value.replace("\r", "\n")
    assert [cell.value for cell in cells[1:]] == [-10, 0.5]
    assert [cell.data_type for cell in cells] == ["s", "n", "n"]


def test_export_escapes_names_and_sanitizes_internal_details(
    application: FastAPI, client: TestClient, plan: PlanResponse
) -> None:
    name = '=HYPERLINK("x")'
    line = plan.lines[0].model_copy(
        update={
            "product_name": name,
            "supplier_name": r"A(船)\B",
            "spend": 35.25,
            "expected_profit": -2.5,
        }
    )
    metrics = plan.metrics.model_copy(
        update={
            "spend": line.spend,
            "expected_profit": line.expected_profit,
            "units_bought": line.quantity,
        }
    )
    solver = plan.solver.model_copy(
        update={"fallback_reason": r"MILP solver failed: C:\private\solver.log"}
    )
    new_id = 'report "copy"'
    copy = plan.model_copy(
        update={"plan_id": new_id, "lines": [line], "metrics": metrics, "solver": solver}
    )
    cache: PlanCache = application.state.plan_cache
    cache.put(copy)
    url = f"{PLANS}/{new_id}/report"
    pdf = client.get(f"{url}.pdf")
    assert pdf.status_code == 200
    assert 'filename="optivoyage-plan-report__copy-' in pdf.headers["Content-Disposition"]
    assert rb'(=HYPERLINK\("x"\)) Tj' in pdf.content
    assert rb"(A\(?\)\\B) Tj" in pdf.content
    assert b"solver.log" not in pdf.content
    assert b"MILP solver failed" in pdf.content
    xlsx = client.get(f"{url}.xlsx")
    assert xlsx.status_code == 200
    book = load_workbook(BytesIO(xlsx.content))
    columns = tuple(PlanLine.model_fields)
    product = book["Lines"].cell(2, columns.index("product_name") + 1)
    assert product.value == name
    assert product.data_type == "s"
    rows = list(book["Lines"].values)
    for key in ("spend", "expected_profit", "quantity"):
        index = columns.index(key)
        assert rows[1][index] == rows[2][index] == getattr(line, key)
    assert (
        _values(book, "Summary")["Fallback reason"]
        == "The MILP solver failed. The plan used the greedy fallback."
    )


def test_reports_record_provenance_on_reload(
    application: FastAPI, client: TestClient, plan: PlanResponse
) -> None:
    meta = client.get("/api/v1/meta").json()["dataset"]
    application.state.plan_cache = PlanCache(
        engine=application.state.database, status_as_of=plan.status_as_of
    )
    response = client.get(f"{PLANS}/{plan.plan_id}/report.xlsx")
    assert response.status_code == 200
    assert response.headers["Content-Disposition"].endswith(f'-{meta["as_of"]}.xlsx"')
    provenance = _values(load_workbook(BytesIO(response.content)), "Provenance")
    assert provenance["Dataset"] == meta["preset"]
    assert provenance["As-of / forecast cutoff"] == date.fromisoformat(meta["as_of"])
    cutoff = provenance["Training data through"]
    assert cutoff == provenance["Forecast origin"]
    pdf = client.get(f"{PLANS}/{plan.plan_id}/report.pdf")
    assert f"Training data through {cutoff.isoformat()}".encode() in pdf.content
    assert f"Model version {provenance['Model version']}".encode() in pdf.content


def test_legacy_plan_provenance_is_marked_unrecorded(
    application: FastAPI, client: TestClient, plan: PlanResponse
) -> None:
    database = application.state.database
    legacy = plan.model_copy(update={"plan_id": "legacy-report-plan"})
    PlanCache(engine=database, status_as_of=plan.status_as_of).put(legacy)
    application.state.plan_cache = PlanCache(engine=database, status_as_of=plan.status_as_of)
    response = client.get(f"{PLANS}/{legacy.plan_id}/report.xlsx")
    assert response.status_code == 200
    assert response.headers["Content-Disposition"].endswith('-unknown.xlsx"')
    provenance = _values(load_workbook(BytesIO(response.content)), "Provenance")
    assert provenance["Dataset"] == provenance["As-of / forecast cutoff"] == "Not recorded"
    saved = client.get(f"{PLANS}/{legacy.plan_id}").json()
    assert saved["as_of"] is None
    assert saved["status_as_of"] == plan.status_as_of.isoformat()


def test_empty_plan_reports(client: TestClient) -> None:
    response = client.post(PLANS, json={"budget": 1})
    assert response.status_code == 201
    plan = PlanResponse.model_validate(response.json())
    assert not plan.lines
    assert plan.empty_reason is not None
    url = f"{PLANS}/{plan.plan_id}/report"
    pdf = client.get(f"{url}.pdf")
    assert pdf.status_code == 200
    _assert_pdf(pdf.content)
    assert plan.empty_reason.encode() in pdf.content
    xlsx = client.get(f"{url}.xlsx")
    assert xlsx.status_code == 200
    book = load_workbook(BytesIO(xlsx.content))
    assert _values(book, "Summary")["Empty reason"] == plan.empty_reason
    assert book["Lines"].max_row == 2
    assert book["Allocation"].max_row == 1


@pytest.mark.parametrize("extension", ["pdf", "xlsx"])
def test_unknown_plan_report(client: TestClient, extension: str) -> None:
    expected = client.get(f"{PLANS}/missing")
    report = client.get(f"{PLANS}/missing/report.{extension}")
    assert report.status_code == expected.status_code == 404
    assert report.headers["Content-Type"] == "application/problem+json"
    assert report.json()["detail"] == expected.json()["detail"]
