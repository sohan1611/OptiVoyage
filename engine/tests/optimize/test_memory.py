"""Lossless buffer reuse and column-major reductions for scenario accounting."""

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from optivoyage.optimize._portfolio import (
    PortfolioData,
    loss_tail,
    prepare_data,
    risk_objective,
    scenario_profit_matrix,
    scenario_profits,
)
from optivoyage.optimize.evaluation import evaluate_portfolio
from optivoyage.optimize.milp import _build_model
from optivoyage.scenarios import FactorLoadings, ScenarioSet


def case(seed: int, count: int) -> tuple[pd.DataFrame, ScenarioSet]:
    rng = np.random.default_rng(seed)
    n = 7
    items = pd.DataFrame(
        {
            "item_id": [f"item-{i}" for i in range(n)],
            "destination_id": [f"destination-{i % 3}" for i in range(n)],
            "supplier_id": [f"supplier-{i % 2}" for i in range(n)],
            "unit_cost": rng.uniform(100, 100_000, n),
            "selling_price": rng.uniform(100, 200_000, n),
            "salvage_value": rng.uniform(100, 100_000, n),
            "lot_size": 1,
            "min_units": 0,
            "available_units": 100,
        }
    )
    shape = (count, n)
    scenarios = ScenarioSet(
        tuple(items["item_id"]),
        rng.uniform(0, 200, shape).astype(np.float32),
        rng.uniform(0.1, 2, shape).astype(np.float32),
        rng.uniform(0.1, 2, shape).astype(np.float32),
        seed,
        FactorLoadings.default(),
        sales_retention=rng.uniform(0, 1, shape).astype(np.float32),
    )
    return items, scenarios


def original_data(items: pd.DataFrame, scenarios: ScenarioSet) -> PortfolioData:
    """Reproduce the previous float64 aligned buffers as an independent numerical reference."""
    current = prepare_data(items, scenarios)
    columns = pd.Index(scenarios.item_ids).get_indexer(tuple(items["item_id"]))
    demand, prices, costs = (
        np.asarray(array[:, columns], dtype=np.float64)
        for array in (scenarios.demand, scenarios.price_multiplier, scenarios.cost_multiplier)
    )
    retention = (
        np.ones_like(demand)
        if scenarios.sales_retention is None
        else np.asarray(scenarios.sales_retention[:, columns], dtype=np.float64)
    )
    return replace(
        current,
        demand=demand,
        retention=retention,
        margin=current.price * prices - current.salvage,
        purchase=current.cost * costs - current.salvage,
    )


@pytest.mark.parametrize("seed", [17, 91, 203])
@pytest.mark.parametrize("count", [33, 10_000])
def test_buffer_reuse_preserves_original_accounting(seed: int, count: int) -> None:
    items, scenarios = case(seed, count)
    arrays = (
        scenarios.demand,
        scenarios.price_multiplier,
        scenarios.cost_multiplier,
        scenarios.sales_retention,
    )
    before = [array.copy() for array in arrays if array is not None]
    old = original_data(items, scenarios)
    data = prepare_data(items, scenarios)
    assert np.shares_memory(data.demand, scenarios.demand)
    assert np.shares_memory(data.retention, scenarios.sales_retention)
    assert data.margin.dtype == data.purchase.dtype == np.float64
    q = np.arange(len(items), dtype=np.float64) * 11
    expected_sales = np.where(old.margin >= 0, np.minimum(old.demand, q * old.retention), 0.0)
    expected_profits = old.margin * expected_sales - old.purchase * q
    sales, profits = scenario_profits(data, q)
    np.testing.assert_array_equal(sales, expected_sales)
    np.testing.assert_array_equal(profits, expected_profits)
    np.testing.assert_array_equal(scenario_profit_matrix(data, q), expected_profits)
    assert sales.flags.f_contiguous
    assert profits.flags.f_contiguous
    total = expected_profits.sum(axis=1)
    var, cvar, weights = loss_tail(-total, 0.95)
    assert risk_objective(data, q, 0.5, 0.95) == float(total.mean()) - 0.5 * cvar
    report = evaluate_portfolio(items, q, scenarios)
    assert report.expected_profit == float(total.mean())
    assert (report.var95, report.cvar95) == (var, cvar)
    np.testing.assert_array_equal(report.scenario_profit, total)
    np.testing.assert_array_equal(report.per_item["expected_profit"], expected_profits.mean(axis=0))
    np.testing.assert_array_equal(
        report.per_item["cvar_contribution"], -(weights @ expected_profits)
    )
    np.testing.assert_array_equal(
        report.per_item["expected_units_sold"], expected_sales.mean(axis=0)
    )
    np.testing.assert_array_equal(
        report.per_item["expected_unsold_cost"],
        ((q - expected_sales) * (old.purchase + old.salvage)).mean(axis=0),
    )
    np.testing.assert_array_equal(
        report.per_item["expected_lost_sales"], (old.demand - expected_sales).mean(axis=0)
    )
    for array, original in zip(
        (array for array in arrays if array is not None), before, strict=True
    ):
        np.testing.assert_array_equal(array, original)


@pytest.mark.parametrize("seed", [23, 54])
@pytest.mark.parametrize("complete_hinges", [False, True])
def test_sparse_model_matches_original_float64_inputs(seed: int, complete_hinges: bool) -> None:
    items, scenarios = case(seed, 256)
    data, old = prepare_data(items, scenarios), original_data(items, scenarios)
    models = [
        _build_model(value, 1_000_000, 0.5, 0.95, 1.0, 1.0, None, complete_hinges=complete_hinges)
        for value in (data, old)
    ]
    for name in ("objective", "integrality", "lower", "upper", "constraint_upper"):
        np.testing.assert_array_equal(getattr(models[0], name), getattr(models[1], name))
    for name in ("data", "indices", "indptr"):
        np.testing.assert_array_equal(
            getattr(models[0].matrix, name), getattr(models[1].matrix, name)
        )


def test_permuted_columns_copy_without_changing_results() -> None:
    items, scenarios = case(71, 65)
    items = items.iloc[[6, 2, 4]]
    data, old = prepare_data(items, scenarios), original_data(items, scenarios)
    assert not np.shares_memory(data.demand, scenarios.demand)
    np.testing.assert_array_equal(data.demand, old.demand)
    np.testing.assert_array_equal(data.margin, old.margin)
    np.testing.assert_array_equal(data.purchase, old.purchase)
