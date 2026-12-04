"""Fast quantile fitting, chronological splits, destination fallback and model portability."""

import importlib
import json
from itertools import pairwise
from pathlib import Path
from shutil import copytree
from types import ModuleType

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from optivoyage.data.store import DatasetStore, write_dataset
from optivoyage.demand.backtest import (
    BacktestReport,
    ForecastMetrics,
    pit_values,
    rolling_folds,
    score_predictions,
)
from optivoyage.demand.baseline import QUANTILE_COLUMNS, Forecaster
from optivoyage.demand.conformal import ConformalCalibration
from optivoyage.demand.evaluation import evaluate_forecast
from optivoyage.demand.explain import FEATURE_LABELS, explain_predictions
from optivoyage.demand.lgbm import ForecasterOptions, LightGBMQuantileForecaster
from optivoyage.demand.registry import load_latest, load_model, model_version, save_model
from optivoyage.demand.seasonality import SEASON_COLUMNS, DestinationSeasonality
from optivoyage.domain.time import week_start
from optivoyage.features.modeling import FeatureTable, build_modeling_table
from optivoyage.twin.simulator import TwinOutput

FAST_OPTIONS: ForecasterOptions = {
    "backend": "fourier",
    "n_jobs": 2,
    "num_boost_round": 40,
    "early_stopping_rounds": 10,
    "seed": 17,
}


@pytest.fixture(scope="module")
def forecast_store(tmp_path_factory: pytest.TempPathFactory, tiny_twin: TwinOutput) -> DatasetStore:
    root = tmp_path_factory.mktemp("forecast-models")
    write_dataset(tiny_twin, root)
    return DatasetStore.open(root, "tiny")


@pytest.fixture(scope="module")
def feature_table(forecast_store: DatasetStore) -> FeatureTable:
    return build_modeling_table(forecast_store)


@pytest.fixture(scope="module")
def fitted(feature_table: FeatureTable) -> LightGBMQuantileForecaster:
    return LightGBMQuantileForecaster(**FAST_OPTIONS).fit(feature_table)


def test_forecast_shape_order_determinism(
    feature_table: FeatureTable, fitted: LightGBMQuantileForecaster
) -> None:
    future = feature_table.frame.loc[~feature_table.frame["is_train"]]
    protocol: Forecaster = fitted
    predicted = protocol.predict(future)
    assert list(predicted) == ["product_id", "stay_week", "decision_lead", *QUANTILE_COLUMNS]
    assert len(predicted) == len(future) > 0
    values = predicted[QUANTILE_COLUMNS].to_numpy(float)
    assert np.isfinite(values).all()
    assert (values >= 0).all()
    assert (np.diff(values, axis=1) >= 0).all()
    again = LightGBMQuantileForecaster(**FAST_OPTIONS).fit(feature_table)
    assert_frame_equal(predicted, again.predict(future))
    assert fitted.fit_cutoff < min(fitted.validation_weeks)
    assert max(fitted.validation_weeks) < min(fitted.calibration_weeks)
    assert len(fitted.calibration_weeks) == 8
    assert fitted.seasonality.cutoff == fitted.fit_cutoff
    assert set(fitted.feature_columns) == {
        *feature_table.feature_columns,
        *SEASON_COLUMNS,
        "decision_lead",
    }
    assert not set(feature_table.target_columns) & set(fitted.feature_columns)
    assert fitted.predict(future.iloc[:0]).empty


def test_future_and_calibration_targets_do_not_fit_trees(
    feature_table: FeatureTable, fitted: LightGBMQuantileForecaster
) -> None:
    rows = feature_table.frame.copy()
    rows.loc[~rows["is_train"], "target_unconstrained"] = 1e15
    rows.loc[rows["stay_week"].isin(fitted.calibration_weeks), "target_unconstrained"] *= 3
    altered = LightGBMQuantileForecaster(**FAST_OPTIONS).fit(
        FeatureTable(rows, feature_table.feature_columns, feature_table.categorical_columns)
    )
    for column in QUANTILE_COLUMNS:
        assert fitted.models[column].model_to_string() == altered.models[column].model_to_string()
    assert fitted.calibration != altered.calibration


