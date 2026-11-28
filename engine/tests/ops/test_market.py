"""Execution uses private market truth while recommendations use observed fits."""

from dataclasses import replace
from datetime import date
from math import floor

import pytest
from scipy.special import expit

from optivoyage.data.store import DatasetStore
from optivoyage.ops import OpsSession, SimActionKind, SimActionRequest, SimSessionRequest
from optivoyage.ops.market import MarketReveal
from optivoyage.pipeline.planning import PlanLine
from optivoyage.pricing.response import PriceResponse


def test_true_conversion_formula_and_reveal_boundary(
    constructed: tuple[DatasetStore, tuple[PlanLine, ...]],
) -> None:
    store, plan = constructed
    market = MarketReveal(store)
    week = date(2026, 11, 30)
    with pytest.raises(ValueError, match="revealed"):
        market.booking_units(week, plan[0].product_id, plan[0].travel_week, 80, 0.25)
    market.reveal(week)
    expected = floor(10 * expit(-4 * (0.8 / 1.1 - 1)) / expit(-4 * (1 / 1.1 - 1)) + 0.25)
    assert market.booking_units(week, plan[0].product_id, plan[0].travel_week, 80, 0.25) == expected
    assert market.booking_units(week, plan[0].product_id, plan[0].travel_week, 100, 0.25) == 10


def test_fitted_response_changes_advice_but_not_executed_price_effect(
    constructed: tuple[DatasetStore, tuple[PlanLine, ...]],
) -> None:
    store, plan = constructed
    left, right = (
        OpsSession(store, plan[:1], SimSessionRequest("separation", 7)) for _ in range(2)
    )
    for session in (left, right):
        session.advance()
    key = (plan[0].destination_id, plan[0].kind)
    left._responses[key] = PriceResponse(a=-3, b=-0.1, market_rate=100, sample_size=10000)
    right._responses[key] = replace(left._responses[key], b=-20)
    left._price_support[key] = (0.5, 1.5)
    right._price_support[key] = (0.5, 1.5)
    before_left = left._choose_action(left.line_states[0])
    before_right = right._choose_action(right.line_states[0])
    assert before_left[:2] != before_right[:2]
    for session in (left, right):
        alert = session.alerts[0]
        assert session.apply(
            SimActionRequest(alert.alert_id, SimActionKind.REPRICE, {"price_multiplier": 0.8})
        ).applied
        session.advance()
    assert left.line_states == right.line_states
    assert left.kpis().realized_profit == right.kpis().realized_profit
    assert left.kpis().static_plan_profit == right.kpis().static_plan_profit


def test_price_policy_distinguishes_sessions_and_survives_resume(
    ops_store: DatasetStore, ops_plan: tuple[PlanLine, ...]
) -> None:
    request = SimSessionRequest("price-policy", 7)
    legacy = OpsSession(ops_store, ops_plan, request, price_extrapolation="baseline")
    current = OpsSession(ops_store, ops_plan, request)
    assert current.summary().session_id != legacy.summary().session_id
    state = current.line_states[0]
    response = current._response(state)
    assert response.tail_slope is not None
    restored = OpsSession.from_dict(current.to_dict(), ops_store)
    assert restored.summary() == current.summary()
    assert restored._response(state) == response


def test_resale_depth_partial_fills_price_cap_and_resume(
    constructed: tuple[DatasetStore, tuple[PlanLine, ...]],
) -> None:
    store, plan = constructed
    session = OpsSession(store, plan[:1], SimSessionRequest("resale", 7))
    session.advance()
    first = session.alerts[0]
    assert not session.apply(
        SimActionRequest(first.alert_id, SimActionKind.RESELL, {"units": 1})
    ).applied
    session.advance()
    state = session.line_states[0]
    assert session._resale_available(state) == 2
    alert = next(a for a in session.alerts if a.status == "open")
    invalid = session.to_dict()
    assert not session.apply(
        SimActionRequest(alert.alert_id, SimActionKind.RESELL, {"units": 3})
    ).applied
    assert session.to_dict() == invalid
    session._lines = (replace(state, price=150),)
    restored = OpsSession.from_dict(session.to_dict(), store)
    request = SimActionRequest(alert.alert_id, SimActionKind.RESELL, {"units": 2, "discount": 0.2})
    assert session.apply(request) == restored.apply(request)
    assert session.to_dict() == restored.to_dict()
    event = session.events[-1]
    assert event.units is not None
    assert event.amount is not None
    assert 0 <= event.units <= 2
    assert event.amount == event.units * 80
    assert session._resale_available(session.line_states[0]) == 0
    # The stochastic venue can leave orders partly or entirely unfilled.
    market = MarketReveal(store)
    market.reveal(date(2026, 11, 30))
    fills = {
        market.resale_fill(date(2026, 11, 30), plan[0].product_id, plan[0].travel_week, 2, seed, 0)
        for seed in range(256)
    }
    assert fills == {0, 1, 2}
    total = market.resale_fill(date(2026, 11, 30), plan[0].product_id, plan[0].travel_week, 2, 7, 0)
    split = sum(
        market.resale_fill(
            date(2026, 11, 30), plan[0].product_id, plan[0].travel_week, 1, 7, offset
        )
        for offset in (0, 1)
    )
    assert split == total
