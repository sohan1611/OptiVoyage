"""Constructed alert thresholds and auditable action cash-flow accounting."""

from dataclasses import replace
from datetime import date, timedelta

import pytest

from optivoyage.data.store import DatasetStore
from optivoyage.ops import OpsSession, SimActionKind, SimActionRequest, SimSessionRequest
from optivoyage.ops.ledger import inventory_ledger
from optivoyage.ops.market import RESALE_FILL_PROBABILITY
from optivoyage.ops.models import SimEvent
from optivoyage.pipeline.planning import PlanLine


def make_session(constructed: tuple[DatasetStore, tuple[PlanLine, ...]]) -> OpsSession:
    store, plan = constructed
    session = OpsSession(store, plan, SimSessionRequest("p", 7))
    session.advance()
    return session


def test_alert_thresholds(constructed: tuple[DatasetStore, tuple[PlanLine, ...]]) -> None:
    session = make_session(constructed)
    assert {a.kind for a in session.alerts} == {"pickup_surge", "release_deadline"}
    assert len(session.alerts) == 2
    lag = next(a for a in session.alerts if a.kind == "release_deadline")
    surge = next(a for a in session.alerts if a.kind == "pickup_surge")
    assert lag.expected_impact > 0
    assert lag.recommended_action == SimActionKind.RELEASE
    assert surge.recommended_action == SimActionKind.TOP_UP
    point = session.line_states[0].points[-1]
    assert (point.expected_p25, point.expected_p50, point.expected_p75) == pytest.approx(
        (40, 40, 40)
    )
    assert point.bookings_on_hand == 0
    assert point.reforecast_demand < 100
    session.advance()
    assert not any(
        a.week == date(2026, 11, 30) and a.kind == "release_deadline" for a in session.alerts
    )
    session.advance()
    assert any(a.week == date(2026, 12, 7) and a.kind == "unsold_stock" for a in session.alerts)
    assert not any(a.week == date(2026, 12, 7) and a.kind == "pickup_lag" for a in session.alerts)


def test_alert_exposure_priority_and_repeat_merge(
    constructed: tuple[DatasetStore, tuple[PlanLine, ...]],
) -> None:
    session = make_session(constructed)
    deadline, surge = session.prioritized_alerts()
    assert (deadline.kind, surge.kind) == ("release_deadline", "pickup_surge")
    assert deadline.exposure == 5_000
    assert deadline.weeks_to_travel == 3
    assert deadline.priority == 1_250
    session.advance()
    assert surge.alert_id not in {alert.alert_id for alert in session.alerts}
    newest = next(alert for alert in session.alerts if alert.kind == "pickup_surge")
    assert newest.week > surge.week
    assert newest.repeats == 1
    assert newest.status == "open"
    assert newest.weeks_to_travel == 2
    state = next(
        state for state in session.line_states if state.plan.product_id == newest.product_id
    )
    assert newest.exposure == sum(lot.unsold * lot.unit_cost for lot in state.lots)
    assert newest.priority == newest.exposure / 3
    assert session.prioritized_alerts()[-1].status == "dismissed"
    assert session.recommendation(newest.alert_id).alert_id == newest.alert_id
    restored = OpsSession.from_dict(session.to_dict(), constructed[0])
    assert restored.prioritized_alerts() == session.prioritized_alerts()


@pytest.mark.parametrize(
    ("action", "parameters", "receipt", "field"),
    [
        (SimActionKind.RELEASE, {"units": 10}, 25.0, "released"),
        (SimActionKind.RESELL, {"units": 2, "discount": 0.2}, 80.0, "resold"),
    ],
)
def test_release_resell_accounting(
    constructed: tuple[DatasetStore, tuple[PlanLine, ...]],
    action: SimActionKind,
    parameters: dict[str, object],
    receipt: float,
    field: str,
) -> None:
    session = make_session(constructed)
    if action == SimActionKind.RESELL:
        session.advance()
    alert = next(
        a
        for a in session.alerts
        if a.status == "open" and a.product_id == session.line_states[0].plan.product_id
    )
    before = session.kpis()
    before_unsold = session.line_states[0].unsold
    result = session.apply(SimActionRequest(alert.alert_id, action, parameters))
    assert result.applied
    filled = session.events[-1].units
    assert filled is not None
    assert 0 <= filled <= int(str(parameters["units"]))
    cash = filled * receipt
    assert result.kpis.realized_revenue == before.realized_revenue + cash
    assert result.kpis.realized_profit == before.realized_profit + cash
    assert result.kpis.static_plan_profit == before.static_plan_profit
    lot = session.line_states[0].lots[0]
    assert lot.unsold == before_unsold - filled
    assert getattr(lot, field) == filled
    assert lot.unsold + lot.sold + lot.released + lot.resold == lot.bought
    assert session.events[-1].amount == cash
    expected_units = int(str(parameters["units"])) * (
        RESALE_FILL_PROBABILITY if action == SimActionKind.RESELL else 1
    )
    assert result.expected_impact == pytest.approx(expected_units * (receipt - 10))
    assert not session.apply(SimActionRequest(alert.alert_id, action, parameters)).applied


