"""Small-market weekly operations timing and static-versus-actions KPI report."""

import json
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from time import perf_counter
from typing import Any, TypedDict
from unittest.mock import patch

import pandas as pd
import pytest

from optivoyage.config import load_preset
from optivoyage.data.store import DatasetStore, write_dataset
from optivoyage.domain.time import week_start
from optivoyage.ops import OpsSession, SimActionKind, SimActionRequest, SimAlert, SimSessionRequest
from optivoyage.pipeline.planning import PlanLine, PlanningContext, PlanParameters
from optivoyage.twin.simulator import EVENT_WEEKS, TwinOutput, simulate


class ActionReport(TypedDict):
    count: int
    units: int
    cash: float
    expected: float
    profit: float


class ReplayReport(TypedDict):
    seed: int
    lines: int
    static: float
    active: float
    delta: float
    expected: float
    actions: dict[str, ActionReport]
    spend_change: float
    seconds: float


ACTION_ORDER = (
    SimActionKind.REPRICE,
    SimActionKind.RESELL,
    SimActionKind.RELEASE,
    SimActionKind.TOP_UP,
)


def attributed_profit(
    store: DatasetStore,
    initial: dict[str, Any],
    schedule: list[tuple[SimAlert, SimActionRequest]],
    included: set[SimActionKind],
) -> float:
    """Replay a frozen order schedule, limiting orders to feasible counterfactual stock."""
    session = OpsSession.from_dict(initial, store)
    by_week: dict[object, list[tuple[SimAlert, SimActionRequest]]] = {}
    for alert, request in schedule:
        by_week.setdefault(alert.week, []).append((alert, request))
    with patch.object(session, "_make_alerts", return_value=None):
        while session.summary().status == "running":
            session.advance()
            for alert, request in by_week.get(session.summary().current_week, []):
                if request.action not in included:
                    continue
                state = session._alert_state(alert)
                params = dict(request.parameters or {})
                if request.action in (SimActionKind.RELEASE, SimActionKind.RESELL):
                    cap = (
                        session._resale_available(state)
                        if request.action == SimActionKind.RESELL
                        else sum(
                            lot.unsold
                            for lot in state.lots
                            if session._current < lot.release_deadline
                        )
                    )
                    units = min(int(str(params["units"])), state.unsold, cap)
                    if not units:
                        continue
                    params["units"] = units
                session._alerts += (replace(alert, status="open"),)
                result = session.apply(SimActionRequest(alert.alert_id, request.action, params))
                assert result.applied, result.message
    return session.kpis().realized_profit


def replay(store: DatasetStore, plan: tuple[PlanLine, ...], seed: int) -> ReplayReport:
    """Accept advice and report INR cash, spend and additive frozen-schedule attribution."""
    session = OpsSession(store, plan, SimSessionRequest("profit-replay", seed))
    initial = session.to_dict()
    schedule: list[tuple[SimAlert, SimActionRequest]] = []
    actions: dict[str, ActionReport] = {
        action.value: {"count": 0, "units": 0, "cash": 0.0, "expected": 0.0, "profit": 0.0}
        for action in ACTION_ORDER
    }
    expected = 0.0
    started = perf_counter()
    while session.summary().status == "running":
        session.advance()
        current = [a for a in session.alerts if a.status == "open"]
        assert len({(a.product_id, a.travel_week) for a in current}) == len(current)
        for alert in current:
            request = session.recommendation(alert.alert_id)
            assert alert.expected_impact >= 0
            if request.action != SimActionKind.HOLD:
                assert alert.expected_impact > 0
            exposure = session._alert_state(alert).unsold
            result = session.apply(request)
            assert result.applied, result.message
            assert result.expected_impact == pytest.approx(alert.expected_impact)
            expected += result.expected_impact
            if request.action != SimActionKind.HOLD:
                schedule.append((alert, request))
                entry = actions[request.action.value]
                entry["count"] += 1
                event = session.events[-1]
                entry["units"] += (
                    exposure if request.action == SimActionKind.REPRICE else (event.units or 0)
                )
                entry["cash"] += event.amount or 0.0
                entry["expected"] += result.expected_impact
        for state in session.line_states:
            for lot in state.lots:
                assert lot.bought == lot.sold + lot.unsold + lot.released + lot.resold
                assert min(lot.sold, lot.unsold, lot.released, lot.resold) >= 0
    elapsed = perf_counter() - started
    kpis = session.kpis()
    initial_spend = sum(line.quantity * line.unit_cost for line in plan)
    final_spend = sum(
        lot.bought * lot.unit_cost for state in session.line_states for lot in state.lots
    )
    included: set[SimActionKind] = set()
    previous = kpis.static_plan_profit
    for action in ACTION_ORDER:
        included.add(action)
        profit = (
            kpis.realized_profit
            if action == ACTION_ORDER[-1]
            else attributed_profit(store, initial, schedule, included)
        )
        actions[action.value]["profit"] = profit - previous
        previous = profit
    assert sum(a["profit"] for a in actions.values()) == pytest.approx(
        kpis.realized_profit - kpis.static_plan_profit
    )
    assert final_spend - initial_spend == pytest.approx(-actions["top_up"]["cash"])
    return {
        "seed": seed,
        "lines": len(plan),
        "static": kpis.static_plan_profit,
        "active": kpis.realized_profit,
        "delta": kpis.realized_profit - kpis.static_plan_profit,
        "expected": expected,
        "actions": actions,
        "spend_change": final_spend - initial_spend,
        "seconds": elapsed,
    }


