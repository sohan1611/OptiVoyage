"""Portfolio accounting, horizon coverage, budgets and filters on a tiny dataset."""

from dataclasses import asdict, replace
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from optivoyage.data.store import DatasetStore, write_dataset
from optivoyage.demand.explain import explain_predictions
from optivoyage.demand.lgbm import LightGBMQuantileForecaster
from optivoyage.domain.time import week_start
from optivoyage.pipeline.planning import PlanningContext, PlanParameters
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
        assert (
            empty.metrics.spend
            == empty.metrics.expected_roi
            == empty.metrics.expected_sell_through
            == 0
        )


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
