"""Small-data response recovery and warm read performance measurements."""

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from time import perf_counter

import numpy as np
import pytest
from scipy.special import expit

from optivoyage.config import config_hash
from optivoyage.data.store import DatasetStore, write_dataset
from optivoyage.optimize.newsvendor import newsvendor_quantity
from optivoyage.pipeline.planning import PlanningContext
from optivoyage.pricing.response import fit_price_responses
from optivoyage.twin.simulator import TwinOutput, simulate


@pytest.fixture(scope="module")
def small_pricing_store(
    tmp_path_factory: pytest.TempPathFactory, small_twin: TwinOutput
) -> DatasetStore:
    root: Path = tmp_path_factory.mktemp("small-pricing")
    write_dataset(small_twin, root)
    return DatasetStore.open(root, "small")


@pytest.mark.slow
def test_pricing_small_elasticity_recovery(
    small_pricing_store: DatasetStore,
    small_twin: TwinOutput,
    tmp_path: Path,
    record_property: Callable[[str, object], None],
) -> None:
    models = fit_price_responses(small_pricing_store)
    hidden = replace(small_pricing_store, allow_hidden=True).hidden("product_params")
    products = small_pricing_store.table("products")
    parameters = products[["product_id", "destination_id", "kind"]].merge(hidden, on="product_id")
    coefficients = np.array(
        [models[(row.destination_id, row.kind)].b for row in parameters.itertuples()]
    )
    assert (coefficients < 0).all()
    # The simulator's scaled sigmoid is not a logit in log-relative price.
    # Compare the local effective logit slope, not its raw sigmoid coefficient.
    relative = parameters["markup"].to_numpy(dtype=np.float64) / 1.10
    hidden_b = parameters["price_elasticity"].to_numpy(dtype=np.float64)
    sigmoid = expit(hidden_b * (relative - 1))
    conversion = 2 * parameters["conv_ref"].to_numpy(dtype=np.float64) * sigmoid
    effective = hidden_b * relative * (1 - sigmoid) / (1 - conversion)
    mean_error = float(np.mean(np.abs(coefficients - effective)))
    assert mean_error < 0.65
    record_property("pricing_mean_coefficient", float(coefficients.mean()))
    record_property("pricing_effective_coefficient_mae", mean_error)
    # Standard hidden coefficients are constant, so their cross-product Pearson
    # correlation is undefined. Vary the configured slope on the same small preset.
    known = [float(hidden["price_elasticity"].mean())]
    estimated = [float(coefficients.mean())]
    for coefficient in (-2.0, -6.0):
        dynamics = small_twin.config.dynamics.model_copy(update={"price_elasticity": coefficient})
        config = small_twin.config.model_copy(update={"dynamics": dynamics})
        output = simulate(config)
        write_dataset(output, tmp_path)
        store = DatasetStore.open(tmp_path, config_hash(config), allow_hidden=True)
        fitted = fit_price_responses(store)
        assert all(model.b < 0 for model in fitted.values())
        truth = store.hidden("product_params")["price_elasticity"]
        known.append(float(truth.mean()))
        estimated.append(float(np.mean([model.b for model in fitted.values()])))
    correlation = float(np.corrcoef(known, estimated)[0, 1])
    assert correlation > 0.9
    record_property("pricing_configured_coefficient_correlation", correlation)
    print(
        f"pricing recovery: standard hidden SD={hidden_b.std():.6f}; mean b={coefficients.mean():.6f}; effective b mean={effective.mean():.6f}; MAE={mean_error:.6f}; varied-config correlation={correlation:.6f}; configured={known}; fitted={estimated}"
    )


@pytest.mark.slow
def test_pricing_small_warm_context_performance(
    small_pricing_store: DatasetStore,
    record_property: Callable[[str, object], None],
) -> None:
    context = PlanningContext.build(small_pricing_store, forecaster="baseline")
    row = context.items.iloc[0]
    product_id, week = str(row["product_id"]), row["travel_week"].date()
    for method in (context.pricing_curve, context.timing_analysis):
        payload = method(product_id, week)
        elapsed: list[float] = []
        for _ in range(20):
            started = perf_counter()
            assert method(product_id, week) is payload
            elapsed.append((perf_counter() - started) * 1_000)
        maximum = max(elapsed)
        assert maximum < 150
        record_property(f"pricing_{method.__name__}_warm_max_ms", maximum)
        print(f"pricing performance: {method.__name__} warm max={maximum:.6f} ms")