def historical_twin(twin: TwinOutput, weeks_before: int) -> TwinOutput:
    """Repartition observed history at an earlier cutoff, ending before today's as-of."""
    cutoff = week_start(twin.config.as_of) - pd.Timedelta(weeks=weeks_before)
    end = cutoff + pd.Timedelta(weeks=4)
    assert end < week_start(twin.config.as_of)
    config = twin.config.model_copy(update={"as_of": cutoff.date(), "horizon_end": end.date()})
    observed, hidden = {}, dict(twin.hidden)
    for name, event in EVENT_WEEKS.items():
        frame = twin.observed[name]
        observed[name] = frame.loc[frame[event] <= cutoff].copy()
        hidden[f"future_{name}"] = frame.loc[(frame[event] > cutoff) & (frame[event] <= end)].copy()
    return TwinOutput(config, replace(twin.catalog, config=config), observed, hidden)


@pytest.mark.slow
@pytest.mark.parametrize("weeks_before", [16, 8])
def test_policy_on_earlier_history(
    small_twin: TwinOutput,
    tmp_path: Path,
    weeks_before: int,
    capsys: pytest.CaptureFixture[str],
) -> None:
    twin = historical_twin(small_twin, weeks_before)
    path = write_dataset(twin, tmp_path)
    store = DatasetStore.open(tmp_path, path.name)
    context = PlanningContext.build(store, forecaster="baseline")
    reports = []
    for budget in (50_000_000, 500_000_000):
        plan = context.make_plan(PlanParameters(budget, mode="fast")).lines
        report = replay(store, plan, 7)
        reports.append(report)
        with capsys.disabled():
            print(json.dumps({"history_weeks_before": weeks_before, "budget": budget, **report}))
        assert report["delta"] >= 0
    actual = sum(r["delta"] for r in reports)
    expected = sum(r["expected"] for r in reports)
    assert actual > 0
    # Sixteen weeks back only a few orderable lines and actions remain, too few to
    # judge how closely expected uplift tracks realized uplift.
    if weeks_before == 8:
        assert abs(expected - actual) <= 0.5 * actual


@pytest.mark.slow
@pytest.mark.parametrize("seed", [7, 11, 13])
def test_recommendations_add_value(
    seed: int,
    small_twin: TwinOutput,
    tmp_path: Path,
    record_property: Callable[[str, object], None],
    capsys: pytest.CaptureFixture[str],
) -> None:
    twin = (
        small_twin
        if seed == 7
        else simulate(load_preset("small").model_copy(update={"seed": seed}))
    )
    path = write_dataset(twin, tmp_path)
    store = DatasetStore.open(tmp_path, path.name)
    context = PlanningContext.build(store, forecaster="baseline")
    reports = []
    for budget in (50_000_000, 500_000_000):
        plan = context.make_plan(PlanParameters(budget, mode="fast")).lines
        report = {"budget": budget, **replay(store, plan, seed)}
        reports.append(report)
        with capsys.disabled():
            print(json.dumps(report, sort_keys=True))
        assert report["delta"] >= 0, report
    record_property("ops_profit_replays", json.dumps(reports, sort_keys=True))
    actual = sum(r["delta"] for r in reports)
    expected = sum(r["expected"] for r in reports)
    assert actual > 0
    assert abs(expected - actual) <= 0.5 * actual, reports


@pytest.mark.slow
def test_ops_small_plan_timing(
    small_twin: TwinOutput,
    tmp_path: Path,
    record_property: Callable[[str, object], None],
    capsys: pytest.CaptureFixture[str],
) -> None:
    write_dataset(small_twin, tmp_path)
    store = DatasetStore.open(tmp_path, "small")
    context = PlanningContext.build(store, forecaster="baseline")
    # Keep a representative 160-line portfolio from a fast allocation.
    full = context.make_plan(PlanParameters(500_000_000, mode="fast"))
    plan = full.lines[:160]
    assert len(plan) == 160
    static, active = (OpsSession(store, plan, SimSessionRequest("timed-plan", 7)) for _ in range(2))
    started = perf_counter()
    while static.summary().status == "running":
        static.advance()
        for state in static.line_states:
            assert all(
                lot.sold + lot.unsold + lot.released + lot.resold == lot.bought
                for lot in state.lots
            )
    static_seconds = perf_counter() - started
    started = perf_counter()
    accepted = 0
    expected = 0.0
    while active.summary().status == "running":
        active.advance()
        for alert in active.alerts:
            if alert.status == "open":
                result = active.apply(active.recommendation(alert.alert_id))
                assert result.applied, result.message
                accepted += int(result.action != SimActionKind.HOLD)
                expected += result.expected_impact
        for state in active.line_states:
            assert all(
                lot.sold + lot.unsold + lot.released + lot.resold == lot.bought
                for lot in state.lots
            )
    active_seconds = perf_counter() - started
    report = {
        "lines": len(plan),
        "static_seconds": static_seconds,
        "active_seconds": active_seconds,
        "accepted_actions": accepted,
        "expected_impact": expected,
        "static": static.kpis().to_dict(),
        "active": active.kpis().to_dict(),
    }
    # Pytest retains this on failure and also exports it through --junitxml.
    record_property("ops_timing_and_kpis", json.dumps(report, sort_keys=True))
    with capsys.disabled():
        print(json.dumps(report, sort_keys=True))
    assert static.kpis().realized_profit == static.kpis().static_plan_profit
    assert active.kpis().static_plan_profit == static.kpis().realized_profit
    delta = active.kpis().realized_profit - static.kpis().realized_profit
    assert delta > 0, report
    assert abs(expected - delta) <= 0.5 * delta, report
    assert static_seconds < 3.0, report
    assert active_seconds < 3.0, report