def test_topup_and_cancellation_costs(
    constructed: tuple[DatasetStore, tuple[PlanLine, ...]],
) -> None:
    session = make_session(constructed)
    alert = next(a for a in session.alerts if a.kind == "pickup_surge")
    before = session.kpis()
    result = session.apply(SimActionRequest(alert.alert_id, SimActionKind.TOP_UP, {"units": 10}))
    assert result.applied
    assert result.kpis.realized_profit == before.realized_profit - 600
    assert result.kpis.realized_revenue == before.realized_revenue
    lot = session.line_states[1].lots[-1]
    assert (lot.unit_cost, lot.refund_share, lot.release_deadline) == (
        60.0,
        0.75,
        date(2026, 12, 7),
    )
    session.advance()
    state = session.line_states[1]
    assert state.sold == 27
    assert state.unsold == 3
    assert state.receipts == 2700
    cancellation = next(
        e
        for e in session.events
        if e.kind == "cancellation" and e.product_id == state.plan.product_id
    )
    assert (cancellation.units, cancellation.amount) == (3, -300)
    assert state.profit == 1100
    assert sum(lot.bought for lot in state.lots) == state.sold + state.unsold


def test_inventory_ledger_replays_actions_trade_and_settlement(
    constructed: tuple[DatasetStore, tuple[PlanLine, ...]],
) -> None:
    store, plan = constructed
    plan = (replace(plan[0], salvage_value=0.0), plan[1])
    session = OpsSession(store, plan, SimSessionRequest("ledger", 7))

    def assert_reconciled() -> dict:
        ledger = session.ledger()
        totals = ledger["totals"]
        kpis = session.kpis()
        assert totals["revenue_inr"] == kpis.realized_revenue
        assert totals["profit_inr"] == kpis.realized_profit
        assert totals["static_plan_profit"] == kpis.static_plan_profit
        assert totals["sold_units"] == kpis.units_sold
        assert totals["projected_unsold_units"] == kpis.units_unsold_projected
        assert totals["sell_through_to_date"] == kpis.sell_through_to_date
        for row, state in zip(ledger["rows"], session.line_states, strict=True):
            assert row["cost_inr"] == sum(lot.bought * lot.unit_cost for lot in state.lots)
            assert row["revenue_inr"] == state.receipts
            assert row["remaining_unsold_units"] >= 0
            assert row["purchased_units"] + row["topped_up_units"] == sum(
                row[field]
                for field in (
                    "sold_units",
                    "released_units",
                    "resold_units",
                    "remaining_unsold_units",
                    "expired_units",
                    "salvaged_units",
                )
            )
        return totals

    initial = assert_reconciled()
    assert initial["purchased_units"] == 120
    assert initial["sold_units"] == 0
    assert session.ledger()["revealed_week"] < session.ledger()["current_week"]
    session.advance()
    for kind, action in (
        ("release_deadline", SimActionKind.RELEASE),
        ("pickup_surge", SimActionKind.TOP_UP),
    ):
        alert = next(value for value in session.alerts if value.kind == kind)
        assert session.apply(SimActionRequest(alert.alert_id, action, {"units": 10})).applied
        assert_reconciled()
    session.advance()
    alert = next(
        value
        for value in session.alerts
        if value.status == "open" and value.product_id == plan[0].product_id
    )
    assert session.apply(
        SimActionRequest(alert.alert_id, SimActionKind.RESELL, {"units": 2})
    ).applied
    running = assert_reconciled()
    assert running["cancelled_units"] == 6
    assert running["resold_units"] == session.events[-1].units
    assert running["topped_up_units"] == running["released_units"] == 10
    assert running["expired_units"] == running["salvaged_units"] == 0
    while session.summary().status != "finished":
        session.advance()
        final = assert_reconciled()
    assert final["remaining_unsold_units"] == 0
    assert final["expired_units"] > 0
    assert final["salvaged_units"] > 0
    assert OpsSession.from_dict(session.to_dict(), store).ledger() == session.ledger()


