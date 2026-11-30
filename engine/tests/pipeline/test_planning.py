"""Portfolio accounting, horizon coverage, budgets and filters on a tiny dataset."""

from dataclasses import asdict, replace
from datetime import date
from pathlib import Path
from typing import Any
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

from optivoyage.data import ensure_dataset
from optivoyage.data.store import DatasetStore, write_dataset
from optivoyage.demand.baseline import QUANTILE_COLUMNS
from optivoyage.demand.explain import explain_predictions
from optivoyage.demand.lgbm import LightGBMQuantileForecaster
from optivoyage.demand.remaining import estimate_remaining, net_on_books
from optivoyage.domain.time import week_start
from optivoyage.opportunity.scorer import score_items
from optivoyage.ops import AdvanceRequest, OpsSession, SimSessionRequest
from optivoyage.optimize._portfolio import prepare_data, risk_objective
from optivoyage.optimize.greedy import allocate_greedy
from optivoyage.optimize.milp import PortfolioSolution
from optivoyage.pipeline import planning
from optivoyage.pipeline.planning import EmptyReason, PlanningContext, PlanParameters
from optivoyage.twin.simulator import TwinOutput


@pytest.fixture(scope="module")
def context(tmp_path_factory: pytest.TempPathFactory, tiny_twin: TwinOutput) -> PlanningContext:
    root: Path = tmp_path_factory.mktemp("planning")
    write_dataset(tiny_twin, root)
    return PlanningContext.build(DatasetStore.open(root, "tiny"))


def test_plan_accounting(context: PlanningContext) -> None:
    result = context.make_plan(PlanParameters(50_000_000))
    metrics = result.metrics
    assert metrics.lines == len(result.lines) > 0
    assert metrics.spend <= metrics.budget
    assert metrics.spend == pytest.approx(sum(line.spend for line in result.lines))
    assert metrics.expected_profit == pytest.approx(
        sum(line.expected_profit for line in result.lines)
    )
    assert metrics.units_bought == sum(line.quantity for line in result.lines)
    assert metrics.expected_units_sold == pytest.approx(
        sum(line.expected_sales for line in result.lines)
    )
    assert metrics.expected_revenue == pytest.approx(metrics.expected_profit + metrics.spend)
    assert metrics.expected_roi == pytest.approx(metrics.expected_profit / metrics.spend)
    assert metrics.budget_utilization == pytest.approx(metrics.spend / metrics.budget)
    assert metrics.expected_sell_through == pytest.approx(
        metrics.expected_units_sold / metrics.units_bought
    )
    assert metrics.expected_unsold_units == pytest.approx(
        metrics.units_bought - metrics.expected_units_sold
    )
    assert metrics.expected_unsold_cost == pytest.approx(
        sum(
            (line.unit_cost - line.salvage_value) * (line.quantity - line.expected_sales)
            for line in result.lines
        )
    )
    quantities = np.zeros(len(context.items))
    by_id = {line.line_id: line.quantity for line in result.lines}
    quantities[:] = context.items["item_id"].map(by_id).fillna(0)
    assert metrics.expected_lost_sales_units == pytest.approx(
        context.distributions.expected_shortfall(quantities).sum()
    )
    for slices in (
        result.allocation.by_destination,
        result.allocation.by_kind,
        result.allocation.by_week,
    ):
        assert sum(s.spend for s in slices) == pytest.approx(metrics.spend)
        assert sum(s.units for s in slices) == metrics.units_bought
        assert [s.spend for s in slices] == sorted([s.spend for s in slices], reverse=True)
    for line in result.lines:
        assert line.spend == pytest.approx(line.quantity * line.unit_cost)
        assert line.quantity % line.lot_size == 0
        assert 0 <= line.sell_through_probability <= 1


def test_budget_profit_and_determinism(context: PlanningContext) -> None:
    profits = [
        context.make_plan(PlanParameters(budget)).metrics.expected_profit
        for budget in (100_000, 500_000, 1_000_000, 5_000_000, 50_000_000)
    ]
    assert profits == sorted(profits)
    parameters = PlanParameters(1_000_000)
    assert context.make_plan(parameters).lines == context.make_plan(parameters).lines


