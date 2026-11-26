"""Forecast fold scoring, observable-target isolation and planning/CLI integration."""

import json
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
import pytest
import yaml
from pandas.testing import assert_frame_equal
from typer.testing import CliRunner

from optivoyage.cli import app
from optivoyage.config import load_preset
from optivoyage.data.store import DatasetStore, ensure_dataset, write_dataset
from optivoyage.demand.backtest import (
    BacktestReport,
    _origin_targets,
    pit_values,
    run_backtest,
    score_predictions,
)
from optivoyage.demand.baseline import QUANTILE_COLUMNS, SeasonalNaiveForecaster
from optivoyage.demand.evaluation import evaluate_forecast
from optivoyage.demand.lgbm import ForecasterOptions, LightGBMQuantileForecaster
from optivoyage.demand.registry import load_latest, save_model
from optivoyage.features.modeling import FeatureTable, build_modeling_table
from optivoyage.pipeline import planning
from optivoyage.twin.simulator import EVENT_WEEKS, TwinOutput


@pytest.fixture(scope="module")
def backtest_store(tmp_path_factory: pytest.TempPathFactory, tiny_twin: TwinOutput) -> DatasetStore:
    root = tmp_path_factory.mktemp("forecast-backtest")
    write_dataset(tiny_twin, root)
    return DatasetStore.open(root, "tiny")


@pytest.fixture(scope="module")
def backtest_report(backtest_store: DatasetStore) -> BacktestReport:
    return run_backtest(
        backtest_store,
        model_options={
            "backend": "fourier",
            "n_jobs": 2,
            "num_boost_round": 15,
            "early_stopping_rounds": 5,
        },
    )


def test_forecast_backtest_report(
    backtest_store: DatasetStore, backtest_report: BacktestReport
) -> None:
    report = backtest_report
    assert len(report.folds) == 6
    for fold in report.folds:
        assert pd.Timestamp(fold["max_training_stay_week"]) <= pd.Timestamp(fold["origin"])
        assert pd.Timestamp(fold["max_test_decision_week"]) <= pd.Timestamp(fold["origin"])
        assert pd.Timestamp(fold["min_test_stay_week"]) > pd.Timestamp(fold["origin"])
    assert len(report.pit_values) == report.metrics.rows == len(report.predictions)
    assert report.pit_values["pit"].between(0, 1).all()
    assert len(report.metrics.calibration) == 7
    assert len(report.metrics.by_lead) == 3
    assert set(report.baselines) == {"seasonal_naive", "moving_average"}
    assert all(value.rows == report.metrics.rows for value in report.baselines.values())
    hidden = replace(backtest_store, allow_hidden=True)
    evaluated = evaluate_forecast(hidden, report)
    payload = evaluated.to_dict()
    contract_path = Path(__file__).resolve().parents[3] / "docs" / "api" / "openapi-v1.yaml"
    schema = yaml.safe_load(contract_path.read_text(encoding="utf-8"))["components"]["schemas"]
    assert set(schema["ModelMetrics"]["required"]) <= payload.keys()
    for name, definition in schema["ModelMetrics"]["properties"].items():
        if definition.get("type") == "number":
            assert isinstance(payload[name], float)
            assert np.isfinite(payload[name])
    json.dumps(payload, allow_nan=False)
    diagnostics = payload["interval_diagnostics"]
    assert diagnostics["coverage_p10_p90"] == pytest.approx(report.coverage_p10_p90)
    assert set(diagnostics["by_horizon"]) == {"4", "8", "12"}
    assert diagnostics["mean_interval_width"] > 0
    assert all(
        fold["calibration_rows"] >= fold["calibration_unique_targets"] for fold in report.folds
    )


