"""Versioned, atomic forecast model bundles scoped to a dataset directory."""

import hashlib
import json
import logging
import shutil
import tempfile
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, cast

import lightgbm as lgb
import pandas as pd

from optivoyage import __version__
from optivoyage.data.store import DatasetStore
from optivoyage.demand.baseline import QUANTILE_COLUMNS
from optivoyage.demand.conformal import ConformalCalibration
from optivoyage.demand.lgbm import ForecasterOptions, LightGBMQuantileForecaster
from optivoyage.demand.seasonality import DestinationSeasonality
from optivoyage.domain.time import week_start
from optivoyage.features.modeling import FeatureTable, build_modeling_table

if TYPE_CHECKING:
    from optivoyage.demand.backtest import BacktestReport

logger = logging.getLogger(__name__)


def model_version(store: DatasetStore, model: LightGBMQuantileForecaster) -> str:
    """Hash dataset identity, completed training cutoff, hyperparameters and engine version."""
    payload = {
        "dataset_hash": store.path.name,
        "training_cutoff": str(model.training_cutoff),
        "hyperparameters": model.hyperparameters,
        "engine_version": __version__,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:12]


def _write_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, indent=2, allow_nan=False), encoding="utf-8")


def save_model(
    store: DatasetStore,
    model: LightGBMQuantileForecaster,
    report: "BacktestReport",
) -> Path:
    """Atomically save seven text models, calibration, seasonality, metrics and PIT Parquet."""
    if len(model.models) != 7 or model.training_cutoff is None:
        raise ValueError("Only a fitted seven-quantile forecaster can be registered")
    model.version = model_version(store, model)
    model.trained_at = datetime.now(UTC).isoformat()
    model_info = {
        "name": "lightgbm_quantile_cqr",
        "version": model.version,
        "trained_at": model.trained_at,
        "training_data_end": model.training_cutoff.date().isoformat(),
        "forecast_origin": week_start(store.config.as_of).date().isoformat(),
        "dataset_revision": store.path.name,
    }
    report = replace(report, model=model_info)
    parent = store.path / "models"
    parent.mkdir(parents=True, exist_ok=True)
    target = parent / model.version
    stage = Path(tempfile.mkdtemp(prefix=f".{model.version}-", dir=parent))
    try:
        for column in QUANTILE_COLUMNS:
            model.models[column].save_model(str(stage / f"{column}.txt"))
        _write_json(
            stage / "conformal.json",
            {"adjustments": model.calibration.adjustments, "rows": model.calibration.rows},
        )
        _write_json(
            stage / "features.json",
            {
                "feature_columns": model.feature_columns,
                "categorical_columns": model.categorical_columns,
                "categorical_levels": model.categorical_levels,
            },
        )
        _write_json(stage / "seasonality.json", model.seasonality.to_dict())
        _write_json(stage / "backtest.json", report.to_dict())
        report.pit_values.to_parquet(stage / "pit.parquet", index=False)
        _write_json(
            stage / "manifest.json",
            {
                **model_info,
                "dataset_hash": store.path.name,
                "engine_version": __version__,
                "training_cutoff": str(model.training_cutoff),
                "fit_cutoff": str(model.fit_cutoff),
                "calibration_weeks": [str(w) for w in model.calibration_weeks],
                "validation_weeks": [str(w) for w in model.validation_weeks],
                "hyperparameters": model.hyperparameters,
                "seasonality_backends": model.seasonality.backends,
                "training_seconds": model.training_seconds,
                "backtest_seconds": report.seconds,
            },
        )
        if target.exists():
            # Reuse identical models, but allow an explicit hidden evaluation to
            # enrich metrics previously saved from an observed-only planning run.
            existing = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
            model.trained_at = str(existing["trained_at"])
            if report.ground_truth_wape is not None:
                enriched = replace(report, model={**model_info, "trained_at": model.trained_at})
                _write_json(stage / "backtest.json", enriched.to_dict())
                (stage / "backtest.json").replace(target / "backtest.json")
            return target
        stage.rename(target)
    finally:
        if stage.exists():
            shutil.rmtree(stage)
    return target