def test_legacy_inventory_cancellations_keep_total_when_stay_is_ambiguous(
    constructed: tuple[DatasetStore, tuple[PlanLine, ...]],
) -> None:
    session = make_session(constructed)
    initial = session.line_states[0]
    session.advance()
    first = session.line_states[0]
    later = replace(
        initial,
        plan=replace(initial.plan, travel_week=initial.plan.travel_week + timedelta(weeks=1)),
    )
    legacy_events = [
        SimEvent.from_dict(event.to_dict())
        for event in session.events
        if event.product_id == first.plan.product_id
    ]
    ledger = inventory_ledger(
        (first, later),
        legacy_events,
        (0.0, 0.0),
        revealed_week=session.summary().current_week,
        static_plan_profit=0.0,
    )
    first_row, later_row = ledger["rows"]
    assert ledger["totals"]["cancelled_units"] == 3
    assert first_row["cancelled_units"] is None
    assert later_row["cancelled_units"] is None
    assert first_row["cancellation_reason"] == later_row["cancellation_reason"]
    assert ledger["totals"]["profit_inr"] == first.profit + later.profit


@pytest.mark.parametrize(
    ("action", "parameters"),
    [
        (SimActionKind.REPRICE, {"price_multiplier": 0.49}),
        (SimActionKind.REPRICE, {"price_multiplier": float("nan")}),
        (SimActionKind.REPRICE, {"price_multiplier": True}),
        (SimActionKind.RELEASE, {"units": 101}),
        (SimActionKind.RELEASE, {"units": 1.5}),
        (SimActionKind.RESELL, {"units": 1, "discount": -0.1}),
        (SimActionKind.RESELL, {"units": 1, "discount": 1.1}),
        (SimActionKind.TOP_UP, {"units": 31}),
        (SimActionKind.TOP_UP, {"units": 11}),
        (SimActionKind.HOLD, {"extra": 1}),
    ],
)
def test_invalid_actions_are_atomic(
    constructed: tuple[DatasetStore, tuple[PlanLine, ...]],
    action: SimActionKind,
    parameters: dict[str, object],
) -> None:
    session = make_session(constructed)
    alert = next(a for a in session.alerts if a.kind == "release_deadline")
    before = session.to_dict()
    assert not session.apply(SimActionRequest(alert.alert_id, action, parameters)).applied
    assert session.to_dict() == before


def test_deadline_hold_and_stale_alert(
    constructed: tuple[DatasetStore, tuple[PlanLine, ...]],
) -> None:
    session = make_session(constructed)
    lag = next(a for a in session.alerts if a.kind == "release_deadline")
    held = session.apply(SimActionRequest(lag.alert_id, SimActionKind.HOLD))
    assert held.applied
    assert next(a for a in session.alerts if a.alert_id == lag.alert_id).status == "dismissed"
    release = lag
    session.advance()
    assert not session.apply(
        SimActionRequest(release.alert_id, SimActionKind.RELEASE, {"units": 1})
    ).applied
    current = next(
        a for a in session.alerts if a.status == "open" and a.product_id == lag.product_id
    )
    assert not session.apply(
        SimActionRequest(current.alert_id, SimActionKind.RELEASE, {"units": 1})
    ).applied
    assert not session.apply(SimActionRequest("missing", SimActionKind.HOLD)).applied