def test_forecast_origin_target_reconstruction_ignores_later_facts(
    backtest_store: DatasetStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    origin = pd.Timestamp("2026-02-02")
    expected = _origin_targets(backtest_store, origin)
    original = DatasetStore.table

    def changed(self: DatasetStore, name: str) -> pd.DataFrame:
        frame = original(self, name)
        if name in EVENT_WEEKS:
            later = frame[EVENT_WEEKS[name]] > origin
            if "units" in frame:
                frame.loc[later, "units"] *= 100
            if "searches" in frame:
                frame.loc[later, "searches"] *= 100
        return frame

    monkeypatch.setattr(DatasetStore, "table", changed)
    assert_frame_equal(expected, _origin_targets(backtest_store, origin))


def test_forecast_scoring_and_pit_hand_values() -> None:
    frame = pd.DataFrame(
        {
            "origin": pd.to_datetime(["2026-01-05"] * 2),
            "product_id": ["a", "b"],
            "stay_week": pd.to_datetime(["2026-02-02"] * 2),
            "decision_lead": [4, 8],
            "attr_destination_id": ["goa", "goa"],
            "attr_dest_type": ["beach", "beach"],
            "target_unconstrained": [40.0, 50.0],
        }
    )
    frame[QUANTILE_COLUMNS] = np.array([[5, 10, 25, 50, 75, 90, 95]] * 2)
    metrics = score_predictions(frame)
    assert metrics.wape == pytest.approx(10 / 90)
    assert metrics.bias == pytest.approx(10 / 90)
    assert metrics.coverage_p10_p90 == 1
    np.testing.assert_allclose(pit_values(frame)["pit"], [0.4, 0.5])
    assert metrics.calibration[3].empirical == 1


def test_forecast_planning_load_and_failure(
    backtest_store: DatasetStore,
    backtest_report: BacktestReport,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    features = build_modeling_table(backtest_store)
    model = LightGBMQuantileForecaster(
        backend="fourier", n_jobs=2, num_boost_round=15, early_stopping_rounds=5
    ).fit(features)
    save_model(backtest_store, model, backtest_report)

    def forbidden(store: DatasetStore) -> LightGBMQuantileForecaster:
        raise AssertionError("Existing model should be reused")

    monkeypatch.setattr(planning, "train_and_save", forbidden)
    context = planning.PlanningContext.build(backtest_store)
    assert isinstance(context.forecaster, LightGBMQuantileForecaster)
    assert context.forecaster.version == model.version
    assert (
        context.items["decision_lead"]
        == (context.items["travel_week"] - pd.Timestamp(backtest_store.config.as_of)).dt.days // 7
        + 1
    ).all()
    monkeypatch.setattr(planning, "load_latest", lambda store: None)

    def broken(store: DatasetStore) -> LightGBMQuantileForecaster:
        raise OSError("Training backend blocked")

    monkeypatch.setattr(planning, "train_and_save", broken)
    fallback = planning.PlanningContext.build(backtest_store)
    assert isinstance(fallback.forecaster, SeasonalNaiveForecaster)
    assert "using seasonal naive" in caplog.text
    with pytest.raises(OSError, match="Training backend blocked"):
        planning.PlanningContext.build(backtest_store, forecaster="lightgbm")


def test_forecast_cli_root_options(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from optivoyage import cli

    calls: list[tuple[str, Path, str, int]] = []
    monkeypatch.setattr(
        cli,
        "_forecast_run",
        lambda preset, root, backend, n_jobs: calls.append((preset, root, backend, n_jobs)),
    )
    for command in ("train", "backtest"):
        result = CliRunner().invoke(
            app, ["forecast", command, "--preset", "tiny", "--root", str(tmp_path)]
        )
        assert result.exit_code == 0, result.output
    assert calls == [("tiny", tmp_path, "auto", -1)] * 2
    result = CliRunner().invoke(app, ["demand", "unconstrain", "--root", str(tmp_path), "--help"])
    assert result.exit_code == 0
    assert "root" in result.output


@pytest.mark.slow
def test_forecast_small_accuracy_and_performance(
    tmp_path: Path, record_property: Callable[[str, object], None]
) -> None:
    store = ensure_dataset("small", tmp_path)
    features = build_modeling_table(store)
    started = perf_counter()
    options: ForecasterOptions = {"backend": "fourier", "n_jobs": 4}
    report = run_backtest(store, features, model_options=options)
    model = LightGBMQuantileForecaster(**options).fit(features)
    elapsed = perf_counter() - started
    record_property("small_train_backtest_seconds", elapsed)
    assert report.wape <= 0.85 * report.baselines["seasonal_naive"].wape
    assert 0.76 <= report.coverage_p10_p90 <= 0.84
    evaluated = evaluate_forecast(replace(store, allow_hidden=True), report)
    assert evaluated.ground_truth_wape is not None
    assert elapsed < 240
    save_model(store, model, evaluated)
    assert load_latest(store) is not None


@pytest.mark.slow
def test_forecast_full_training_performance(
    tmp_path: Path, record_property: Callable[[str, object], None]
) -> None:
    store = ensure_dataset(load_preset("full"), tmp_path)
    features: FeatureTable = build_modeling_table(store)
    started = perf_counter()
    model = LightGBMQuantileForecaster(backend="fourier", n_jobs=4).fit(features)
    elapsed = perf_counter() - started
    record_property("full_train_seconds", elapsed)
    assert len(model.models) == 7
    assert elapsed < 720
