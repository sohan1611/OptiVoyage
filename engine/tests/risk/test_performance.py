"""End-to-end risk throughput on purchased lines from the small-preset fast plan."""

from collections.abc import Callable
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
import pytest

from optivoyage.data.store import DatasetStore, write_dataset
from optivoyage.demand.baseline import QUANTILE_COLUMNS
from optivoyage.pipeline.planning import PlanningContext, PlanParameters
from optivoyage.risk import ScenarioInputs, list_stress_tests, simulate_plan
from optivoyage.scenarios import FactorLoadings, QuantileMarginals, estimate_cancellation_rates
from optivoyage.twin.simulator import TwinOutput


@pytest.mark.slow
def test_risk_small_fast_plan_performance(
    small_twin: TwinOutput,
    tmp_path: Path,
    record_property: Callable[[str, object], None],
) -> None:
    write_dataset(small_twin, tmp_path)
    store = DatasetStore.open(tmp_path, "small")
    context = PlanningContext.build(store, forecaster="baseline")
    plan = context.make_plan(PlanParameters(50_000_000))
    quantities_by_id = {line.line_id: line.quantity for line in plan.lines}
    items = context.items.loc[context.items["item_id"].isin(quantities_by_id)].copy()
    metadata = store.table("destinations")[["destination_id", "region", "dest_type"]]
    items = items.merge(metadata, on="destination_id", validate="many_to_one")
    quantities = items["item_id"].map(quantities_by_id).to_numpy(np.int64)
    assert len(items) >= 100
    marginals = QuantileMarginals.from_quantiles(
        tuple(items["item_id"]), values=items[QUANTILE_COLUMNS].to_numpy(float)
    )
    as_of = pd.Timestamp(store.config.as_of)
    catalog = store.table("products").merge(
        metadata[["destination_id", "dest_type"]], on="destination_id", validate="many_to_one"
    )
    rates = estimate_cancellation_rates(
        store.table("bookings"), store.table("cancellations"), catalog, as_of=as_of
    )
    inputs = ScenarioInputs(
        marginals,
        items,
        FactorLoadings.default(),
        cancellation_rates=rates,
        fx=store.table("fx_rates"),
        as_of=as_of,
        calendar_events=store.table("calendar_events"),
    )
    started = perf_counter()
    report = simulate_plan(items, quantities, inputs, seed=202701)
    baseline_seconds = perf_counter() - started
    started = perf_counter()
    stressed = simulate_plan(items, quantities, inputs, seed=202701, stresses=list_stress_tests())
    stress_seconds = perf_counter() - started
    assert report.expected_profit == stressed.expected_profit
    assert len(stressed.stress_results) == 6
    assert report.n_scenarios == 10_000
    record_property("risk_lines", len(items))
    record_property("risk_baseline_seconds", baseline_seconds)
    record_property("risk_all_stresses_seconds", stress_seconds)
    print(
        f"risk performance: lines={len(items)}, scenarios=10000, baseline={baseline_seconds:.6f}s, all stresses={stress_seconds:.6f}s"
    )
    assert baseline_seconds < 2.0
    assert stress_seconds < 6.0
