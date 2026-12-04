"""Procurement calendars and reconciled financials at the dataset decision week."""

from datetime import date, timedelta
from itertools import pairwise
from typing import cast

import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from optivoyage.data.store import DatasetStore
from optivoyage.domain.time import week_start
from optivoyage.pipeline.planning import PlanningContext
from optivoyage_api.schemas.models import PlanResponse
from optivoyage_api.services import calendar
from optivoyage_api.services.financials import build_financials
from optivoyage_api.services.plans import PlanCache
from optivoyage_api.settings import Settings

API = "/api/v1"
WEEK = timedelta(weeks=1)


@pytest.fixture
def plan(client: TestClient) -> PlanResponse:
    response = client.post(f"{API}/plans", json={"budget": 50_000_000})
    assert response.status_code == 201, response.text
    plan = PlanResponse.model_validate(response.json())
    assert plan.lines
    return plan


def test_calendar_plan_kinds_alignment_and_filters(
    client: TestClient, application: FastAPI, plan: PlanResponse
) -> None:
    context = cast(PlanningContext, application.state.planning_context)
    decision = week_start(context.store.config.as_of).date()
    application.state.settings = cast(Settings, application.state.settings).model_copy(
        update={"timezone": "UTC"}
    )
    response = client.get(
        f"{API}/calendar",
        params={"plan_id": plan.plan_id, "from": (decision - 10 * WEEK).isoformat()},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["timezone"] == "UTC"
    assert body["as_of"] == decision.isoformat()
    assert body["to"] == week_start(context.store.config.horizon_end).date().isoformat()
    assert {item["kind"] for item in body["items"]} == {
        "purchase_window",
        "quote_expiry",
        "release_deadline",
        "markdown",
        "event",
        "demand_peak",
    }
    assert all(date.fromisoformat(row["week"]).weekday() == 0 for row in body["weeks"])
    keys = [(item["date"] or item["week"], item["kind"]) for item in body["items"]]
    assert keys == sorted(keys)
    by_offer = {line.offer_id: line for line in plan.lines}
    release = context.suppliers.set_index("supplier_id")["release_days"]
    for item in body["items"]:
        assert item["link"].startswith("/app/")
        assert item["plan_id"] == plan.plan_id
        if item["date"] is not None:
            assert week_start(item["date"]).date().isoformat() == item["week"]
        if (item["date"] or item["week"]) > body["as_of"]:
            assert item["basis"] == "projected"
        if item["kind"] in {"purchase_window", "quote_expiry"}:
            line = by_offer[item["offer_id"]]
            assert item["date"] == line.buy_by.isoformat()
            assert item["order_deadline"] == line.order_deadline.isoformat()
            assert item["deadline_status"] == line.deadline_status
        if item["kind"] == "release_deadline":
            line = by_offer[item["offer_id"]]
            assert (
                item["date"]
                == (
                    line.travel_week - timedelta(days=int(release.loc[line.supplier_id]))
                ).isoformat()
            )
    peaks = [item["week"] for item in body["items"] if item["kind"] == "demand_peak"]
    observed = [row for row in body["weeks"] if row["demand_index"] is not None]
    top = sorted(observed, key=lambda row: (-row["demand_index"], row["week"]))
    assert set(peaks) == {row["week"] for row in top[: (len(top) + 9) // 10]}

    line = plan.lines[0]
    filtered = client.get(
        f"{API}/calendar",
        params={
            "plan_id": plan.plan_id,
            "destination_id": line.destination_id,
            "supplier_id": line.supplier_id,
            "kinds": ["quote_expiry", "markdown"],
            "from": (decision - 10 * WEEK).isoformat(),
        },
    ).json()
    assert filtered["items"]
    assert all(
        item["destination_id"] == line.destination_id
        and item["supplier_id"] == line.supplier_id
        and item["kind"] in {"quote_expiry", "markdown"}
        for item in filtered["items"]
    )


def test_calendar_quote_cutoff_status_and_truncation(
    client: TestClient, application: FastAPI, plan: PlanResponse, monkeypatch: pytest.MonkeyPatch
) -> None:
    context = cast(PlanningContext, application.state.planning_context)
    decision = week_start(context.store.config.as_of).date()
    lines = plan.lines[:3]
    assert len(lines) == 3
    revised = [
        line.model_copy(update={"buy_by": day})
        for line, day in zip(
            lines, (decision - WEEK, decision + WEEK, decision + 2 * WEEK), strict=True
        )
    ]
    copy = plan.model_copy(update={"plan_id": "calendar-status-plan", "lines": revised})
    application.state.plan_cache.put(copy)
    store_table = DatasetStore.table

    def table(store: DatasetStore, name: str) -> pd.DataFrame:
        if name == "rate_quotes":
            return pd.DataFrame(
                [
                    {
                        "product_id": line.product_id,
                        "stay_week": pd.Timestamp(line.travel_week),
                        "quote_week": pd.Timestamp(day),
                        "market_rate": 1_000.0,
                    }
                    for line, days in zip(
                        lines,
                        ((decision,), (decision - WEEK,), (decision - 2 * WEEK, decision + WEEK)),
                        strict=True,
                    )
                    for day in days
                ]
            )
        if name == "allotment_offers":
            return pd.DataFrame(
                [
                    {
                        "offer_id": name,
                        "product_id": lines[0].product_id,
                        "travel_week": pd.Timestamp(decision + 4 * WEEK),
                        "offer_week": pd.Timestamp(day),
                        "available_units": 50,
                    }
                    for name, day in (("known-offer", decision), ("future-offer", decision + WEEK))
                ]
            )
        return store_table(store, name)

    monkeypatch.setattr(DatasetStore, "table", table)
    params = {
        "plan_id": copy.plan_id,
        "kinds": "quote_expiry",
        "from": (decision - WEEK).isoformat(),
    }
    result = client.get(f"{API}/calendar", params=params)
    assert result.status_code == 200, result.text
    rows = result.json()["items"]
    assert [(row["date"], row["status"]) for row in rows] == [
        ((decision - WEEK).isoformat(), "expired"),
        ((decision + WEEK).isoformat(), "due_soon"),
        ((decision + 2 * WEEK).isoformat(), "stale"),
    ]
    assert rows[1]["basis"] == rows[2]["basis"] == "projected"
    catalog = client.get(f"{API}/calendar", params={"kinds": "purchase_window"}).json()
    assert {item["offer_id"] for item in catalog["items"]} == {"known-offer"}
    assert catalog["items"][0]["link"] == (
        f"/app/pricing?product={lines[0].product_id}&week={(decision + 4 * WEEK).isoformat()}"
    )
    monkeypatch.setattr(calendar, "MAX_ITEMS", 2)
    limited = client.get(f"{API}/calendar", params=params).json()
    assert limited["truncated"] is True
    assert limited["items"] == rows[:2]


@pytest.mark.parametrize(
    "params",
    [{"from": "2026-11-17"}, {"from": "2026-12-07", "to": "2026-11-30"}, {"kinds": "other"}],
)
def test_calendar_validates_window_and_kinds(client: TestClient, params: dict[str, str]) -> None:
    response = client.get(f"{API}/calendar", params=params)
    assert response.status_code == 422
    assert response.headers["content-type"] == "application/problem+json"


def test_projected_financials_match_saved_plan(client: TestClient, plan: PlanResponse) -> None:
    response = client.get(f"{API}/plans/{plan.plan_id}/financials")
    assert response.status_code == 200, response.text
    body = response.json()
    summary = body["summary"]
    metrics = plan.metrics
    assert (body["currency"], body["basis"], body["realized"]) == ("INR", "projected", None)
    assert body["realized_reason"]
    assert summary["budget"] == metrics.budget
    assert summary["committed_capital"] == summary["expected_cost"] == metrics.spend
    assert summary["remaining_budget"] == metrics.budget - metrics.spend
    assert summary["expected_revenue"] == metrics.expected_revenue
    assert summary["expected_profit"] == metrics.expected_profit
    assert summary["expected_salvage"] == pytest.approx(
        sum(line.salvage_value * (line.quantity - line.expected_sales) for line in plan.lines)
    )
    assert summary["expected_refunds"] is None
    assert "expected_refunds" in body["not_modeled"]
    assert body["reconciliation"]["difference"] == 0
    assert sum(row["amount"] for row in body["payments"]) == metrics.spend
    assert sum(row["outflows"] for row in body["cash_flow"]) == metrics.spend
    assert sum(row["inflows"] for row in body["cash_flow"]) == metrics.expected_revenue
    assert {row["terms"] for row in body["payments"]} == {"prepaid", "deferred"}
    for payment in body["payments"]:
        if payment["terms"] == "prepaid":
            assert payment["due_date"] in {
                line.buy_by.isoformat()
                for line in plan.lines
                if line.supplier_id == payment["supplier_id"]
            }
            assert payment["reason"] is None
        else:
            assert payment["due_date"] is None
            assert payment["reason"]
    reserved = next(row for row in body["cash_flow"] if row["week"] == body["as_of"])
    assert reserved["unscheduled_outflows"] == pytest.approx(
        sum(row["amount"] for row in body["payments"] if row["due_date"] is None)
    )
    assert all(
        date.fromisoformat(row["week"]).weekday() == 0 and row["basis"] == "projected"
        for row in body["cash_flow"]
    )
    weeks = [date.fromisoformat(bucket["week"]) for bucket in body["cash_flow"]]
    assert all(right - left == WEEK for left, right in pairwise(weeks))
    for bucket in body["cash_flow"]:
        expected = sum(
            line.selling_price * line.expected_sales
            + line.salvage_value * (line.quantity - line.expected_sales)
            for line in plan.lines
            if line.travel_week.isoformat() == bucket["week"]
        )
        assert bucket["inflows"] == pytest.approx(expected)
    assert body["cash_flow"][-1]["running_balance"] == pytest.approx(
        metrics.budget + metrics.expected_revenue - metrics.spend
    )


def test_financials_include_only_cutoff_compatible_ledger(
    client: TestClient, plan: PlanResponse
) -> None:
    session = client.post(f"{API}/sim/sessions", json={"plan_id": plan.plan_id, "seed": 7})
    assert session.status_code == 201, session.text
    session_id = session.json()["session_id"]
    ledger = client.get(f"{API}/sim/sessions/{session_id}/ledger").json()
    url = f"{API}/plans/{plan.plan_id}/financials"
    realized = client.get(url).json()["realized"]
    assert realized == {
        "basis": "realized",
        "session_id": session_id,
        "revealed_week": ledger["revealed_week"],
        **{key: ledger["totals"][f"{key}_inr"] for key in ("cost", "revenue", "profit")},
    }
    advanced = client.post(f"{API}/sim/sessions/{session_id}/advance", json={"weeks": 1})
    assert advanced.status_code == 200, advanced.text
    projected = client.get(url).json()
    assert projected["realized"] is None
    assert "cutoff" in projected["realized_reason"]


def test_unsupported_breakdowns_and_scenario_basis(plan: PlanResponse) -> None:
    changed = plan.model_copy(
        update={
            "metrics": plan.metrics.model_copy(
                update={
                    "expected_profit": plan.metrics.expected_profit + 100,
                    "expected_unsold_cost": plan.metrics.expected_unsold_cost + 100,
                    "method": "milp_cvar",
                }
            )
        }
    )
    financials = build_financials(changed, date(2026, 11, 16), {}, None, "No ledger.")
    assert financials.summary.expected_salvage is None
    assert "expected_salvage" in financials.not_modeled
    assert all(
        row.terms is None and row.due_date is None and row.reason for row in financials.payments
    )
    assert financials.reconciliation.basis_adjustment == pytest.approx(100)
    assert "scenario-based" in (financials.reconciliation.basis_adjustment_reason or "")
    assert financials.reconciliation.difference == 0


def test_saved_plan_avoids_catalog_from_a_different_dataset(
    application: FastAPI, client: TestClient, plan: PlanResponse
) -> None:
    cache: PlanCache = application.state.plan_cache
    saved = cache.get_with_provenance(plan.plan_id)
    assert saved is not None
    assert saved[1] is not None
    original = saved[1]
    decision = week_start(original.as_of).date() - WEEK
    horizon = week_start(original.as_of).date() + 10 * WEEK
    old_cache = PlanCache(
        engine=application.state.database,
        status_as_of=decision,
        provenance=original.model_copy(
            update={"dataset_hash": "other-snapshot", "as_of": decision, "horizon_end": horizon}
        ),
    )
    copy = plan.model_copy(update={"plan_id": "other-dataset-plan"})
    old_cache.put(copy)
    response = client.get(f"{API}/calendar", params={"plan_id": copy.plan_id})
    assert response.status_code == 200, response.text
    data = response.json()
    assert (data["as_of"], data["from"], data["to"]) == (
        decision.isoformat(),
        decision.isoformat(),
        horizon.isoformat(),
    )
    assert all(week["demand_index"] is None for week in data["weeks"])
    assert all(
        item["kind"] in {"purchase_window", "quote_expiry", "markdown"} for item in data["items"]
    )
    financials = client.get(f"{API}/plans/{copy.plan_id}/financials").json()
    assert financials["realized"] is None
    assert "original plan dataset" in financials["realized_reason"]
    assert all(row["due_date"] is None and row["terms"] is None for row in financials["payments"])
