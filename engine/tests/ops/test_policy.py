"""Profit-based sizing, uncertainty reserves and persistent action horizons."""

import json
from dataclasses import replace
from datetime import timedelta

import numpy as np
import pytest

from optivoyage.data.store import DatasetStore
from optivoyage.ops import OpsSession, SimActionKind, SimActionRequest, SimSessionRequest
from optivoyage.ops.forecast import PickupProfile
from optivoyage.optimize.distributions import WEIGHTS
from optivoyage.pipeline.planning import PlanLine


@pytest.fixture(scope="module")
def policy_snapshot(
    constructed: tuple[DatasetStore, tuple[PlanLine, ...]],
) -> dict[str, object]:
    store, plan = constructed
    session = OpsSession(store, plan, SimSessionRequest("policy", 7))
    session.advance()
    return session.to_dict()


@pytest.fixture
def policy_session(
    constructed: tuple[DatasetStore, tuple[PlanLine, ...]],
    policy_snapshot: dict[str, object],
) -> OpsSession:
    return OpsSession.from_dict(policy_snapshot, constructed[0])


def set_demand(session: OpsSession, quantiles: tuple[float, ...]) -> None:
    state = session.line_states[0]
    session._profiles[state.plan.product_id] = PickupProfile(
        ((0.0, 0.0, 0.0),) * 32, (quantiles,) * 32, (100,) * 32
    )
    session._lines = (replace(state, forecast_total=1.0, sales_retention=1.0),)
    session._demand_cache.clear()
    session._forecast_cache.clear()


def test_impact_integrates_uncertainty_and_surplus_reserves(policy_session: OpsSession) -> None:
    session = policy_session
    set_demand(session, (0, 0, 5, 10, 25, 60, 120))
    state = session.line_states[0]
    assert session._safe_surplus(state) == 40
    # Dispersion matters: an 80-unit disposal can remove profitable tail sales.
    reduced, _, _, _ = session._perform(state, SimActionKind.RELEASE, {"units": 80})
    impact = session._expected(reduced) - session._expected(state)
    median_impact = 80 * (25 - 10)
    assert impact < median_impact
    assert impact == pytest.approx(
        float((session._profit_grid(reduced) - session._profit_grid(state)) @ WEIGHTS)
    )
    # Different lots retain their own salvage and supplier refund economics.
    other = replace(
        state.lots[0], bought=10, unsold=10, unit_cost=60, salvage_value=20, refund_share=0.75
    )
    mixed = replace(state, lots=(*state.lots, other))
    sold, _, _, cash = session._perform(mixed, SimActionKind.RELEASE, {"units": 105})
    assert cash == 100 * 25 + 5 * 45
    assert session._expected(sold) - session._expected(mixed) < cash


def test_reprice_maximizes_profit_with_fitted_response(policy_session: OpsSession) -> None:
    session = policy_session
    set_demand(session, (30,) * 7)
    state = session.line_states[0]
    # Remove competing actions; the only available choice is price or hold.
    session._price_support[(state.plan.destination_id, state.plan.kind)] = (0.5, 1.5)
    session._offers.clear()
    session._index_offers()
    state = replace(
        state, lots=tuple(replace(lot, release_deadline=session._current) for lot in state.lots)
    )
    session._lines = (state,)
    action, params, impact = session._choose_action(state)
    assert action == SimActionKind.REPRICE
    updated, _, _, _ = session._perform(state, action, params)
    prices = np.linspace(50, 150, 1001)
    oracle = max(session._price_values(state, prices))
    assert session._expected(updated) >= oracle - 0.01
    assert impact == pytest.approx(session._expected(updated) - session._expected(state))


def test_topup_selects_last_profitable_lot_and_holds_at_high_cost(
    policy_session: OpsSession,
) -> None:
    session = policy_session
    set_demand(session, (30,) * 7)
    state = session.line_states[0]
    state = replace(state, lots=(replace(state.lots[0], bought=0, unsold=0),))
    session._lines = (state,)
    action, params, impact = session._choose_action(state)
    assert action == SimActionKind.TOP_UP
    offer = session._current_offer(state)
    assert offer is not None
    chosen = int(str(params["units"]))
    assert chosen % offer.lot_size == 0
    values = []
    for units in range(offer.lot_size, offer.remaining + 1, offer.lot_size):
        updated, _, _, _ = session._perform(state, SimActionKind.TOP_UP, {"units": units})
        values.append((session._expected(updated), units))
    assert chosen == max(values)[1]
    assert impact > 0
    session._offers = {key: replace(value, unit_cost=200) for key, value in session._offers.items()}
    assert session._choose_action(state) == (SimActionKind.HOLD, {}, 0.0)


