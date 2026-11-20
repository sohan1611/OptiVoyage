"""Analytic loss tails, Euler attribution and scenario accounting checks."""

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
from scipy.stats import norm

from optivoyage.optimize.evaluation import evaluate_portfolio
from optivoyage.scenarios import FactorLoadings, ScenarioSet


def _case() -> tuple[pd.DataFrame, ScenarioSet]:
    items = pd.DataFrame(
        {
            "item_id": ["a", "b", "c"],
            "destination_id": ["north", "north", "south"],
            "supplier_id": ["s1", "s2", "s1"],
            "unit_cost": [6.0, 8.0, 7.0],
            "selling_price": [12.0, 18.0, 15.0],
            "salvage_value": [2.0, 3.0, 1.0],
            "lot_size": 1,
            "min_units": 0,
            "available_units": 10,
        }
    )
    scenarios = ScenarioSet(
        tuple(items["item_id"]),
        np.array([[1, 0, 2], [3, 2, 5], [4, 1, 0], [2, 3, 4]], dtype=np.float32),
        np.array([[1, 1.2, 0.8], [0.9, 1, 1.1], [1.1, 0.8, 1], [1, 1, 1]], dtype=np.float32),
        np.array([[1.2, 1, 0.9], [1, 1.1, 1], [0.9, 1, 1.1], [1, 1, 1]], dtype=np.float32),
        901,
        FactorLoadings.default(),
    )
    return items, scenarios


def test_evaluation_accounting_and_destination_aggregates() -> None:
    items, scenarios = _case()
    q = np.array([3, 2, 4])
    actual = evaluate_portfolio(items, q, scenarios)
    sales = np.minimum(q, scenarios.demand.astype(float))
    p, c, v = (
        items[column].to_numpy(float) for column in ("selling_price", "unit_cost", "salvage_value")
    )
    profits = p * scenarios.price_multiplier.astype(float) * sales + v * (q - sales)
    profits -= c * scenarios.cost_multiplier.astype(float) * q
    total = profits.sum(axis=1)
    assert actual.expected_profit == pytest.approx(total.mean())
    assert actual.profit_std == pytest.approx(total.std())
    assert actual.var95 == actual.cvar95 == pytest.approx(-total.min())
    assert actual.probability_of_loss == pytest.approx((total < 0).mean())
    assert actual.expected_units_sold == pytest.approx(sales.sum(axis=1).mean())
    assert actual.expected_sell_through == pytest.approx(sales.sum(axis=1).mean() / q.sum())
    assert actual.expected_unsold_units == pytest.approx((q - sales).sum(axis=1).mean())
    assert actual.expected_unsold_cost == pytest.approx(
        ((q - sales) * c * scenarios.cost_multiplier.astype(float)).sum(axis=1).mean()
    )
    assert actual.expected_lost_sales == pytest.approx(
        (scenarios.demand - sales).sum(axis=1).mean()
    )
    np.testing.assert_allclose(actual.per_item["expected_profit"], profits.mean(axis=0))
    np.testing.assert_allclose(actual.per_item["cvar_contribution"], -profits[total.argmin()])
    assert actual.per_item["cvar_contribution"].sum() == pytest.approx(actual.cvar95)
    destinations = actual.per_destination.set_index("destination_id")
    assert destinations.loc["north", "expected_profit"] == pytest.approx(
        profits[:, :2].sum(axis=1).mean()
    )
    assert destinations["expected_profit"].sum() == pytest.approx(actual.expected_profit)
    assert destinations["cvar_contribution"].sum() == pytest.approx(actual.cvar95)
    assert destinations.loc["north", "expected_sell_through"] == pytest.approx(
        sales[:, :2].sum(axis=1).mean() / 5
    )


def test_normal_profit_cvar_matches_analytic_tail_within_two_percent() -> None:
    items, scenarios = _case()
    items = items.iloc[:1].copy()
    items["unit_cost"], items["selling_price"], items["salvage_value"] = 1000, 1000, 0
    rng = np.random.default_rng(2501)
    mu, sigma, count = 20.0, 30.0, 100_000
    profit = rng.normal(mu, sigma, (count, 1))
    scenarios = replace(
        scenarios,
        item_ids=("a",),
        demand=np.ones((count, 1), dtype=np.float32),
        price_multiplier=(1 + profit / 1000).astype(np.float32),
        cost_multiplier=np.ones((count, 1), dtype=np.float32),
        seed=2501,
    )
    result = evaluate_portfolio(items, [1], scenarios)
    expected_var = -mu + sigma * norm.ppf(0.95)
    expected_cvar = -mu + sigma * norm.pdf(norm.ppf(0.95)) / 0.05
    assert result.var95 == pytest.approx(expected_var, rel=0.02)
    assert result.cvar95 == pytest.approx(expected_cvar, rel=0.02)
    assert result.profit_std == pytest.approx(sigma, rel=0.02)
    assert result.probability_of_loss == pytest.approx(norm.cdf(-mu / sigma), abs=0.01)
    assert result.per_item["cvar_contribution"].sum() == pytest.approx(result.cvar95)


