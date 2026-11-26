"""Monthly temporal isolation, shared ablation rows and deterministic scoring."""

import numpy as np
import pandas as pd
import pytest

from optivoyage.data.public.dgca_evaluate import (
    EvaluationOptions,
    calibration_split,
    festival_features,
    monthly_examples,
    monthly_index,
    rolling_evaluate,
    score,
)
from optivoyage.data.public.openflights import FEATURE_COLUMNS, RouteFeatures


def sample() -> tuple[pd.DataFrame, pd.DataFrame]:
    months = pd.date_range("2018-01-01", "2024-06-01", freq="MS")
    frame = pd.DataFrame(
        {
            "month": months,
            "series": "DELHI-MUMBAI",
            "passengers": np.rint(1000 + 100 * np.sin(np.arange(len(months)) * 2 * np.pi / 12)),
            "available_on": months + pd.offsets.MonthBegin(1) + pd.Timedelta(days=15),
        }
    )
    calendar = pd.DataFrame(
        {
            "start_date": ["2023-10-24", "2024-03-25"],
            "name": ["Dussehra", "Holi"],
            "intensity": [1.5, 1.0],
        }
    )
    return frame, calendar


def test_monthly_features_cannot_see_future_or_unpublished_versions() -> None:
    panel, calendar = sample()
    early = monthly_examples(panel, calendar)
    changed = panel.copy()
    changed.loc[changed["month"].ge("2024-01-01"), "passengers"] = 1_000_000
    late = monthly_examples(changed, calendar)
    cols = ["series", "month", "origin_month", "base", "lag0", "lag1", "seasonal_naive"]
    pd.testing.assert_frame_equal(
        early.loc[early["origin_month"].lt("2024-01-01"), cols],
        late.loc[late["origin_month"].lt("2024-01-01"), cols],
    )
    target = early.loc[early["origin_month"].eq("2023-12-01") & early["horizon"].eq(1)].iloc[0]
    assert np.isnan(target["lag0"])
    assert target["lag1_units"] == panel.loc[panel["month"].eq("2023-11-01"), "passengers"].iloc[0]
    assert early.loc[early["month"].dt.year.isin([2020, 2021]), "passengers"].isna().all()
    withheld = panel.copy()
    withheld.loc[withheld["month"].eq("2023-11-01"), "available_on"] = pd.Timestamp("2024-06-01")
    hidden = monthly_examples(withheld, calendar)
    assert hidden.loc[hidden["origin_month"].eq("2023-12-01"), "lag1_units"].isna().all()


def test_festival_features_align_target_month_only() -> None:
    _, calendar = sample()
    features = festival_features(pd.Series(pd.to_datetime(["2024-03-01", "2024-04-01"])), calendar)
    assert features["festival_holi"].tolist() == [1, 0]


def test_rolling_ablation_and_training_cutoff() -> None:
    panel, calendar = sample()
    panel = panel.loc[panel["month"].ne("2024-02-01")].copy()
    examples = monthly_examples(panel, calendar)
    options = EvaluationOptions(start="2023-12", end="2023-12", rounds=5)
    predictions, report = rolling_evaluate(examples, options)
    assert set(predictions["model"]) == {
        "lightgbm",
        "lightgbm_festivals",
        "seasonal_naive",
        "moving_average",
    }
    assert predictions.groupby("model").size().nunique() == 1
    # Future route absence must not prevent the prospective forecast being saved.
    assert predictions.groupby("model")["actual"].count().tolist() == [2, 2, 2, 2]
    assert (predictions["p10"] <= predictions["p50"]).all()
    assert (predictions["p50"] <= predictions["p90"]).all()
    origins = report["origins"]
    assert isinstance(origins, list)
    assert pd.Timestamp(origins[0]["training_max_available_on"]) <= pd.Timestamp(
        origins[0]["decision"]
    )
    assert predictions["horizon"].unique().tolist() == [1, 2, 3]
    assert pd.Timestamp(origins[0]["calibration_prefix_max_available_on"]) < pd.Timestamp(
        origins[0]["calibration_first_decision"]
    )
    for _, model in predictions.loc[predictions["model"].str.startswith("lightgbm")].groupby(
        "model"
    ):
        np.testing.assert_array_equal(model["p50"], model["raw_p50"])
    metrics = report["metrics"]["lightgbm"]
    assert "raw_interval_diagnostics" in metrics
    # The missing February observation is retained prospectively but not scored.
    assert set(metrics["interval_diagnostics"]["by_horizon"]) == {"1", "3"}


