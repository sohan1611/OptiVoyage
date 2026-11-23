"""Small-market weekly operations timing and static-versus-actions KPI report."""

import json
from collections.abc import Callable
from pathlib import Path
from time import perf_counter

import pytest

from optivoyage.data.store import DatasetStore, write_dataset
from optivoyage.ops import OpsSession, SimSessionRequest
from optivoyage.pipeline.planning import PlanningContext, PlanParameters
from optivoyage.twin.simulator import TwinOutput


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
    while active.summary().status == "running":
        active.advance()
        for alert in active.alerts:
            if alert.status == "open":
                result = active.apply(active.recommendation(alert.alert_id))
                accepted += int(result.applied)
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
        "static": static.kpis().to_dict(),
        "active": active.kpis().to_dict(),
    }
    # Pytest retains this on failure and also exports it through --junitxml.
    record_property("ops_timing_and_kpis", json.dumps(report, sort_keys=True))
    with capsys.disabled():
        print(json.dumps(report, sort_keys=True))
    assert static.kpis().realized_profit == static.kpis().static_plan_profit
    assert active.kpis().static_plan_profit == static.kpis().realized_profit
    assert static_seconds < 3.0, report
    assert active_seconds < 3.0, report
