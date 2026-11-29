"""Integer-oracle, independent-solver and purchasing-feasibility checks."""

from collections.abc import Callable
from dataclasses import asdict, replace
from itertools import product
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from numpy.typing import ArrayLike, NDArray
from scipy.optimize import OptimizeResult

from optivoyage.data.store import DatasetStore, write_dataset
from optivoyage.demand.baseline import QUANTILE_COLUMNS
from optivoyage.opportunity.scorer import score_items, screen
from optivoyage.optimize.greedy import allocate_greedy
from optivoyage.optimize.milp import solve_portfolio
from optivoyage.optimize.newsvendor import critical_ratio
from optivoyage.scenarios import FactorLoadings, QuantileMarginals, ScenarioSet, generate
from optivoyage.twin.simulator import TwinOutput


def _items(seed: int, n: int = 3) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    costs = rng.integers(2, 10, n).astype(float)
    frame = pd.DataFrame(
        {
            "item_id": [f"item-{i}" for i in range(n)],
            "destination_id": rng.integers(0, 3, n).astype(str),
            "supplier_id": rng.integers(0, 3, n).astype(str),
            "unit_cost": costs,
            "selling_price": rng.integers(8, 22, n).astype(float),
            "salvage_value": costs * rng.uniform(0, 0.8, n),
            "lot_size": rng.integers(1, 4, n),
            "min_units": rng.integers(0, 6, n),
            "available_units": rng.integers(0, 11, n),
        }
    )
    frame[QUANTILE_COLUMNS] = np.sort(rng.uniform(0, 12, (n, 7)), axis=1)
    return frame


def _scenarios(items: pd.DataFrame, seed: int = 9, count: int = 8) -> ScenarioSet:
    rng = np.random.default_rng(seed)
    shape = (count, len(items))
    return ScenarioSet(
        tuple(items["item_id"]),
        rng.integers(0, 13, shape).astype(np.float32),
        rng.uniform(0.7, 1.3, shape).astype(np.float32),
        rng.uniform(0.8, 1.2, shape).astype(np.float32),
        seed,
        FactorLoadings.default(),
    )


def _objective(
    items: pd.DataFrame,
    q: ArrayLike,
    scenarios: ScenarioSet,
    risk_aversion: float,
    alpha: float = 0.95,
) -> float:
    price, cost, salvage = (
        items[c].to_numpy(float) for c in ("selling_price", "unit_cost", "salvage_value")
    )
    margin = price * scenarios.price_multiplier.astype(float) - salvage
    purchase = cost * scenarios.cost_multiplier.astype(float) - salvage
    retention = (
        1.0 if scenarios.sales_retention is None else scenarios.sales_retention.astype(float)
    )
    sales = np.where(margin >= 0, np.minimum(q * retention, scenarios.demand.astype(float)), 0)
    profits = (margin * sales - purchase * q).sum(axis=1)
    losses = -profits
    # Minimize over every empirical breakpoint, independently of tail sorting.
    cvar = min(
        float(eta + np.maximum(losses - eta, 0).mean() / (1 - alpha)) for eta in np.unique(losses)
    )
    return float(profits.mean()) - risk_aversion * cvar


def _feasible(
    frame: pd.DataFrame,
    q: NDArray[np.int64],
    budget: float,
    destination_share: float,
    supplier_share: float,
    min_items: int = 0,
) -> bool:
    spend = frame["unit_cost"].to_numpy() * q
    return bool(
        spend.sum() <= budget + 1e-8
        and (q >= 0).all()
        and (q <= frame["available_units"].to_numpy()).all()
        and (q % frame["lot_size"].to_numpy() == 0).all()
        and ((q == 0) | (q >= frame["min_units"].to_numpy())).all()
        and np.count_nonzero(q) >= min_items
        and all(
            (pd.Series(spend).groupby(frame[c].to_numpy()).sum() <= share * budget + 1e-8).all()
            for c, share in (("destination_id", destination_share), ("supplier_id", supplier_share))
        )
    )