def load_model(store: DatasetStore, folder: Path) -> LightGBMQuantileForecaster:
    """Load portable trees only when their observed targets fit the store's weekly clock.

    The modeling table marks stay weeks through the decision Monday (inclusive) as
    observable. Fit records the latest eligible target week, including calibration.
    A bundle cannot have a training cutoff past that Monday.
    """
    required = [
        *(f"{column}.txt" for column in QUANTILE_COLUMNS),
        "manifest.json",
        "features.json",
        "conformal.json",
        "seasonality.json",
        "backtest.json",
        "pit.parquet",
    ]
    if not all((folder / name).is_file() for name in required):
        raise ValueError("Forecast model bundle is incomplete")
    metadata = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    if metadata["dataset_hash"] != store.path.name or metadata["engine_version"] != __version__:
        raise ValueError("Forecast model dataset or engine version does not match this store")
    options = cast(ForecasterOptions, metadata["hyperparameters"])
    model = LightGBMQuantileForecaster(**options)
    model.version, model.trained_at = str(metadata["version"]), str(metadata["trained_at"])
    model.training_cutoff = pd.Timestamp(metadata["training_cutoff"])
    last_observable = week_start(store.config.as_of).date()
    if pd.isna(model.training_cutoff) or model.training_cutoff.date() > last_observable:
        raise ValueError(
            f"Forecast model training cutoff {model.training_cutoff} is invalid for this dataset; "
            f"the last observable stay week is {last_observable.isoformat()}"
        )
    if model.version != model_version(store, model):
        raise ValueError("Forecast model version does not match its training configuration")
    model.fit_cutoff = pd.Timestamp(metadata["fit_cutoff"])
    model.calibration_weeks = tuple(pd.Timestamp(w) for w in metadata["calibration_weeks"])
    model.validation_weeks = tuple(pd.Timestamp(w) for w in metadata["validation_weeks"])
    model.training_seconds = float(metadata["training_seconds"])
    features = json.loads((folder / "features.json").read_text(encoding="utf-8"))
    model.feature_columns = tuple(features["feature_columns"])
    model.categorical_columns = tuple(features["categorical_columns"])
    model.categorical_levels = features["categorical_levels"]
    conformal = json.loads((folder / "conformal.json").read_text(encoding="utf-8"))
    corrections = conformal["adjustments"]
    model.calibration = ConformalCalibration(
        (float(corrections[0]), float(corrections[1]), float(corrections[2])),
        int(conformal["rows"]),
    )
    model.seasonality = DestinationSeasonality.from_dict(
        json.loads((folder / "seasonality.json").read_text(encoding="utf-8"))
    )
    model.models = {
        column: lgb.Booster(model_file=str(folder / f"{column}.txt")) for column in QUANTILE_COLUMNS
    }
    return model


def load_latest(store: DatasetStore) -> LightGBMQuantileForecaster | None:
    """Load the most recently trained valid bundle, trying older versions after corrupt entries."""
    candidates: list[tuple[str, Path]] = []
    for manifest in (store.path / "models").glob("*/manifest.json"):
        if manifest.parent.name.startswith("."):
            continue
        try:
            metadata = json.loads(manifest.read_text(encoding="utf-8"))
            candidates.append((str(metadata["trained_at"]), manifest.parent))
        except (OSError, ValueError, KeyError) as exc:
            logger.warning("Skipping unreadable forecast manifest %s: %s", manifest, exc)
    for _, folder in sorted(candidates, reverse=True):
        try:
            return load_model(store, folder)
        except Exception as exc:
            logger.warning("Skipping unusable forecast model %s: %s", folder, exc)
    return None


def train_and_save(
    store: DatasetStore,
    table: FeatureTable | None = None,
    *,
    report: "BacktestReport | None" = None,
    model_options: ForecasterOptions | None = None,
) -> LightGBMQuantileForecaster:
    """Fit the current observed target and persist its honest six-fold metrics and PIT values."""
    from optivoyage.demand.backtest import run_backtest

    features = table if table is not None else build_modeling_table(store)
    options: ForecasterOptions = model_options or {}
    if report is None:
        report = run_backtest(store, features, model_options=options)
    model = LightGBMQuantileForecaster(**options).fit(features)
    save_model(store, model, report)
    return model
