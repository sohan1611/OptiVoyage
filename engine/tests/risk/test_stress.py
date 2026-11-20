"""Directional stresses, exact identity transformations and retained common draws."""

from dataclasses import replace

import numpy as np
import pytest

from optivoyage.optimize.evaluation import evaluate_portfolio
from optivoyage.risk import apply_stress, list_stress_tests, simulate_plan


@pytest.mark.parametrize("stress", list_stress_tests(), ids=lambda stress: stress.stress_id)
def test_stress_direction_purity_and_paired_results(risk_case: tuple, stress: object) -> None:
    items, quantities, inputs = risk_case
    draws = inputs.draw(n_scenarios=701, seed=42)
    copies = [
        array.copy()
        for array in (
            draws.demand,
            draws.price_multiplier,
            draws.cost_multiplier,
            draws.gross_demand,
        )
    ]
    original_items = inputs.items.copy(deep=True)
    parameters = stress.to_dict()["parameters"]
    stressed = apply_stress(stress, draws, inputs, items, quantities)
    baseline = evaluate_portfolio(items, quantities, draws)
    result = evaluate_portfolio(items, quantities, stressed)
    assert result.expected_profit < baseline.expected_profit
    assert result.cvar95 >= baseline.cvar95
    assert (result.scenario_profit <= baseline.scenario_profit + 1e-9).all()
    for array, original in zip(
        (draws.demand, draws.price_multiplier, draws.cost_multiplier, draws.gross_demand),
        copies,
        strict=True,
    ):
        np.testing.assert_array_equal(array, original)
    assert inputs.items.equals(original_items)
    assert stress.parameters == parameters
    assert stressed.seed == draws.seed
    assert stressed.loadings is draws.loadings
    echoed = stressed.meta["stress_parameters"]
    assert all(echoed[key] == value for key, value in stress.parameters.items())
    report = simulate_plan(items, quantities, inputs, 701, seed=42, stresses=(stress,))
    assert report.stress_results[0].expected_profit == result.expected_profit
    assert (
        report.stress_results[0].delta_profit == result.expected_profit - baseline.expected_profit
    )
    assert report.stress_results[0].cvar_95 == result.cvar95
    assert report.stress_results[0].prob_loss == result.probability_of_loss


@pytest.mark.parametrize("stress", list_stress_tests(), ids=lambda stress: stress.stress_id)
def test_zero_magnitude_stress_is_exact_identity(risk_case: tuple, stress: object) -> None:
    items, quantities, inputs = risk_case
    key, value = {
        "destination_shock": ("demand_drop", 0.0),
        "cancellation_spike": ("multiplier", 1.0),
        "fx_move": ("depreciation", 0.0),
        "price_war": ("price_drop", 0.0),
        "event_cancelled": ("removal_fraction", 0.0),
    }[stress.kind]
    stress = replace(stress, parameters={**stress.parameters, key: value})
    draws = inputs.draw(n_scenarios=100, seed=45)
    assert apply_stress(stress, draws, inputs, items, quantities) is draws
    report = simulate_plan(items, quantities, inputs, 100, seed=45, stresses=(stress,))
    result = report.stress_results[0]
    assert result.expected_profit == report.expected_profit
    assert result.cvar_95 == report.cvar_95
    assert result.prob_loss == report.prob_loss
    assert result.delta_profit == 0


def test_destination_uses_purchased_exposure_and_regional_months(risk_case: tuple) -> None:
    items, quantities, inputs = risk_case
    draws = inputs.draw(n_scenarios=31, seed=42)
    stress, regional = list_stress_tests()[:2]
    stressed = apply_stress(stress, draws, inputs, items, quantities)
    assert stressed.meta["stress_parameters"]["destination_id"] == "dubai"
    np.testing.assert_array_equal(stressed.demand[:, [0, 1, 3]], draws.demand[:, [0, 1, 3]])
    # Exposure is calculated only on supplied purchased lines, even with a larger draw universe.
    stressed = apply_stress(stress, draws, inputs, items.iloc[:1], quantities[:1])
    assert stressed.meta["stress_parameters"]["destination_id"] == "goa"
    selected = inputs.items.copy()
    selected.loc[1, "travel_week"] = "2027-11-01"
    inputs = replace(inputs, items=selected)
    stressed = apply_stress(regional, draws, inputs, items, quantities)
    np.testing.assert_allclose(stressed.demand[:, 0], draws.demand[:, 0] * np.float32(0.65))
    np.testing.assert_array_equal(stressed.demand[:, 1:], draws.demand[:, 1:])