@pytest.mark.parametrize("mode", ["fast", "exact"])
def test_plans_only_buy_open_offers(context: PlanningContext, mode: str) -> None:
    request = PlanParameters(50_000_000, mode=mode)
    solve = context.make_plan if mode == "fast" else context.make_exact_plan

    plan = solve(request)

    assert plan.lines
    decision = week_start(context.store.config.as_of).date()
    assert all(line.buy_by >= decision for line in plan.lines)


def test_planning_with_only_expired_quotes(tmp_path: Path, tiny_twin: TwinOutput) -> None:
    decision = week_start(tiny_twin.config.as_of)
    observed = tiny_twin.observed.copy()
    offers = observed["allotment_offers"]
    observed["allotment_offers"] = offers.loc[
        offers["offer_week"] < decision - pd.Timedelta(weeks=1)
    ]
    write_dataset(replace(tiny_twin, observed=observed), tmp_path)
    context = PlanningContext.build(DatasetStore.open(tmp_path, "tiny"), forecaster="baseline")
    fast = context.make_plan(PlanParameters(50_000_000))
    request = PlanParameters(50_000_000, mode="exact")
    exact = context.make_exact_plan(request)
    points, _ = context.frontier(request, risk_aversions=(0.5,))

    assert context.opportunities().total == 0
    for plan in (fast, exact, points[0][1]):
        assert plan.lines == ()
        assert plan.empty_reason is EmptyReason.NO_OPEN_OFFERS
    risk = context.simulate_risk(exact.lines, plan_id="empty", n_scenarios=100, seed=8)
    assert risk["expected_profit"] == 0


def test_filters_and_empty(context: PlanningContext) -> None:
    request = PlanParameters(
        50_000_000,
        destination_ids=("goa",),
        kinds=("hotel_room",),
        horizon_start=date(2026, 12, 7),
        horizon_end=date(2027, 1, 4),
    )
    result = context.make_plan(request)
    assert result.lines
    assert all(
        line.destination_id == "goa"
        and line.kind == "hotel_room"
        and request.horizon_start <= line.travel_week <= request.horizon_end
        for line in result.lines
    )
    for request in (PlanParameters(1), PlanParameters(50_000_000, destination_ids=())):
        empty = context.make_plan(request)
        assert empty.lines == ()
        assert empty.metrics.spend == empty.metrics.expected_sell_through == 0
        assert empty.metrics.expected_roi is None
        assert empty.empty_reason is not None


def test_full_horizon_uses_as_of_features(context: PlanningContext) -> None:
    frame = context.features.frame
    candidates = (
        frame.loc[~frame["is_train"]]
        .sort_values("decision_week")
        .drop_duplicates(["product_id", "stay_week"], keep="last")
    )
    assert (candidates["decision_week"] == week_start(context.store.config.as_of)).all()
    assert candidates["stay_week"].max().date() == context.store.config.horizon_end
    assert context.items["travel_week"].max().date() == context.store.config.horizon_end