def test_seasonality_fallback_and_cutoff(
    feature_table: FeatureTable, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    cutoff = pd.Timestamp("2026-02-02")
    original_import = importlib.import_module

    def unavailable(name: str, package: str | None = None) -> ModuleType:
        if name == "prophet":
            raise ImportError("Prophet intentionally unavailable")
        return original_import(name, package)

    monkeypatch.setattr(importlib, "import_module", unavailable)
    automatic = DestinationSeasonality(n_jobs=2).fit(feature_table, cutoff)
    fourier = DestinationSeasonality("fourier", n_jobs=1).fit(feature_table, cutoff)
    rows = feature_table.frame.iloc[-100:]
    assert list(automatic.transform(rows)) == list(SEASON_COLUMNS)
    assert set(automatic.backends.values()) == {"fourier"}
    assert "fitting Fourier" in caplog.text
    assert_frame_equal(automatic.transform(rows), fourier.transform(rows))
    changed = feature_table.frame.copy()
    changed.loc[changed["stay_week"] > cutoff, "target_unconstrained"] = 1e12
    perturbed = DestinationSeasonality("fourier", n_jobs=1).fit(
        FeatureTable(changed, feature_table.feature_columns, feature_table.categorical_columns),
        cutoff,
    )
    assert_frame_equal(fourier.transform(rows), perturbed.transform(rows))
    assert_frame_equal(
        fourier.transform(rows), DestinationSeasonality.from_dict(fourier.to_dict()).transform(rows)
    )
    # Aggregation counts each item once, rather than once per decision lead.
    single = feature_table.frame.drop_duplicates(["product_id", "stay_week"])
    unique = DestinationSeasonality("fourier", n_jobs=1).fit(FeatureTable(single, (), ()), cutoff)
    assert_frame_equal(fourier.transform(rows), unique.transform(rows))


def test_backend_failure_falls_back(
    feature_table: FeatureTable, monkeypatch: pytest.MonkeyPatch
) -> None:
    class BrokenProphet:
        def __init__(self, **kwargs: object) -> None:
            raise OSError("Stan backend blocked")

    module = ModuleType("prophet")
    monkeypatch.setattr(module, "Prophet", BrokenProphet, raising=False)
    original_import = importlib.import_module
    monkeypatch.setattr(
        importlib,
        "import_module",
        lambda name, package=None: module if name == "prophet" else original_import(name, package),
    )
    model = DestinationSeasonality("prophet", n_jobs=1).fit(
        feature_table, pd.Timestamp("2026-02-02")
    )
    assert set(model.backends.values()) == {"fourier"}


def test_forecast_folds_are_point_in_time(
    feature_table: FeatureTable, forecast_store: DatasetStore
) -> None:
    folds = rolling_folds(feature_table, week_start(forecast_store.config.as_of))
    assert len(folds) == 6
    assert folds[-1].origin == week_start(forecast_store.config.as_of) - pd.Timedelta(weeks=4)
    for fold in folds:
        assert fold.train["stay_week"].max() <= fold.origin
        assert (fold.test["decision_week"] <= fold.origin).all()
        assert (fold.test["stay_week"] > fold.origin).all()
        assert set(fold.test["decision_lead"]) == {4, 8, 12}
        assert fold.test["target_unconstrained"].notna().all()
    assert all(
        right.origin - left.origin == pd.Timedelta(weeks=8) for left, right in pairwise(folds)
    )


def _report(feature_table: FeatureTable, fitted: LightGBMQuantileForecaster) -> BacktestReport:
    test = (
        feature_table.frame.loc[feature_table.frame["is_train"]]
        .tail(45)
        .reset_index(drop=True)
        .copy()
    )
    test[QUANTILE_COLUMNS] = fitted.predict(test)[QUANTILE_COLUMNS]
    test["origin"] = test["decision_week"]
    metrics: ForecastMetrics = score_predictions(test)
    return BacktestReport(
        {"name": "lightgbm_quantile_cqr", "version": "test", "trained_at": "2026-01-01T00:00:00Z"},
        metrics,
        {"seasonal_naive": metrics, "moving_average": metrics},
        (),
        0.0,
        pit_values(test),
        test,
    )


def test_registry_roundtrip_and_hidden_evaluation(
    forecast_store: DatasetStore, feature_table: FeatureTable, fitted: LightGBMQuantileForecaster
) -> None:
    from optivoyage.data.store import HiddenDataError

    assert load_latest(forecast_store) is None
    report = _report(feature_table, fitted)
    with pytest.raises(HiddenDataError):
        evaluate_forecast(forecast_store, report)
    save_model(forecast_store, fitted, report)
    hidden = DatasetStore.open(forecast_store.path.parent.parent, "tiny", allow_hidden=True)
    report = evaluate_forecast(hidden, report)
    assert report.ground_truth_wape is not None
    assert report.ground_truth_wape >= 0
    path = save_model(forecast_store, fitted, report)
    assert path.name == model_version(forecast_store, fitted)
    loaded = load_latest(forecast_store)
    assert loaded is not None
    assert_frame_equal(
        fitted.predict(feature_table.frame.tail(100)), loaded.predict(feature_table.frame.tail(100))
    )
    assert loaded.calibration == fitted.calibration
    assert len(list(path.glob("q*.txt"))) == 7
    stored = json.loads((path / "backtest.json").read_text(encoding="utf-8"))
    assert stored["model"]["version"] == loaded.version
    assert stored["unconstraining_recovery"] is not None
    assert stored["ground_truth_wape"] == report.ground_truth_wape
    assert_frame_equal(pd.read_parquet(path / "pit.parquet"), report.pit_values)


def test_forecast_shap_drivers(
    feature_table: FeatureTable, fitted: LightGBMQuantileForecaster
) -> None:
    import shap

    rows = feature_table.frame.tail(3)
    explained = explain_predictions(fitted, rows)
    raw = np.asarray(
        shap.TreeExplainer(fitted.models["q50"]).shap_values(fitted.feature_matrix(rows))
    )
    median = fitted.predict(rows)["q50"].to_numpy(float)
    for index, drivers in enumerate(explained["drivers"]):
        assert len(drivers) == 5
        assert [abs(d.contribution) for d in drivers] == sorted(
            [abs(d.contribution) for d in drivers], reverse=True
        )
        for driver in drivers:
            column = fitted.feature_columns.index(driver.feature)
            assert driver.contribution == pytest.approx(raw[index, column] * median[index])
            assert driver.label == FEATURE_LABELS[driver.feature]


def test_forecast_cqr_heteroscedastic_coverage() -> None:
    rng = np.random.default_rng(29)
    x = rng.uniform(0, 1, 30000)
    mean, sigma = 5 + x, 0.1 + 0.9 * x
    target = mean + sigma * rng.normal(size=len(x))
    # Intervals are deliberately too narrow for the varying conditional variance.
    predicted = mean[:, None] + sigma[:, None] * np.array([-0.6, -0.4, -0.2, 0, 0.2, 0.4, 0.6])
    calibration = ConformalCalibration.fit(predicted[:15000], target[:15000])
    calibrated = calibration.apply(predicted[15000:])
    raw_coverage = (
        (target[15000:] >= predicted[15000:, 1]) & (target[15000:] <= predicted[15000:, 5])
    ).mean()
    coverage = ((target[15000:] >= calibrated[:, 1]) & (target[15000:] <= calibrated[:, 5])).mean()
    assert raw_coverage < 0.5
    assert 0.76 <= coverage <= 0.84
    np.testing.assert_array_equal(calibrated[:, 3], predicted[15000:, 3])


def test_forecast_cqr_signed_order_statistic() -> None:
    target = np.arange(1, 11, dtype=float)
    quantiles = target[:, None] + np.array([-10, -8, -4, 0, 4, 8, 10])
    calibration = ConformalCalibration.fit(quantiles, target)
    assert calibration.adjustments == (-10, -8, -4)
    corrected = calibration.apply(quantiles)
    np.testing.assert_allclose(corrected, np.repeat(target[:, None], 7, axis=1))
    with pytest.raises(ValueError, match="nonempty"):
        ConformalCalibration.fit(np.empty((0, 7)), np.array([]))


def test_registry_rejects_future_training_cutoff(
    forecast_store: DatasetStore,
    feature_table: FeatureTable,
    fitted: LightGBMQuantileForecaster,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    path = save_model(forecast_store, fitted, _report(feature_table, fitted))
    copy = tmp_path / "datasets" / forecast_store.path.name
    copytree(forecast_store.path, copy)
    store = DatasetStore.open(tmp_path, forecast_store.path.name)
    valid = copy / "models" / path.name
    tampered = valid.with_name("future-cutoff")
    copytree(valid, tampered)
    manifest = tampered / "manifest.json"
    data = json.loads(manifest.read_text(encoding="utf-8"))
    decision_week = week_start(store.config.as_of)
    assert pd.Timestamp(data["training_cutoff"]) == decision_week
    data.update(
        training_cutoff=str(decision_week + pd.Timedelta(weeks=1)),
        trained_at="2099-01-01T00:00:00+00:00",
    )
    manifest.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="last observable stay week"):
        load_model(store, tampered)
    latest = load_latest(store)
    assert latest is not None
    assert latest.version == path.name
    assert "Skipping unusable forecast model" in caplog.text
    assert "last observable stay week" in caplog.text
