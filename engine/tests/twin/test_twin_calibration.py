"""End-to-end fixed-seed calibration of forecasts, supplier timing and price decisions."""

from collections import Counter
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from optivoyage.data.store import DatasetStore, write_dataset
from optivoyage.demand.backtest import run_backtest
from optivoyage.demand.registry import train_and_save
from optivoyage.features.modeling import build_modeling_table
from optivoyage.pipeline.planning import PlanningContext, PlanParameters
from optivoyage.twin import TwinOutput

pytestmark = pytest.mark.slow


def test_twin_calibration(
    small_twin: TwinOutput,
    tmp_path: Path,
    record_property: Callable[[str, object], None],
) -> None:
    """Score every observable small-preset horizon candidate at seed 7, without sampling."""
    assert small_twin.config.seed == 7
    write_dataset(small_twin, tmp_path)
    store = DatasetStore.open(tmp_path, "small")
    features = build_modeling_table(store)
    report = run_backtest(store, features, model_options={"backend": "fourier", "n_jobs": 4})
    train_and_save(
        store, features, report=report, model_options={"backend": "fourier", "n_jobs": 4}
    )
    context = PlanningContext.build(store, forecaster="lightgbm")
    assert not context.items.empty
    assert not context.items.duplicated(["product_id", "travel_week"]).any()
    decisions: Counter[str] = Counter()
    upper_count = 0
    for item in context.items.itertuples(index=False):
        week = item.travel_week.date()
        timing = context.timing_analysis(item.product_id, week)
        decisions[str(timing["recommendation"])] += 1
        curve = context.pricing_curve(item.product_id, week)
        upper_count += bool(
            np.isclose(float(curve["optimal_price"]), 1.4 * float(curve["market_rate"]), rtol=1e-6)
        )
    count = len(context.items)
    wait_share = decisions["wait"] / count
    upper_share = upper_count / count
    demand_to_offer = float((context.items["q50"] / context.items["available_units"]).median())
    roi = context.make_plan(PlanParameters(budget=50_000_000, mode="fast")).metrics.expected_roi

    keys = ["product_id", "stay_week"]
    quotes = pd.concat(
        [small_twin.observed["rate_quotes"], small_twin.hidden["future_rate_quotes"]],
        ignore_index=True,
    )
    quotes["lead"] = (quotes["stay_week"] - quotes["quote_week"]).dt.days // 7
    paired = quotes.loc[quotes["lead"].isin([0, 8])].pivot(
        index=keys, columns="lead", values="market_rate"
    )
    truth = small_twin.hidden["ground_truth_demand"].set_index(keys).reindex(paired.index)
    falling = paired[0] < paired[8]
    # Within-product medians prevent cheap, small flight blocks from defining softness.
    median = truth.groupby(level="product_id")["expected_demand"].transform("median")
    soft = truth["expected_demand"] < median
    measurements = {
        "horizon_items": count,
        "wait_share": wait_share,
        "pricing_upper_bound_share": upper_share,
        "p50_to_offer_availability_median": demand_to_offer,
        "final_rate_below_8_week_share": float(falling.mean()),
        "falling_rate_soft_share": float(falling[soft].mean()),
        "falling_rate_firm_share": float(falling[~soft].mean()),
        "fast_plan_expected_roi": roi,
        "lightgbm_wape": report.wape,
        "seasonal_naive_wape": report.baselines["seasonal_naive"].wape,
        "coverage_p10_p90": report.coverage_p10_p90,
        "mean_last_minute_premium": small_twin.summary()["mean_last_minute_premium"],
    }
    for name, value in measurements.items():
        record_property(name, value)
    print(measurements)
    assert set(decisions) == {"buy_now", "wait"}
    # Re-measured because DGCA calibration reshapes domestic-flight pickup at seed 7.
    # Wait 10.81%, price ceilings 67.03%, remaining p50/offer 0.4473, fast ROI 11.60%.
    # Final rate below the eight-week quote: 38.09% overall, 70.91% soft, 5.26% firm.
    # Last-minute premium 5.13%, WAPE 10.36% vs naive 39.47%, coverage 77.97%.
    assert 0.10 <= wait_share <= 0.15
    assert 0.60 <= upper_share <= 0.80
    assert 0.40 <= demand_to_offer <= 0.55
    assert 0.30 <= falling.mean() <= 0.45
    assert falling[soft].mean() > falling[~soft].mean()
    assert 0.10 <= roi <= 0.15
    assert 0 <= measurements["mean_last_minute_premium"] <= 0.10
    assert report.wape <= 0.6 * report.baselines["seasonal_naive"].wape
    assert 0.70 <= report.coverage_p10_p90 <= 0.90