def test_purchase_inputs_use_remaining_demand_and_views_keep_total(
    context: PlanningContext,
) -> None:
    items = context.items
    total = items[["product_id", "travel_week"]].merge(
        context.forecast_frame.rename(columns={"stay_week": "travel_week"}),
        on=["product_id", "travel_week"],
        validate="one_to_one",
    )
    booked = net_on_books(
        items,
        context.store.table("bookings"),
        context.store.table("cancellations"),
        as_of=pd.Timestamp(context.store.config.as_of),
    )
    assert (booked > 0).any()
    total["on_books"] = booked
    total["destination_id"] = items["destination_id"].to_numpy()
    total["kind"] = items["kind"].to_numpy()
    expected = estimate_remaining(
        total, context.pickup_profiles, as_of=pd.Timestamp(context.store.config.as_of)
    )
    np.testing.assert_allclose(items[QUANTILE_COLUMNS], expected)
    np.testing.assert_allclose(context.distributions.quantiles, expected)
    np.testing.assert_allclose(context.scenario_inputs(items).marginals.values, expected)
    for row in items.iloc[:3].itertuples(index=False):
        pricing, _ = context._pricing_inputs(str(row.product_id), row.travel_week.date())
        np.testing.assert_allclose(
            pricing.quantiles, items.loc[items["item_id"] == row.item_id, QUANTILE_COLUMNS].iloc[0]
        )
    assert context.opportunities(limit=len(items)).items == tuple(
        sorted(score_items(items), key=lambda item: (-item.score, item.item_id))
    )
    plan = context.make_plan(PlanParameters(50_000_000))
    for line in plan.lines:
        row = items.loc[items["item_id"] == line.line_id].iloc[0]
        assert (line.demand_p10, line.demand_p50, line.demand_p90) == (
            row["q10"],
            row["q50"],
            row["q90"],
        )
    # Forecast views retain all weekly demand, including bookings already served.
    product_id = str(items.iloc[0]["product_id"])
    view = context.item_forecast(product_id)
    assert view["forecast"] == context.forecast_frame.loc[
        context.forecast_frame["product_id"] == product_id
    ].sort_values("stay_week")[["stay_week", *QUANTILE_COLUMNS]].to_dict("records")


def test_heatmap_sums_all_item_forecasts_and_unconstrained_yoy(context: PlanningContext) -> None:
    heatmap = context.heatmap()
    assert context.heatmap() is heatmap
    forecast = context.forecast_frame.merge(
        context.products[["product_id", "destination_id"]], on="product_id"
    )
    history = context.history_frame.merge(
        context.products[["product_id", "destination_id"]], on="product_id"
    )
    assert sum(cell["p50"] for cell in heatmap["cells"]) == pytest.approx(forecast["q50"].sum())
    for cell in heatmap["cells"]:
        current = forecast.loc[
            (forecast["destination_id"] == cell["destination_id"])
            & (forecast["stay_week"] == pd.Timestamp(cell["week"]))
        ]
        assert cell["p50"] == pytest.approx(current["q50"].sum())
        prior = history.loc[
            (history["destination_id"] == cell["destination_id"])
            & (history["stay_week"] == pd.Timestamp(cell["week"]) - pd.Timedelta(weeks=52))
        ]
        denominator = prior["target_unconstrained"].sum()
        if prior.empty or denominator == 0:
            assert cell["yoy_lift"] is None
        else:
            assert cell["yoy_lift"] == pytest.approx(cell["p50"] / denominator - 1)


def test_item_drivers_match_requested_week_explanation(context: PlanningContext) -> None:
    assert isinstance(context.forecaster, LightGBMQuantileForecaster)
    product_id = str(context.products.iloc[0]["product_id"])
    future = context.horizon_features.loc[
        context.horizon_features["product_id"] == product_id
    ].sort_values("stay_week")
    for position in (0, 3):
        selected = future.iloc[[position]]
        week = selected.iloc[0]["stay_week"].date()
        actual = context.item_forecast(product_id, week)
        expected = explain_predictions(context.forecaster, selected).iloc[0]["drivers"]
        assert actual["driver_week"] == week
        assert actual["drivers"] == [asdict(driver) for driver in expected]
    default = context.item_forecast(product_id)
    assert default["driver_week"] == future.iloc[0]["stay_week"].date()
    available = int((context.history_frame["product_id"] == product_id).sum())
    assert len(default["history"]) == min(104, available)
    with pytest.raises(KeyError):
        context.item_forecast("unknown")
    with pytest.raises(ValueError, match="driver_week"):
        context.item_forecast(product_id, date(2000, 1, 3))


