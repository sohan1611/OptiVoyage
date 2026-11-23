"""Weekly clock, serialization, common-market accounting and deterministic operations."""

import json
from dataclasses import replace
from datetime import date, timedelta

import pandas as pd
import pytest

from optivoyage.data.store import DatasetStore
from optivoyage.demand.remaining import net_on_books
from optivoyage.ops import (
    AdvanceRequest,
    OpsSession,
    SimActionKind,
    SimActionRequest,
    SimSessionRequest,
)
from optivoyage.ops.forecast import pickup_point
from optivoyage.pipeline.planning import PlanLine


def assert_conserved(session: OpsSession) -> None:
    for state in session.line_states:
        for lot in state.lots:
            assert lot.sold + lot.unsold + lot.released + lot.resold == lot.bought
            assert min(lot.sold, lot.unsold, lot.released, lot.resold) >= 0


def test_clock_determinism_and_static(
    ops_store: DatasetStore, ops_plan: tuple[PlanLine, ...]
) -> None:
    request = SimSessionRequest("saved-plan", 7)
    left, right = (OpsSession(ops_store, ops_plan, request) for _ in range(2))
    assert left.summary().start_week == date(2026, 11, 23)
    assert all(not left.pickup(line.line_id).weeks for line in ops_plan)
    week = left.summary().start_week
    while left.summary().status == "running":
        left.advance()
        right.advance()
        assert left.summary().current_week == week
        assert left.to_dict() == right.to_dict()
        assert_conserved(left)
        assert left.kpis().realized_profit == left.kpis().static_plan_profit
        week += timedelta(weeks=1)
    finished = left.to_dict()
    assert left.summary().current_week == max(line.travel_week for line in ops_plan)
    left.advance(AdvanceRequest(8))
    assert left.to_dict() == finished


def test_initial_on_books_informs_pickup_but_never_credits_own_sales(
    ops_store: DatasetStore, ops_plan: tuple[PlanLine, ...]
) -> None:
    session = OpsSession(ops_store, ops_plan, SimSessionRequest("remaining", 7))
    frame = pd.DataFrame(
        [
            {"product_id": line.product_id, "travel_week": pd.Timestamp(line.travel_week)}
            for line in ops_plan
        ]
    )
    booked = net_on_books(
        frame,
        ops_store.table("bookings"),
        ops_store.table("cancellations"),
        as_of=pd.Timestamp(ops_store.config.as_of),
    )
    expected = {line.line_id: units for line, units in zip(ops_plan, booked, strict=True)}
    assert any(units > 0 for units in booked)
    assert session.kpis().units_sold == 0
    for state in session.line_states:
        assert state.initial_on_books == expected[state.plan.line_id]
        assert state.sold == 0
    session.advance()
    for state in session.line_states:
        point = state.points[0]
        total_p50 = state.forecast_total
        assert point == pickup_point(
            session._profile(state), point.lead, total_p50, point.bookings_on_hand
        )
    saved = session.to_dict()
    assert OpsSession.from_dict(saved, ops_store).to_dict() == saved


def test_serialized_resume_with_actions(
    constructed: tuple[DatasetStore, tuple[PlanLine, ...]],
) -> None:
    store, plan = constructed
    session = OpsSession(store, plan, SimSessionRequest("plan", 42))
    session.advance()
    alert = next(a for a in session.alerts if a.product_id == plan[0].product_id)
    result = session.apply(
        SimActionRequest(alert.alert_id, SimActionKind.REPRICE, {"price_multiplier": 0.9})
    )
    assert result.applied
    saved = json.loads(json.dumps(session.to_dict(), allow_nan=False))
    restored = OpsSession.from_dict(saved, store)
    assert restored.to_dict() == saved
    while session.summary().status == "running":
        assert session.advance() == restored.advance()
        assert session.to_dict() == restored.to_dict()
        assert_conserved(restored)
    assert session.kpis().static_plan_profit != session.kpis().realized_profit


def test_later_start_and_batched_advance(
    constructed: tuple[DatasetStore, tuple[PlanLine, ...]],
) -> None:
    store, plan = constructed
    request = SimSessionRequest("plan", 7, date(2026, 11, 30))
    a, b = (OpsSession(store, plan, request) for _ in range(2))
    a.advance(AdvanceRequest(8))
    for _ in range(3):
        b.advance()
    assert a.to_dict() == b.to_dict()
    assert a.line_states[1].points[0].bookings_on_hand == 102
    assert a.line_states[1].points[0].lead == 2
    assert a.line_states[1].sold == 8
    assert a.kpis().realized_profit == a.kpis().static_plan_profit


def test_empty_and_invalid_plan(ops_store: DatasetStore, ops_plan: tuple[PlanLine, ...]) -> None:
    session = OpsSession(ops_store, (), SimSessionRequest("empty", 0))
    assert session.advance().status == "finished"
    assert session.kpis().realized_profit == 0
    line = ops_plan[0]
    with pytest.raises(ValueError, match="unique"):
        OpsSession(ops_store, (line, line), SimSessionRequest("p", 0))
    with pytest.raises(ValueError, match="as_of"):
        OpsSession(ops_store, (), SimSessionRequest("p", 0, date(2026, 11, 16)))
    with pytest.raises(ValueError, match="missing"):
        OpsSession(ops_store, (replace(line, offer_id="missing"),), SimSessionRequest("p", 0))
    with pytest.raises(ValueError, match="whole number"):
        OpsSession(ops_store, (replace(line, quantity=1, lot_size=5),), SimSessionRequest("p", 0))


@pytest.mark.parametrize("weeks", [0, 9, True, 1.5])
def test_invalid_advance(weeks: int) -> None:
    with pytest.raises(ValueError, match="weeks"):
        AdvanceRequest(weeks)


def test_repricing_changes_future_conversion(
    constructed: tuple[DatasetStore, tuple[PlanLine, ...]],
) -> None:
    store, plan = constructed
    base = OpsSession(store, plan[:1], SimSessionRequest("p", 7))
    changed = OpsSession(store, plan[:1], SimSessionRequest("p", 7))
    base.advance()
    changed.advance()
    alert = next(a for a in changed.alerts if a.product_id == plan[0].product_id)
    assert changed.apply(
        SimActionRequest(alert.alert_id, SimActionKind.REPRICE, {"price_multiplier": 0.5})
    ).applied
    base.advance()
    changed.advance()
    assert changed.kpis().units_sold > base.kpis().units_sold
    assert changed.kpis().static_plan_profit == base.kpis().realized_profit


def test_actions_preserve_units_each_week(
    constructed: tuple[DatasetStore, tuple[PlanLine, ...]],
) -> None:
    store, plan = constructed
    session = OpsSession(store, plan, SimSessionRequest("actions", 7))
    while session.summary().status == "running":
        session.advance()
        for alert in session.alerts:
            if alert.status == "open":
                session.apply(session.recommendation(alert.alert_id))
                assert_conserved(session)
        assert_conserved(session)
