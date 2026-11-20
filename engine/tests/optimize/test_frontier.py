"""Fresh-sample frontier trends, reporting and optional process execution."""

from collections.abc import Callable
from dataclasses import replace
from time import perf_counter

import numpy as np
import pandas as pd
import pytest

from optivoyage.optimize.evaluation import evaluate_portfolio
from optivoyage.optimize.frontier import _knee_index, efficient_frontier
from optivoyage.scenarios import FactorLoadings, ScenarioSet


def _inputs(count: int, seed: int) -> tuple[pd.DataFrame, ScenarioSet]:
    items = pd.DataFrame(
        {
            "item_id": ["variable", "moderate", "stable"],
            "destination_id": ["d1", "d2", "d3"],
            "supplier_id": ["s1", "s2", "s3"],
            "unit_cost": 10.0,
            "selling_price": [30.0, 22.0, 16.0],
            "salvage_value": 0.0,
            "lot_size": 1,
            "min_units": 0,
            "available_units": 10,
        }
    )
    rng = np.random.default_rng(seed)
    demand = np.where(rng.random((count, 3)) < [0.25, 0.1, 0.0], 0, 10).astype(np.float32)
    scenarios = ScenarioSet(
        tuple(items["item_id"]),
        demand,
        np.ones((count, 3), dtype=np.float32),
        np.ones((count, 3), dtype=np.float32),
        seed,
        FactorLoadings.default(),
    )
    return items, scenarios


def test_frontier_out_of_sample_cvar_trends_down_and_metrics_match() -> None:
    items, in_sample = _inputs(256, 411)
    _, out_sample = _inputs(10000, 412)
    result = efficient_frontier(
        items, in_sample, out_sample, 100, max_destination_share=1, max_supplier_share=1, gap=0
    )
    assert [point.risk_aversion for point in result.points] == [0, 0.1, 0.25, 0.5, 1, 2]
    cvars = np.array([point.cvar95 for point in result.points])
    assert (np.diff(cvars) <= 1.0).all(), f"Risk trend exceeded 1 INR sample noise: {cvars}"
    assert cvars[-1] < cvars[0]
    assert 0 <= result.knee_index < len(result.points)
    for point in result.points:
        assert point.solution.feasible
        assert not point.solution.fallback
        expected = evaluate_portfolio(items, point.solution.quantities, out_sample)
        assert point.expected_profit == pytest.approx(expected.expected_profit)
        assert point.var95 == pytest.approx(expected.var95)
        assert point.cvar95 == pytest.approx(expected.cvar95)
        assert point.probability_of_loss == pytest.approx(expected.probability_of_loss)
        assert point.spend == pytest.approx(
            point.solution.quantities @ items["unit_cost"].to_numpy()
        )


def test_knee_geometry_and_degenerate_frontiers() -> None:
    items, in_sample = _inputs(16, 430)
    _, out_sample = _inputs(10000, 431)
    result = efficient_frontier(
        items,
        in_sample,
        out_sample,
        100,
        risk_aversions=(0.0,),
        max_destination_share=1,
        max_supplier_share=1,
    )
    assert result.knee_index == 0
    base = result.points[0]
    points = tuple(
        replace(base, risk_aversion=weight, cvar95=risk, expected_profit=profit)
        for weight, risk, profit in [(0, 0, 0), (0.5, 1, 3), (2, 2, 3)]
    )
    assert _knee_index(points) == 1
    assert _knee_index(points[:2]) == 0
    collapsed = tuple(replace(point, cvar95=0, expected_profit=0) for point in points[::-1])
    assert _knee_index(collapsed) == 2


@pytest.mark.parametrize("reuse", ["same_object", "same_seed", "shared_array"])
def test_frontier_rejects_reused_samples(reuse: str) -> None:
    items, in_sample = _inputs(16, 440)
    _, out_sample = _inputs(16, 441)
    if reuse == "same_object":
        out_sample = in_sample
    elif reuse == "same_seed":
        out_sample = replace(out_sample, seed=in_sample.seed)
    else:
        out_sample = replace(out_sample, demand=in_sample.demand.view())
    with pytest.raises(ValueError, match="fresh scenarios"):
        efficient_frontier(items, in_sample, out_sample, 100)


@pytest.mark.parametrize("weights", [(), (-1.0,), (np.inf,), (np.nan,)])
def test_frontier_rejects_invalid_weights(weights: tuple[float, ...]) -> None:
    items, in_sample = _inputs(16, 450)
    _, out_sample = _inputs(16, 451)
    with pytest.raises(ValueError, match="risk_aversions"):
        efficient_frontier(items, in_sample, out_sample, 100, weights)


def test_frontier_rejects_infeasible_diversification() -> None:
    items, in_sample = _inputs(16, 460)
    _, out_sample = _inputs(16, 461)
    with pytest.raises(ValueError, match="No feasible frontier"):
        efficient_frontier(items, in_sample, out_sample, 5, min_items=3)


@pytest.mark.slow
def test_frontier_process_pool_matches_serial(
    record_property: Callable[[str, object], None],
) -> None:
    items, in_sample = _inputs(32, 611)
    _, out_sample = _inputs(10000, 612)
    options = {
        "risk_aversions": (0.0, 0.5, 1.0),
        "max_destination_share": 1,
        "max_supplier_share": 1,
        "gap": 0,
    }
    serial = efficient_frontier(items, in_sample, out_sample, 100, **options)
    started = perf_counter()
    parallel = efficient_frontier(
        items, in_sample, out_sample, 100, parallel=True, max_workers=2, **options
    )
    record_property("parallel_seconds", perf_counter() - started)
    assert parallel.knee_index == serial.knee_index
    for actual, expected in zip(parallel.points, serial.points, strict=True):
        assert actual.expected_profit == pytest.approx(expected.expected_profit)
        assert actual.cvar95 == pytest.approx(expected.cvar95)
        np.testing.assert_array_equal(actual.solution.quantities, expected.solution.quantities)