def test_risk_margin_holds_despite_positive_mean(policy_session: OpsSession) -> None:
    session = policy_session
    set_demand(session, (0, 0, 0, 30, 30, 30, 30))
    state = session.line_states[0]
    state = replace(state, lots=(replace(state.lots[0], bought=0, unsold=0),))
    session._lines = (state,)
    offer = session._current_offer(state)
    assert offer is not None
    updated, _, _, _ = session._perform(state, SimActionKind.TOP_UP, {"units": 30})
    assert session._expected(updated) > session._expected(state)
    assert session._choose_action(state) == (SimActionKind.HOLD, {}, 0.0)


@pytest.mark.parametrize("action", [SimActionKind.RELEASE, SimActionKind.RESELL])
def test_disposal_sizes_optimize_mixed_lot_economics(
    policy_session: OpsSession,
    action: SimActionKind,
) -> None:
    session = policy_session
    set_demand(session, (0,) * 7)
    state = session.line_states[0]
    first = replace(state.lots[0], bought=10, unsold=10)
    second = replace(first, bought=50, unsold=50, unit_cost=100, salvage_value=90, refund_share=0.1)
    state = replace(state, lots=(first, second))
    limit = session._safe_surplus(state)
    assert limit == 60
    session._resale_depth[state.plan.line_id] = limit
    chosen = session._disposal_size(state, action, limit)
    if action == SimActionKind.RELEASE:
        assert chosen == 10
    chosen_value = float(session._action_grid(state, action, {"units": chosen}) @ WEIGHTS)
    oracle = []
    for units in range(1, limit + 1):
        oracle.append(float(session._action_grid(state, action, {"units": units}) @ WEIGHTS))
    assert chosen_value == pytest.approx(max(oracle))
    assert session._safe_surplus(replace(state, sales_retention=0)) == 0


def test_one_alert_cooldown_resume_and_no_reversal(
    policy_session: OpsSession,
    constructed: tuple[DatasetStore, tuple[PlanLine, ...]],
) -> None:
    session = policy_session
    first = session.alerts[0]
    expected = session.recommendation(first.alert_id)
    session._make_alerts()
    assert session.recommendation(first.alert_id) == expected
    assert len(session.alerts) == 2
    assert session.apply(
        SimActionRequest(first.alert_id, SimActionKind.REPRICE, {"price_multiplier": 0.8})
    ).applied
    state = session.line_states[0]
    assert session._choose_action(state) == (SimActionKind.HOLD, {}, 0.0)
    saved = json.loads(json.dumps(session.to_dict()))
    restored = OpsSession.from_dict(saved, constructed[0])
    assert restored.to_dict() == saved
    session.advance()
    restored.advance()
    assert session.to_dict() == restored.to_dict()
    assert all(
        a.recommended_action == SimActionKind.HOLD
        for a in session.alerts
        if a.status == "open" and a.product_id == first.product_id
    )
    session._current += timedelta(weeks=1)
    state = session.line_states[0]
    action, params, _ = session._choose_action(state)
    if action == SimActionKind.REPRICE:
        assert float(str(params["price_multiplier"])) <= 1.0
    session._action_history[state.plan.line_id] = [(session._start, SimActionKind.RELEASE, 0.0)]
    action, _, _ = session._choose_action(state)
    assert action != SimActionKind.TOP_UP
    session._action_history[state.plan.line_id] = [(session._start, SimActionKind.TOP_UP, 0.0)]
    action, _, _ = session._choose_action(state)
    assert action not in (SimActionKind.RELEASE, SimActionKind.RESELL)


def test_first_reveal_refreshes_demand_even_without_new_bookings(
    constructed: tuple[DatasetStore, tuple[PlanLine, ...]],
) -> None:
    store, plan = constructed
    session = OpsSession(store, plan, SimSessionRequest("first-reveal", 7))
    session.summary()
    before = session.line_states[0]
    initial = session._distribution(before).quantiles.copy()
    session.advance()
    state = session.line_states[0]
    assert before.market_on_books == state.market_on_books == 0
    lead = (state.plan.travel_week - session.summary().current_week).days // 7
    expected = session._profile(state).quantiles(lead, state.forecast_total, state.market_on_books)
    assert not np.array_equal(initial, expected)
    np.testing.assert_array_equal(session._distribution(state).quantiles, expected)


def test_cached_kpis_follow_holds_purchases_and_reveals(policy_session: OpsSession) -> None:
    session = policy_session
    before = session.kpis()
    first, second = session.alerts
    held = session.apply(SimActionRequest(first.alert_id, SimActionKind.HOLD))
    assert held.kpis == before
    bought = session.apply(SimActionRequest(second.alert_id, SimActionKind.TOP_UP, {"units": 10}))
    assert bought.applied
    assert bought.kpis.realized_profit == before.realized_profit - 600
    session._kpis_cache = None
    assert bought.kpis == session.kpis()
    session.advance()
    advanced = session.kpis()
    session._kpis_cache = None
    assert advanced == session.kpis()
