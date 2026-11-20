"""Portfolio accounting, horizon coverage, budgets and filters on a tiny dataset."""

from datetime import date
from pathlib import Path

import numpy as np
import pytest

from optivoyage.data.store import DatasetStore, write_dataset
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