def test_heatmap_calendar_scope_and_missing_year(context: PlanningContext) -> None:
    week = context.horizon_features["stay_week"].min()
    destination = context.destinations.iloc[0]["destination_id"]
    calendar = pd.DataFrame(
        [
            {
                "event_id": "global",
                "name": "Global",
                "scope": "all",
                "scope_value": None,
                "start_date": week - pd.Timedelta(days=2),
                "end_date": week,
                "intensity": 0.5,
                "kind": "festival",
            },
            {
                "event_id": "local",
                "name": "Local",
                "scope": "destination",
                "scope_value": destination,
                "start_date": week + pd.Timedelta(days=6),
                "end_date": week + pd.Timedelta(days=8),
                "intensity": 1.5,
                "kind": "festival",
            },
            {
                "event_id": "elsewhere",
                "name": "Elsewhere",
                "scope": "destination",
                "scope_value": "unknown",
                "start_date": week,
                "end_date": week,
                "intensity": 3.0,
                "kind": "festival",
            },
        ]
    )
    changed = replace(
        context, calendar=calendar, history_frame=context.history_frame.iloc[:0], _read_cache={}
    )
    cells = changed.heatmap()["cells"]
    assert all(cell["yoy_lift"] is None for cell in cells)
    assert (
        next(
            cell
            for cell in cells
            if cell["destination_id"] == destination and cell["week"] == week.date()
        )["event"]
        == "Local"
    )
    other = next(
        cell
        for cell in cells
        if cell["destination_id"] != destination and cell["week"] == week.date()
    )
    assert other["event"] == "Global"


def test_exact_plan_respects_caps_reports_risk_and_is_deterministic(
    context: PlanningContext,
) -> None:
    request = PlanParameters(5_000_000, mode="exact", max_destination_share=0.4)
    phases: list[tuple[float, str]] = []
    result = context.make_exact_plan(request, seed=3, progress=lambda v, m: phases.append((v, m)))
    metrics = result.metrics
    assert metrics.method in {"milp_cvar", "greedy_lagrangian"}
    assert 0 < metrics.spend <= request.budget + 1e-6
    assert metrics.var_95 is not None
    assert metrics.cvar_95 is not None
    assert metrics.cvar_95 >= metrics.var_95 - 1e-6
    assert metrics.prob_loss is not None
    assert 0 <= metrics.prob_loss <= 1
    by_destination: dict[str, float] = {}
    for line in result.lines:
        by_destination[line.destination_id] = by_destination.get(line.destination_id, 0) + (
            line.spend
        )
    assert max(by_destination.values()) <= 0.4 * request.budget + 1e-6
    assert [value for value, _ in phases] == sorted(value for value, _ in phases)
    assert [message for _, message in phases][:2] == ["Building inputs", "Generating scenarios"]
    again = context.make_exact_plan(request, seed=3)
    assert [(line.line_id, line.quantity) for line in again.lines] == [
        (line.line_id, line.quantity) for line in result.lines
    ]


def test_exact_plan_cancellation_propagates_from_progress(context: PlanningContext) -> None:
    class StopError(Exception):
        pass

    def progress(value: float, message: str) -> None:
        if message == "Solving":
            raise StopError

    with pytest.raises(StopError):
        context.make_exact_plan(PlanParameters(5_000_000, mode="exact"), progress=progress)


def test_frontier_points_per_budget_and_knee(context: PlanningContext) -> None:
    points, knee = context.frontier(
        PlanParameters(5_000_000, mode="exact"),
        risk_aversions=(0, 1),
        budget_multipliers=(0.5, 1),
        seed=3,
    )
    assert [(p.budget, p.risk_aversion) for p, _ in points] == [
        (2_500_000, 0),
        (2_500_000, 1),
        (5_000_000, 0),
        (5_000_000, 1),
    ]
    assert 2 <= knee < 4  # the knee belongs to the budget nearest the base budget
    for parameters, result in points:
        assert parameters.mode == "exact"
        assert result.metrics.spend <= parameters.budget + 1e-6
        assert result.metrics.cvar_95 is not None


def test_simulate_risk_on_saved_lines(context: PlanningContext) -> None:
    plan = context.make_plan(PlanParameters(5_000_000))
    report = context.simulate_risk(plan.lines, plan_id="p1", n_scenarios=2_000, seed=9)
    assert report["plan_id"] == "p1"
    assert report["n_scenarios"] == 2_000
    histogram = report["histogram"]
    assert isinstance(histogram, list)
    assert sum(bin_["count"] for bin_ in histogram) == 2_000
    assert report == context.simulate_risk(plan.lines, plan_id="p1", n_scenarios=2_000, seed=9)
    empty = context.simulate_risk((), plan_id="empty", n_scenarios=500, seed=9)
    assert empty["expected_profit"] == 0