def test_end_salvage_and_resale_once(
    constructed: tuple[DatasetStore, tuple[PlanLine, ...]],
) -> None:
    session = make_session(constructed)
    for _ in range(3):
        session.advance()
    # 100 original units, 15 bookings, three cancellations: 12 sold, 88 salvaged.
    state = session.line_states[0]
    assert state.receipts == 1200 + 880
    assert session.kpis().realized_profit == session.kpis().static_plan_profit
    alert = next(a for a in session.alerts if a.status == "open" and a.kind == "unsold_stock")
    before = session.kpis().realized_profit
    result = session.apply(
        SimActionRequest(alert.alert_id, SimActionKind.RESELL, {"units": 10, "discount": 0.2})
    )
    assert not result.applied
    assert "before travel" in result.message
    assert result.kpis.realized_profit == before
    assert result.expected_impact == 0
    after = session.to_dict()
    session.advance()
    assert session.to_dict() == after


def test_purchase_specific_refunds(constructed: tuple[DatasetStore, tuple[PlanLine, ...]]) -> None:
    session = make_session(constructed)
    lag = next(a for a in session.alerts if a.kind == "release_deadline")
    assert session.apply(
        SimActionRequest(lag.alert_id, SimActionKind.TOP_UP, {"units": 10})
    ).applied
    state, _, units, cash = session._perform(
        session.line_states[0], SimActionKind.RELEASE, {"units": 101}
    )
    assert units == 101
    assert cash == 100 * 50 * 0.5 + 1 * 60 * 0.75
    assert state.receipts == 100 * 50 * 0.5 + 1 * 60 * 0.75
    assert state.lots[0].released == 100
    assert state.lots[1].released == 1
    assert state.unsold == 9


def test_cancellation_refunds_original_booking_price(
    constructed: tuple[DatasetStore, tuple[PlanLine, ...]],
) -> None:
    session = make_session(constructed)
    alert = next(a for a in session.alerts if a.kind == "pickup_surge")
    assert session.apply(
        SimActionRequest(alert.alert_id, SimActionKind.REPRICE, {"price_multiplier": 0.8})
    ).applied
    session.advance()
    state = session.line_states[1]
    assert state.price == 80
    assert (state.sold, state.receipts) == (17, 1700)


def test_cumulative_price_bound(constructed: tuple[DatasetStore, tuple[PlanLine, ...]]) -> None:
    session = make_session(constructed)
    alerts = [a for a in session.alerts if a.product_id == session.line_states[0].plan.product_id]
    assert session.apply(
        SimActionRequest(alerts[0].alert_id, SimActionKind.REPRICE, {"price_multiplier": 0.5})
    ).applied
    session.advance()
    current = next(
        a
        for a in session.alerts
        if a.status == "open" and a.product_id == session.line_states[0].plan.product_id
    )
    before = session.to_dict()
    result = session.apply(
        SimActionRequest(current.alert_id, SimActionKind.REPRICE, {"price_multiplier": 0.5})
    )
    assert not result.applied
    assert "cumulative" in result.message
    assert session.to_dict() == before


def test_topups_enforce_cumulative_gross_budget_and_preview(
    constructed: tuple[DatasetStore, tuple[PlanLine, ...]],
) -> None:
    store, plan = constructed
    spend = sum(line.spend for line in plan)
    session = OpsSession(store, plan, SimSessionRequest("p", 7), plan_budget=spend)
    session.advance()
    alert = next(a for a in session.alerts if a.kind == "pickup_surge")
    request = SimActionRequest(alert.alert_id, SimActionKind.TOP_UP, {"units": 10})
    before = session.to_dict()
    ledger = session.ledger()
    over_cap = session.apply(SimActionRequest(alert.alert_id, SimActionKind.TOP_UP, {"units": 40}))
    assert not over_cap.applied
    assert "remaining offer availability" in over_cap.message
    assert session.to_dict() == before
    assert session.ledger() == ledger
    rejected = session.apply(request)
    assert not rejected.applied
    assert "allow_budget_overrun" in rejected.message
    assert session.to_dict() == before
    assert session.ledger() == ledger
    override = SimActionRequest(alert.alert_id, SimActionKind.TOP_UP, {"units": 10}, True)
    projected = session.apply(replace(override, dry_run=True))
    assert projected.dry_run
    assert not projected.applied
    assert projected.deltas.cash == -600
    assert projected.deltas.spend == 600
    assert projected.deltas.exposure == 600
    assert projected.deltas.inventory == 10
    assert projected.deltas.projected_profit == projected.expected_impact
    assert session.to_dict() == before
    applied = session.apply(override)
    assert applied.applied
    assert not applied.dry_run
    assert applied.deltas == projected.deltas