def test_fractional_tail_mass_and_ties_have_additive_unbiased_attribution() -> None:
    items, scenarios = _case()
    items = items.iloc[:2].copy()
    items["unit_cost"], items["selling_price"], items["salvage_value"] = 100, 100, 0
    losses = np.zeros((30, 2))
    losses[:3] = [[60, 30], [90, -10], [-10, 90]]
    scenarios = replace(
        scenarios,
        item_ids=("a", "b"),
        demand=np.ones((30, 2), dtype=np.float32),
        price_multiplier=np.ones((30, 2), dtype=np.float32),
        cost_multiplier=(1 + losses / 100).astype(np.float32),
    )
    result = evaluate_portfolio(items, [1, 1], scenarios)
    # Worst 5% contains one full observation plus half of the two tied observations.
    assert result.var95 == pytest.approx(80, abs=1e-5)
    assert result.cvar95 == pytest.approx((90 + 0.5 * 80) / 1.5, abs=1e-5)
    np.testing.assert_allclose(result.per_item["cvar_contribution"], [160 / 3, 100 / 3], atol=1e-5)
    assert result.per_destination["cvar_contribution"].sum() == pytest.approx(result.cvar95)
    reversed_scenarios = replace(
        scenarios,
        demand=scenarios.demand[::-1],
        price_multiplier=scenarios.price_multiplier[::-1],
        cost_multiplier=scenarios.cost_multiplier[::-1],
    )
    reversed_result = evaluate_portfolio(items, [1, 1], reversed_scenarios)
    np.testing.assert_allclose(
        result.per_item["cvar_contribution"], reversed_result.per_item["cvar_contribution"]
    )


def test_profitable_tail_and_hedging_contributions_remain_negative() -> None:
    items, scenarios = _case()
    items = items.iloc[:2].copy()
    items["unit_cost"], items["selling_price"], items["salvage_value"] = 100, 100, 0
    scenarios = replace(
        scenarios,
        item_ids=("a", "b"),
        demand=np.ones((8, 2), dtype=np.float32),
        price_multiplier=np.tile(np.array([0.9, 1.2], dtype=np.float32), (8, 1)),
        cost_multiplier=np.ones((8, 2), dtype=np.float32),
    )
    result = evaluate_portfolio(items, [1, 1], scenarios)
    assert result.cvar95 == pytest.approx(-10, abs=1e-5)
    np.testing.assert_allclose(result.per_item["cvar_contribution"], [10, -20], atol=1e-5)
    assert result.per_item["cvar_contribution"].sum() == pytest.approx(result.cvar95)


def test_zero_quantities_and_empty_portfolio() -> None:
    items, scenarios = _case()
    empty_purchase = evaluate_portfolio(items, [0, 0, 0], scenarios)
    assert empty_purchase.expected_profit == empty_purchase.cvar95 == 0
    assert empty_purchase.expected_sell_through == empty_purchase.expected_unsold_cost == 0
    assert empty_purchase.expected_lost_sales == pytest.approx(scenarios.demand.sum(axis=1).mean())
    np.testing.assert_array_equal(empty_purchase.per_item["expected_sell_through"], 0)
    empty = evaluate_portfolio(items.iloc[:0], [], scenarios)
    assert empty.expected_profit == empty.profit_std == empty.var95 == empty.cvar95 == 0
    assert empty.per_item.empty
    assert empty.per_destination.empty


def test_evaluation_alignment_and_withheld_sales() -> None:
    items, scenarios = _case()
    selected = items.iloc[[2, 0]]
    result = evaluate_portfolio(selected, [4, 3], scenarios)
    expected = evaluate_portfolio(items, [3, 0, 4], scenarios)
    np.testing.assert_allclose(result.scenario_profit, expected.scenario_profit)
    assert list(result.per_item["item_id"]) == ["c", "a"]
    scenarios = replace(scenarios, price_multiplier=np.zeros_like(scenarios.price_multiplier))
    withheld = evaluate_portfolio(items, [3, 2, 4], scenarios)
    assert withheld.expected_units_sold == 0
    assert withheld.expected_unsold_units == 9
    assert withheld.expected_lost_sales == pytest.approx(scenarios.demand.sum(axis=1).mean())


@pytest.mark.parametrize("quantities", [[1, 2], [1, -1, 0], [1, np.nan, 0], [[1, 2, 3]]])
def test_invalid_evaluation_quantities(quantities: list[object]) -> None:
    items, scenarios = _case()
    with pytest.raises(ValueError, match="quantities"):
        evaluate_portfolio(items, quantities, scenarios)


@pytest.mark.parametrize(
    "invalid", ["missing", "duplicate", "shape", "negative", "infinite", "empty"]
)
def test_invalid_scenario_inputs(invalid: str) -> None:
    items, scenarios = _case()
    if invalid == "missing":
        scenarios = replace(scenarios, item_ids=("missing", "b", "c"))
    elif invalid == "duplicate":
        scenarios = replace(scenarios, item_ids=("a", "b", "b"))
    elif invalid == "shape":
        scenarios = replace(scenarios, cost_multiplier=np.ones((3, 3), dtype=np.float32))
    elif invalid == "negative":
        scenarios = replace(scenarios, demand=-np.ones((4, 3), dtype=np.float32))
    elif invalid == "infinite":
        scenarios = replace(scenarios, price_multiplier=np.full((4, 3), np.inf, dtype=np.float32))
    else:
        scenarios = replace(scenarios, demand=np.zeros((0, 3), dtype=np.float32))
    with pytest.raises(ValueError, match=r"Scenario|scenario|identical"):
        evaluate_portfolio(items, [1, 2, 3], scenarios)