@pytest.fixture(scope="module", params=["baseline", "lightgbm"])
def small_baseline_context(
    tmp_path_factory: pytest.TempPathFactory, request: pytest.FixtureRequest
) -> PlanningContext:
    store = ensure_dataset("small", tmp_path_factory.mktemp("remaining-demand"))
    return PlanningContext.build(store, forecaster=request.param)


@pytest.mark.slow
@pytest.mark.parametrize("budget", [50_000_000, 500_000_000], ids=["5cr", "50cr"])
@pytest.mark.parametrize("mode", ["fast", "exact"])
def test_small_plan_matches_no_action_live_ops(
    small_baseline_context: PlanningContext, budget: float, mode: str
) -> None:
    context = small_baseline_context
    parameters = PlanParameters(budget, mode=mode)
    solutions = []
    original_solve = planning.solve_portfolio

    def recorded_solve(*args: Any, **kwargs: Any) -> PortfolioSolution:
        solution = original_solve(*args, **kwargs)
        solutions.append(solution)
        return solution

    with patch.object(planning, "solve_portfolio", side_effect=recorded_solve) as solve:
        plan = (
            context.make_plan(parameters)
            if mode == "fast"
            else context.make_exact_plan(parameters, seed=7)
        )
    if mode == "exact":
        # Capture normal termination and the actual screened model size in addition to P&L.
        assert solve.call_count == 1
        assert plan.metrics.method == "milp_cvar"
        fast = context.make_plan(replace(parameters, mode="fast"))
        assert {line.line_id for line in fast.lines} <= set(
            context._exact_items(parameters, include_fast=True)["item_id"]
        )
        assert plan.metrics.candidates_considered <= min(len(context.items), 300 + len(fast.lines))
        solution = solutions[0]
        print(
            f"solve_seconds {solution.solve_seconds:.3f}, gap {solution.gap}, model {solution.model_size}"
        )
        assert solution.solver_status == 0
        assert solution.gap is not None
        assert solution.gap <= 0.005
        assert not solution.fallback
        assert solution.solve_seconds < 30
    print(
        f"solver mode {mode}, candidates {plan.metrics.candidates_considered}, total_ms {plan.metrics.solve_ms:.1f}"
    )
    session = OpsSession(context.store, plan.lines, SimSessionRequest("static", 7))
    while session.summary().status == "running":
        session.advance(AdvanceRequest(8))
    realized = session.kpis()
    sell_through = realized.units_sold / plan.metrics.units_bought
    print(
        f"{context.model_info()['name']} {mode} ({plan.metrics.method}) budget {budget:,.0f}: spend {plan.metrics.spend:,.0f}; "
        f"sell-through expected {plan.metrics.expected_sell_through:.2%}, realized {sell_through:.2%}; "
        f"profit expected {plan.metrics.expected_profit:,.0f}, realized {realized.realized_profit:,.0f}"
    )
    assert realized.realized_profit == realized.static_plan_profit
    assert abs(sell_through - plan.metrics.expected_sell_through) <= 0.15
    assert plan.metrics.expected_profit > 0
    assert realized.realized_profit > 0
    assert realized.realized_profit == pytest.approx(plan.metrics.expected_profit, rel=0.5)


@pytest.mark.parametrize("budget", [1, 1_000_000, 50_000_000])
def test_exact_screen_retains_fast_purchases(context: PlanningContext, budget: float) -> None:
    request = PlanParameters(budget, destination_ids=("goa",), kinds=("hotel_room",))
    universe = context._filtered_items(request)
    fast = context.make_plan(request)
    selected = context._exact_items(request, include_fast=True)
    assert set(selected["item_id"]) <= set(universe["item_id"])
    assert {line.line_id for line in fast.lines} <= set(selected["item_id"])
    assert selected.index.is_monotonic_increasing
    pd.testing.assert_frame_equal(selected, context._exact_items(request, include_fast=True))