@pytest.mark.slow
def test_pricing_small_recommendation_and_capacity_audit(
    small_pricing_store: DatasetStore,
    record_property: Callable[[str, object], None],
) -> None:
    context = PlanningContext.build(small_pricing_store)
    ceilings = 0
    capped = 0
    buy_now = 0
    wait = 0
    future_changes: list[float] = []
    future_availability: list[float] = []
    future_value_ratios: list[float] = []
    capacities: list[int] = []
    demand_means: list[float] = []
    unbounded_quantities: list[float] = []
    multiweek = 0
    for row in context.items.itertuples(index=False):
        week = row.travel_week.date()
        inputs, _ = context._pricing_inputs(row.product_id, week)
        curve = context.pricing_curve(row.product_id, week)
        timing = context.timing_analysis(row.product_id, week)
        ceilings += int(np.isclose(curve["optimal_price"], 1.4 * row.market_rate, rtol=1e-7))
        unbounded = float(
            newsvendor_quantity(
                inputs.distribution, inputs.current_price, inputs.unit_cost, inputs.salvage_value
            )[0]
        )
        unbounded_quantities.append(unbounded)
        capacities.append(inputs.capacity())
        demand_means.append(float(inputs.distribution.mean()[0]))
        capped += int(unbounded > inputs.available_units)
        assert inputs.capacity() <= row.available_units
        assert inputs.capacity() % row.lot_size == 0
        # Both demand and offers are per product and travel week; catalog hotel
        # capacity is already room-nights/week. No daily/weekly conversion applies.
        assert inputs.quantiles == tuple(
            float(getattr(row, column))
            for column in ("q05", "q10", "q25", "q50", "q75", "q90", "q95")
        )
        assert inputs.available_units == row.available_units
        points = timing["points"]
        buy_now += int(timing["recommendation"] == "buy_now")
        wait += int(timing["recommendation"] == "wait")
        multiweek += int(len(points) > 1)
        for point in points[1:]:
            future_changes.append(point["expected_unit_cost"] / inputs.unit_cost - 1)
            future_availability.append(point["availability_probability"])
            if points[0]["expected_value"] > 0:
                future_value_ratios.append(point["expected_value"] / points[0]["expected_value"])
        if timing["recommendation"] == "buy_now":
            assert max(point["expected_value"] for point in points) - points[0][
                "expected_value"
            ] <= 0.01 * abs(points[0]["expected_value"])
    count = len(context.items)
    assert buy_now + wait == count
    assert multiweek > 0
    if wait == 0:
        assert future_value_ratios
        assert max(future_value_ratios) <= 1.01
    else:
        assert buy_now > 0
    statistics = {
        "items": count,
        "forecast_rows": len(context.forecast_frame),
        "buy_now_count": buy_now,
        "wait_count": wait,
        "buy_now_share": buy_now / count,
        "wait_share": wait / count,
        "multiweek_items": multiweek,
        "ceiling_count": ceilings,
        "ceiling_share": ceilings / count,
        "availability_capped_count": capped,
        "mean_capacity": float(np.mean(capacities)),
        "mean_forecast_units": float(np.mean(demand_means)),
        "mean_unbounded_newsvendor": float(np.mean(unbounded_quantities)),
        "mean_future_cost_change": float(np.mean(future_changes)),
        "minimum_future_cost_change": min(future_changes),
        "mean_future_availability": float(np.mean(future_availability)),
        "maximum_future_value_ratio": max(future_value_ratios),
    }
    for name, value in statistics.items():
        record_property(f"pricing_audit_{name}", value)
    print(f"pricing small audit ({context.model_info()['name']}): {statistics}")