def test_cancellation_realized_rates_scale_and_cap(risk_case: tuple) -> None:
    items, quantities, inputs = risk_case
    draws = inputs.draw(n_scenarios=100, seed=42)
    stress = list_stress_tests()[2]
    stressed = apply_stress(stress, draws, inputs, items, quantities)
    np.testing.assert_array_equal(
        stressed.demand, np.maximum(0, draws.gross_demand - 2 * (draws.gross_demand - draws.demand))
    )
    assert stressed.gross_demand is draws.gross_demand
    with pytest.raises(ValueError, match="gross"):
        apply_stress(stress, replace(draws, gross_demand=None), inputs, items, quantities)


def test_fx_only_deferred_foreign_costs_and_price_war_only_undercut(risk_case: tuple) -> None:
    items, quantities, inputs = risk_case
    draws = inputs.draw(n_scenarios=100, seed=42)
    fx, price = list_stress_tests()[3:5]
    stressed = apply_stress(fx, draws, inputs, items, quantities)
    np.testing.assert_array_equal(
        stressed.cost_multiplier[:, [0, 1, 3]], draws.cost_multiplier[:, [0, 1, 3]]
    )
    np.testing.assert_allclose(
        stressed.cost_multiplier[:, 2], draws.cost_multiplier[:, 2] / np.float32(0.92), rtol=1e-6
    )
    assert stressed.demand is draws.demand
    assert stressed.price_multiplier is draws.price_multiplier
    stressed = apply_stress(price, draws, inputs, items, quantities)
    np.testing.assert_array_equal(
        stressed.price_multiplier[:, [1, 3]], draws.price_multiplier[:, [1, 3]]
    )
    np.testing.assert_allclose(
        stressed.price_multiplier[:, [0, 2]], draws.price_multiplier[:, [0, 2]] * np.float32(0.88)
    )


def test_event_selects_largest_applicable_and_preserves_overlap(risk_case: tuple) -> None:
    items, quantities, inputs = risk_case
    draws = inputs.draw(n_scenarios=100, seed=42)
    stress = list_stress_tests()[-1]
    stressed = apply_stress(stress, draws, inputs, items, quantities)
    assert stressed.meta["stress_parameters"]["event_id"] == "largest"
    np.testing.assert_allclose(stressed.demand[:, 0], draws.demand[:, 0] * np.float32(1.2 / 2.2))
    np.testing.assert_array_equal(stressed.demand[:, 1:], draws.demand[:, 1:])
    events = inputs.calendar_events.iloc[:1].copy()
    events.loc[0, "end_date"] = "2027-07-05"
    inputs = replace(inputs, calendar_events=events)
    stressed = apply_stress(stress, draws, inputs, items, quantities)
    np.testing.assert_allclose(
        stressed.demand[:, 0], draws.demand[:, 0] * np.float32(1 / (1 + 1 / 7))
    )


@pytest.mark.parametrize(
    ("kind", "key", "value"),
    [
        (0, "demand_drop", -0.1),
        (0, "demand_drop", float("nan")),
        (2, "multiplier", -1),
        (3, "depreciation", 1.0),
        (4, "price_drop", 2.0),
        (5, "removal_fraction", "bad"),
    ],
)
def test_invalid_stress_parameters(risk_case: tuple, kind: int, key: str, value: object) -> None:
    items, quantities, inputs = risk_case
    draws = inputs.draw(n_scenarios=10, seed=42)
    stress = replace(list_stress_tests()[kind], parameters={key: value})
    with pytest.raises(ValueError, match=r"Stress|FX"):
        apply_stress(stress, draws, inputs, items, quantities)