def test_screen_expands_beyond_fixed_line_cap(context: PlanningContext) -> None:
    items = pd.concat([context.items] * 10, ignore_index=True)
    items["item_id"] = [f"candidate-{i:05d}" for i in range(len(items))]
    large = replace(context, items=items)
    request = PlanParameters(1e12, max_destination_share=1, max_supplier_share=1)
    quantities = allocate_greedy(items, request.budget).quantities
    purchased = set(items.loc[quantities > 0, "item_id"])
    assert len(purchased) > 300
    selected = large._exact_items(request, include_fast=True)
    assert purchased <= set(selected["item_id"])
    assert len(selected) <= min(len(items), 300 + len(purchased))
    pd.testing.assert_frame_equal(selected, large._exact_items(request, include_fast=True))


@pytest.mark.slow
@pytest.mark.parametrize(
    "budget", [50_000_000, 200_000_000, 500_000_000], ids=["5cr", "20cr", "50cr"]
)
@pytest.mark.parametrize("risk_aversion", [0.0, 0.5])
def test_small_exact_dominates_fast(
    small_baseline_context: PlanningContext, budget: float, risk_aversion: float
) -> None:
    context = small_baseline_context
    request = PlanParameters(budget, mode="exact", risk_aversion=risk_aversion)
    fast = context.make_plan(replace(request, mode="fast"))
    solutions: list[PortfolioSolution] = []
    original = planning.solve_portfolio

    def recorded_solve(*args: Any, **kwargs: Any) -> PortfolioSolution:
        solution = original(*args, **kwargs)
        solutions.append(solution)
        return solution

    with patch.object(planning, "solve_portfolio", side_effect=recorded_solve):
        exact = context.make_exact_plan(request, seed=7)
    assert len(solutions) == 1
    solution = solutions[0]
    assert solution.solver_status == 0
    assert not solution.fallback
    assert solution.feasible
    assert solution.gap is not None
    assert solution.gap <= 0.005
    assert solution.solve_seconds < 30
    assert exact.metrics.method == "milp_cvar"
    items = context._exact_items(request, include_fast=True)
    fast_quantities = items["item_id"].map({line.line_id: line.quantity for line in fast.lines})
    fast_q = fast_quantities.fillna(0).to_numpy(dtype=np.int64)
    assert fast_q.sum() == fast.metrics.units_bought
    inputs = context.scenario_inputs(items)
    data = prepare_data(items, inputs.draw(n_scenarios=256, seed=7))
    fast_objective = risk_objective(data, fast_q, risk_aversion, request.alpha)
    assert solution.objective >= fast_objective - 1e-6
    # Compare both allocations on the common reference reporting scenarios too.
    fresh = prepare_data(items, inputs.draw(n_scenarios=10_000, seed=8))
    fast_fresh = risk_objective(fresh, fast_q, risk_aversion, request.alpha)
    exact_fresh = risk_objective(fresh, solution.quantities, risk_aversion, request.alpha)
    assert exact_fresh >= fast_fresh - 1e-6
    realized: list[float] = []
    if risk_aversion == 0:
        for plan in (fast, exact):
            session = OpsSession(context.store, plan.lines, SimSessionRequest("static", 7))
            while session.summary().status == "running":
                session.advance(AdvanceRequest(8))
            kpis = session.kpis()
            assert kpis.realized_profit == kpis.static_plan_profit
            realized.append(kpis.realized_profit)
        assert realized[1] >= 0.98 * realized[0]
    print(
        f"acceptance {context.model_info()['name']} budget_cr={budget / 1e7:g} lambda={risk_aversion:g} "
        f"objective_cr={fast_objective / 1e7:.6f}/{solution.objective / 1e7:.6f} "
        f"fresh_cr={fast_fresh / 1e7:.6f}/{exact_fresh / 1e7:.6f} "
        f"realized_cr={'/'.join(f'{v / 1e7:.6f}' for v in realized) or '-'} "
        f"seconds={solution.solve_seconds:.3f} items={len(items)}"
    )