@pytest.mark.parametrize("seed", range(8))
@pytest.mark.parametrize("risk_aversion", [0.0, 1.0])
@pytest.mark.parametrize("alpha", [0.8, 0.95])
def test_milp_matches_brute_force(seed: int, risk_aversion: float, alpha: float) -> None:
    items = _items(seed)
    scenarios = _scenarios(items, seed + 100)
    budget, destination_share, supplier_share = 90.0, 0.7, 0.6
    choices = [
        [
            0,
            *range(
                max(1, (int(row.min_units) + int(row.lot_size) - 1) // int(row.lot_size))
                * int(row.lot_size),
                int(row.available_units) + 1,
                int(row.lot_size),
            ),
        ]
        for row in items.itertuples()
    ]
    best = max(
        _objective(items, np.array(q), scenarios, risk_aversion, alpha)
        for q in product(*choices)
        if _feasible(items, np.array(q, dtype=np.int64), budget, destination_share, supplier_share)
    )
    actual = solve_portfolio(
        items, scenarios, budget, risk_aversion, alpha, destination_share, supplier_share, gap=0
    )
    assert actual.solver_status == 0
    assert actual.feasible
    assert not actual.fallback
    assert actual.objective == pytest.approx(best, rel=1e-8, abs=1e-7)
    assert _objective(items, actual.quantities, scenarios, risk_aversion, alpha) == pytest.approx(
        best
    )
    assert actual.quantities.dtype == np.int64
    # Whole-lot hinges replace one sales variable per scenario/item pair.
    assert actual.model_size.variables >= 2 * len(items) + 1 + 8
    assert (
        actual.model_size.variables
        <= 2 * len(items) + int((items["available_units"] // items["lot_size"]).sum()) + 1 + 8
    )


@pytest.mark.parametrize("risk_aversion", [0.0, 1.0])
@pytest.mark.parametrize("retained", [False, True])
def test_milp_ortools_cross_check(risk_aversion: float, retained: bool) -> None:
    pytest.importorskip("ortools.linear_solver.pywraplp")
    from optivoyage.optimize import ortools_check

    if ortools_check.pywraplp.Solver.CreateSolver("SCIP") is None:
        pytest.skip("The optional OR-Tools installation has no SCIP backend")
    items = _items(347, 4)
    items["available_units"], items["min_units"] = 9, 0
    scenarios = _scenarios(items, 348)
    if retained:
        scenarios = replace(scenarios, sales_retention=np.full_like(scenarios.demand, 0.8))
    options = {
        "risk_aversion": risk_aversion,
        "max_destination_share": 0.7,
        "max_supplier_share": 0.65,
        "gap": 0,
    }
    actual = solve_portfolio(items, scenarios, 120, **options)
    checked = ortools_check.solve_portfolio(items, scenarios, 120, **options)
    assert actual.solver_status == checked.solver_status == 0
    assert not actual.fallback
    assert not checked.fallback
    assert checked.objective == pytest.approx(actual.objective, rel=1e-6, abs=1e-7)
    assert checked.model_size.items == actual.model_size.items
    assert checked.model_size.scenarios == actual.model_size.scenarios
    assert checked.model_size.integer_variables == actual.model_size.integer_variables
    assert actual.model_size.variables <= checked.model_size.variables


@pytest.mark.parametrize("risk_aversion", [0.0, 1.0])
def test_retained_capacity_matches_exhaustive_portfolios(risk_aversion: float) -> None:
    items = _items(8, 2)
    items["lot_size"], items["min_units"], items["available_units"] = 1, 0, 4
    items["unit_cost"], items["selling_price"], items["salvage_value"] = 2.0, 5.0, 0.5
    scenarios = replace(
        _scenarios(items, count=4),
        demand=np.array([[1, 4], [3, 2], [4, 4], [2, 1]], dtype=np.float32),
        price_multiplier=np.ones((4, 2), dtype=np.float32),
        cost_multiplier=np.ones((4, 2), dtype=np.float32),
        sales_retention=np.array([[0, 1], [0.5, 0.75], [0.9, 1], [1, 0.25]], dtype=np.float32),
    )
    best = max(
        _objective(items, np.array(q), scenarios, risk_aversion)
        for q in product(range(5), repeat=2)
        if _feasible(items, np.array(q), 12, 1, 1)
    )
    solution = solve_portfolio(
        items, scenarios, 12, risk_aversion, max_destination_share=1, max_supplier_share=1, gap=0
    )
    assert solution.solver_status == 0
    assert not solution.fallback
    assert solution.objective == pytest.approx(best, abs=1e-7)


def test_zero_risk_reproduces_scenario_newsvendor() -> None:
    items = _items(4)
    items["unit_cost"], items["selling_price"], items["salvage_value"] = (
        [3, 5, 9],
        [12, 15, 18],
        [1, 2, 3],
    )
    items["lot_size"], items["min_units"], items["available_units"] = [2, 3, 1], 0, 30
    scenarios = _scenarios(items)
    scenarios = replace(
        scenarios,
        price_multiplier=np.ones((8, 3), dtype=np.float32),
        cost_multiplier=np.ones((8, 3), dtype=np.float32),
    )
    actual = solve_portfolio(
        items, scenarios, 10000, 0, max_destination_share=1, max_supplier_share=1, gap=0
    )
    fractiles = critical_ratio(items["selling_price"], items["unit_cost"], items["salvage_value"])
    for i, fractile in enumerate(fractiles):
        optimum = np.quantile(scenarios.demand[:, i], fractile, method="inverted_cdf")
        assert abs(actual.quantities[i] - optimum) <= items.iloc[i]["lot_size"]
    assert not actual.fallback


@settings(max_examples=60, deadline=None, database=None)
@given(
    seed=st.integers(0, 100000),
    n=st.integers(1, 8),
    budget=st.integers(1, 500),
    destination_share=st.sampled_from([0.25, 0.5, 1.0]),
    supplier_share=st.sampled_from([0.2, 0.6, 1.0]),
    risk_aversion=st.sampled_from([0.0, 0.5, 1.0]),
)
def test_milp_random_invariants(
    seed: int,
    n: int,
    budget: int,
    destination_share: float,
    supplier_share: float,
    risk_aversion: float,
) -> None:
    items = _items(seed, n)
    scenarios = _scenarios(items, seed + 1)
    result = solve_portfolio(
        items,
        scenarios,
        budget,
        risk_aversion,
        max_destination_share=destination_share,
        max_supplier_share=supplier_share,
    )
    assert result.feasible
    assert _feasible(items, result.quantities, budget, destination_share, supplier_share)
    greedy = allocate_greedy(items, budget, destination_share, supplier_share)
    assert result.objective >= _objective(items, greedy.quantities, scenarios, risk_aversion) - 1e-7


def test_minimum_item_count_requires_real_purchases() -> None:
    items = _items(7, 3)
    items["available_units"], items["min_units"], items["lot_size"] = 5, 0, 1
    items["selling_price"], items["unit_cost"], items["salvage_value"] = 1.0, 5.0, 0.0
    scenarios = _scenarios(items)
    actual = solve_portfolio(
        items, scenarios, 100, min_items=2, max_destination_share=1, max_supplier_share=1, gap=0
    )
    assert actual.feasible
    assert not actual.fallback
    assert np.count_nonzero(actual.quantities) == 2
    assert actual.quantities.sum() == 2
    assert _feasible(items, actual.quantities, 100, 1, 1, 2)
    items["available_units"] = 0
    infeasible = solve_portfolio(
        items, scenarios, 100, min_items=1, max_destination_share=1, max_supplier_share=1
    )
    assert infeasible.solver_status == 2
    assert infeasible.fallback
    assert not infeasible.feasible
    assert "does not satisfy min_items" in infeasible.message


def test_negative_sale_margin_matches_permitted_recourse() -> None:
    items = _items(0, 1)
    items["unit_cost"], items["selling_price"], items["salvage_value"] = 5, 10, 2
    items["lot_size"], items["min_units"], items["available_units"] = 1, 0, 5
    scenarios = _scenarios(items)
    scenarios = replace(
        scenarios,
        demand=np.full((8, 1), 10, dtype=np.float32),
        price_multiplier=np.zeros((8, 1), dtype=np.float32),
        cost_multiplier=np.ones((8, 1), dtype=np.float32),
    )
    result = solve_portfolio(
        items, scenarios, 100, 1, min_items=1, max_destination_share=1, max_supplier_share=1, gap=0
    )
    np.testing.assert_array_equal(result.quantities, [1])
    assert result.objective == pytest.approx(-6)


def test_zero_spend_cap_yields_a_feasible_empty_portfolio() -> None:
    items = _items(3)
    result = solve_portfolio(items, _scenarios(items), 100, max_destination_share=0)
    assert result.feasible
    assert result.spend == 0
    assert not np.any(result.quantities)


def test_timeout_keeps_feasible_incumbent() -> None:
    items = _items(3)
    scenarios = _scenarios(items)
    exact = solve_portfolio(items, scenarios, 100, gap=0)
    incumbent = np.zeros(exact.model_size.variables)
    incumbent[: len(items)] = exact.quantities / items["lot_size"].to_numpy()
    result = OptimizeResult(status=1, x=incumbent, message="Time limit", mip_gap=0.02)
    with patch("optivoyage.optimize.milp.milp", return_value=result):
        actual = solve_portfolio(items, scenarios, 100)
    assert actual.solver_status == 1
    assert actual.feasible
    assert not actual.fallback
    assert actual.gap == 0.02
    assert actual.solver.status == "feasible"
    assert actual.solver.actual == "milp_cvar"
    assert actual.solver.gap == 0.02
    assert actual.solver.fallback_reason is None
    np.testing.assert_array_equal(actual.quantities, exact.quantities)


@pytest.mark.parametrize("status", [1, 2, 3, 4])
def test_solver_without_incumbent_has_diagnosed_fallback(
    status: int,
    caplog: pytest.LogCaptureFixture,
) -> None:
    items = _items(1, 1)
    items["unit_cost"], items["selling_price"], items["salvage_value"] = 2, 10, 0
    items["lot_size"], items["min_units"], items["available_units"] = 1, 0, 5
    items[QUANTILE_COLUMNS] = 5
    scenarios = _scenarios(items)
    scenarios = replace(scenarios, demand=np.full((8, 1), 5, dtype=np.float32))
    with patch(
        "optivoyage.optimize.milp.milp",
        return_value=OptimizeResult(
            status=status,
            x=None,
            message="No incumbent",
        ),
    ):
        actual = solve_portfolio(items, scenarios, 100)
    assert actual.solver_status == status
    assert actual.fallback
    assert actual.feasible
    assert actual.gap is None
    assert actual.objective == pytest.approx(_objective(items, actual.quantities, scenarios, 0.5))
    assert "greedy fallback" in actual.message
    assert "greedy fallback" in caplog.text
    assert actual.quantities[0] == 5


def test_solver_exception_and_substandard_incumbent_fall_back() -> None:
    items = _items(3)
    scenarios = _scenarios(items)
    with patch("optivoyage.optimize.milp.milp", side_effect=RuntimeError("Unavailable")):
        actual = solve_portfolio(items, scenarios, 100)
    assert actual.solver_status == 4
    assert actual.fallback
    assert "Unavailable" in actual.message
    # An invalid integer incumbent cannot become a purported feasible allocation.
    with patch(
        "optivoyage.optimize.milp.milp",
        return_value=OptimizeResult(
            status=1,
            x=np.full(3, 0.4),
            message="Invalid incumbent",
        ),
    ):
        actual = solve_portfolio(items, scenarios, 100)
    assert actual.fallback
    assert "invalid integer incumbent" in actual.message


def test_minimal_economics_fallback_needs_no_forecast_columns() -> None:
    items = _items(5).drop(columns=QUANTILE_COLUMNS)
    scenarios = _scenarios(items)
    with patch("optivoyage.optimize.milp.milp", side_effect=OSError("Unavailable")):
        actual = solve_portfolio(items, scenarios, 100)
    assert actual.feasible
    assert actual.fallback


@pytest.mark.parametrize("risk_aversion", [0.0, 0.5])
def test_supplied_incumbent_is_a_floor_and_survives_solver_failure(risk_aversion: float) -> None:
    items = _items(3)
    scenarios = _scenarios(items)
    optimum = solve_portfolio(items, scenarios, 100, risk_aversion, gap=0)
    assert optimum.solver_status == 0
    incumbent = optimum.quantities.copy()
    result = solve_portfolio(items, scenarios, 100, risk_aversion, incumbent_quantities=incumbent)
    assert result.solver_status == 0
    assert not result.fallback
    assert result.objective >= optimum.objective - 1e-7
    assert result.model_size.constraints == optimum.model_size.constraints + 1
    for outcome in (
        OptimizeResult(status=1, x=None, message="No incumbent"),
        OptimizeResult(
            status=0, x=np.zeros(result.model_size.variables), message="Worse incumbent"
        ),
    ):
        with patch("optivoyage.optimize.milp.milp", return_value=outcome):
            fallback = solve_portfolio(
                items, scenarios, 100, risk_aversion, incumbent_quantities=incumbent
            )
        assert fallback.fallback
        assert fallback.feasible
        assert fallback.gap is None
        assert fallback.objective == pytest.approx(optimum.objective)
        np.testing.assert_array_equal(fallback.quantities, incumbent)
    np.testing.assert_array_equal(incumbent, optimum.quantities)


@pytest.mark.parametrize(
    "quantities",
    [np.array([1]), np.array([-1, 0, 0]), np.array([0.0, 0.0, 0.0]), np.array([100, 0, 0])],
)
def test_invalid_supplied_incumbent_is_rejected(quantities: NDArray[np.int64]) -> None:
    items = _items(3)
    with pytest.raises(ValueError, match="incumbent_quantities"):
        solve_portfolio(items, _scenarios(items), 100, incumbent_quantities=quantities)


@pytest.mark.parametrize("risk_aversion", [0.0, 0.5])
@pytest.mark.parametrize("alpha", [0.8, 0.95])
@pytest.mark.parametrize("retained", [False, True])
@pytest.mark.parametrize("loss_cap", [None, 20.0])
def test_fixed_purchases_and_reference_floor_match_exhaustive_portfolios(
    risk_aversion: float, alpha: float, retained: bool, loss_cap: float | None
) -> None:
    items = _items(14)
    items["min_units"], items["lot_size"], items["available_units"] = 0, 1, 5
    training, reference = _scenarios(items, 715), _scenarios(items, 716, count=32)
    if retained:
        retention = (
            np.random.default_rng(717).uniform(0, 1, reference.demand.shape).astype(np.float32)
        )
        retention[0] = 0
        reference = replace(reference, sales_retention=retention)
    incumbent = np.array([2, 1, 3], dtype=np.int64)
    increase = np.maximum(items["unit_cost"].to_numpy() - items["salvage_value"].to_numpy(), 0)
    decrease = np.maximum(items["selling_price"].to_numpy() - items["unit_cost"].to_numpy(), 0)

    def loss(q: NDArray[np.int64]) -> float:
        return float(
            increase @ np.maximum(q - incumbent, 0) + decrease @ np.maximum(incumbent - q, 0)
        )

    floor = _objective(items, incumbent, reference, risk_aversion, alpha)
    feasible = [
        np.array(q, dtype=np.int64)
        for q in product(range(6), repeat=3)
        if q[1] == incumbent[1]
        and (loss_cap is None or loss(np.array(q)) <= loss_cap)
        and _feasible(items, np.array(q), 100, 1, 1)
        and _objective(items, np.array(q), training, risk_aversion, alpha)
        >= _objective(items, incumbent, training, risk_aversion, alpha) - 1e-7
        and _objective(items, np.array(q), reference, risk_aversion, alpha) >= floor - 1e-7
    ]
    best = max(_objective(items, q, training, risk_aversion, alpha) for q in feasible)
    solution = solve_portfolio(
        items,
        training,
        100,
        risk_aversion,
        alpha,
        max_destination_share=1,
        max_supplier_share=1,
        gap=0,
        incumbent_quantities=incumbent,
        free_item_ids=("item-0", "item-2"),
        reference_scenarios=reference,
        max_reallocation_loss=loss_cap,
    )
    assert solution.solver_status == 0
    assert not solution.fallback
    assert solution.feasible
    assert solution.quantities[1] == incumbent[1]
    assert solution.objective == pytest.approx(best, abs=1e-7)
    assert _objective(items, solution.quantities, reference, risk_aversion, alpha) >= floor - 1e-7
    assert loss_cap is None or loss(solution.quantities) <= loss_cap + 1e-7
    with patch("optivoyage.optimize.milp.milp", side_effect=RuntimeError("Unavailable")):
        fallback = solve_portfolio(
            items,
            training,
            100,
            risk_aversion,
            alpha,
            max_destination_share=1,
            max_supplier_share=1,
            incumbent_quantities=incumbent,
            reference_scenarios=reference,
            max_reallocation_loss=loss_cap,
        )
    assert fallback.fallback
    assert fallback.feasible
    assert _objective(items, fallback.quantities, reference, risk_aversion, alpha) >= floor - 1e-7
    assert loss_cap is None or loss(fallback.quantities) <= loss_cap + 1e-7


def test_reference_and_active_rows_require_a_valid_incumbent() -> None:
    items = _items(3)
    scenarios = _scenarios(items)
    with pytest.raises(ValueError, match="free_item_ids"):
        solve_portfolio(items, scenarios, 100, free_item_ids=("missing",))
    with pytest.raises(ValueError, match="reference_scenarios"):
        solve_portfolio(items, scenarios, 100, reference_scenarios=scenarios)
    with pytest.raises(ValueError, match="max_reallocation_loss"):
        solve_portfolio(items, scenarios, 100, max_reallocation_loss=0)


def test_scenario_columns_align_by_id_and_may_include_extra_items() -> None:
    items = _items(61, 5)
    scenarios = _scenarios(items)
    selected = items.iloc[[3, 1, 4]]
    full = solve_portfolio(selected, scenarios, 100, gap=0)
    subset = replace(
        scenarios,
        item_ids=tuple(selected["item_id"]),
        demand=scenarios.demand[:, [3, 1, 4]],
        price_multiplier=scenarios.price_multiplier[:, [3, 1, 4]],
        cost_multiplier=scenarios.cost_multiplier[:, [3, 1, 4]],
    )
    aligned = solve_portfolio(selected.reset_index(drop=True), subset, 100, gap=0)
    assert full.item_ids == tuple(selected["item_id"])
    assert full.objective == pytest.approx(aligned.objective)
    np.testing.assert_array_equal(full.quantities, aligned.quantities)


@pytest.mark.parametrize(
    "options",
    [
        {"budget": 0},
        {"budget": np.inf},
        {"risk_aversion": -1},
        {"risk_aversion": np.nan},
        {"alpha": 0},
        {"alpha": 1},
        {"max_destination_share": -0.01},
        {"max_supplier_share": np.nan},
        {"min_items": -1},
        {"min_items": True},
        {"time_limit": 0},
        {"gap": -0.1},
    ],
)
def test_invalid_solver_options(options: dict[str, object]) -> None:
    items = _items(0)
    with pytest.raises(
        ValueError, match=r"budget|risk_aversion|alpha|shares|min_items|time_limit|gap"
    ):
        solve_portfolio(items, _scenarios(items), **{"budget": 100, **options})


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("unit_cost", 0),
        ("selling_price", np.nan),
        ("salvage_value", -1),
        ("lot_size", 0),
        ("lot_size", 1.5),
        ("min_units", -1),
        ("available_units", np.inf),
    ],
)
def test_invalid_item_economics(column: str, value: float) -> None:
    items = _items(0)
    items[column] = items[column].astype(float)
    items.loc[0, column] = value
    with pytest.raises(ValueError, match=r"nonmissing|positive|nonnegative|finite|int64"):
        solve_portfolio(items, _scenarios(items), 100)


def test_empty_candidate_set() -> None:
    items = _items(1).iloc[:0]
    result = solve_portfolio(items, _scenarios(items), 100)
    assert result.feasible
    assert result.objective == 0
    assert result.spend == 0
    assert result.quantities.size == 0


@pytest.mark.slow
def test_milp_small_preset_performance(
    small_twin: TwinOutput,
    tmp_path: Path,
    record_property: Callable[[str, object], None],
) -> None:
    from optivoyage.pipeline.planning import PlanningContext

    write_dataset(small_twin, tmp_path)
    context = PlanningContext.build(DatasetStore.open(tmp_path, "small"), forecaster="baseline")
    selected = screen(
        score_items(context.items, distributions=context.distributions, reasons=context.reasons)
    )
    items = context.items.set_index("item_id").loc[selected].reset_index()
    items["region"] = items["destination_id"].map(
        small_twin.catalog.destinations.set_index("destination_id")["region"]
    )
    assert len(items) == 300
    marginals = QuantileMarginals.from_quantiles(
        tuple(selected), values=items[QUANTILE_COLUMNS].to_numpy()
    )
    scenarios = generate(
        marginals,
        items,
        FactorLoadings.default(),
        n_scenarios=256,
        seed=714,
        fx=small_twin.observed["fx_rates"],
        as_of=pd.Timestamp(small_twin.catalog.config.as_of),
    )
    started = perf_counter()
    result = solve_portfolio(items, scenarios, 5_000_000, time_limit=55)
    seconds = perf_counter() - started
    record_property("solve_seconds", result.solve_seconds)
    record_property("wall_seconds", seconds)
    record_property("model_size", str(asdict(result.model_size)))
    record_property("solver_status", result.solver_status)
    record_property("gap", result.gap)
    record_property("fallback", result.fallback)
    assert seconds < 60, f"Sparse solve took {seconds:.3f}s: {result}"
    assert result.model_size.items == 300
    assert result.model_size.scenarios == 256
    assert result.model_size.variables < 77_657
    assert (
        result.model_size.variables
        <= 2 * 300 + int((items["available_units"] // items["lot_size"]).sum()) + 1 + 256
    )
    assert result.feasible
    assert _feasible(items, result.quantities, 5_000_000, 0.25, 0.2)