def test_calibration_split_excludes_all_horizons_and_unpublished_labels() -> None:
    panel, calendar = sample()
    examples = monthly_examples(panel, calendar)
    decision = pd.Timestamp("2023-12-31")
    training = examples.loc[examples["available_on"].le(decision)].copy()
    prefix, calibration = calibration_split(training)
    assert calibration["month"].nunique() == 6
    assert set(prefix["month"]).isdisjoint(calibration["month"])
    assert prefix["available_on"].max() < calibration["origin_month"].min()
    assert prefix["month"].max() < calibration["origin_month"].min()
    assert prefix["origin_month"].max() < calibration["origin_month"].min()


def test_evaluation_outcomes_cannot_calibrate_their_own_forecasts() -> None:
    panel, calendar = sample()
    options = EvaluationOptions(start="2023-12", end="2023-12", rounds=5)
    expected, _ = rolling_evaluate(monthly_examples(panel, calendar), options)
    panel.loc[panel["month"].ge("2024-01-01"), "passengers"] *= 100
    actual, _ = rolling_evaluate(monthly_examples(panel, calendar), options)
    pd.testing.assert_frame_equal(expected.drop(columns="actual"), actual.drop(columns="actual"))


def test_metrics_and_complete_year_index() -> None:
    values = pd.DataFrame({"actual": [10, 30], "p10": [8, 25], "p50": [8, 32], "p90": [12, 35]})
    assert score(values)["wape"] == 0.1
    assert score(values)["bias"] == 0.0
    assert score(values)["coverage_p10_p90"] == 1.0
    panel, _ = sample()
    index = monthly_index(panel)
    assert len(index) == 12
    assert index.mean() == pytest.approx(1)
    assert index.max() > index.min()


def test_openflights_opt_in_preserves_baseline_predictions_and_rows() -> None:
    panel, calendar = sample()
    recent = panel.loc[panel["month"].ge("2023-09-01")].assign(series="RECENT")
    examples = monthly_examples(pd.concat([panel, recent]), calendar)
    options = EvaluationOptions(start="2023-12", end="2023-12", rounds=5)
    route_features = RouteFeatures(
        pd.DataFrame({"series": ["DELHI-MUMBAI"], **dict.fromkeys(FEATURE_COLUMNS, 1.0)})
    )
    original, _ = rolling_evaluate(examples, options)
    paired, report = rolling_evaluate(examples, options, openflights=route_features)
    assert set(paired["model"]) == {"lightgbm", "lightgbm_openflights"}
    paired_baseline = paired.loc[paired["model"].eq("lightgbm")]
    pd.testing.assert_frame_equal(
        original.loc[original["model"].eq("lightgbm")],
        paired_baseline.drop(columns="history_count"),
    )
    keys = ["series", "origin_month", "month", "horizon", "actual", "history_count"]
    pd.testing.assert_frame_equal(
        paired_baseline[keys].reset_index(drop=True),
        paired.loc[paired["model"].eq("lightgbm_openflights"), keys].reset_index(drop=True),
    )
    metrics = report["metrics"]
    assert isinstance(metrics, dict)
    for model in ("lightgbm", "lightgbm_openflights"):
        assert metrics[model]["cold_start"]["rows"] == 3
        assert set(metrics[model]["by_horizon"]) == {"1", "2", "3"}
        assert "bias" in metrics[model]
        assert set(metrics[model]["interval_diagnostics"]["by_horizon"]) == {"1", "2", "3"}
