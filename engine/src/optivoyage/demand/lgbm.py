"""Global log-demand quantile trees with chronological validation and calibration."""

from time import perf_counter
from typing import Self, TypedDict

import lightgbm as lgb
import numpy as np
import pandas as pd
from joblib import Parallel, delayed, effective_n_jobs
from numpy.typing import NDArray

from optivoyage.demand.baseline import QUANTILE_COLUMNS, QUANTILES
from optivoyage.demand.conformal import ConformalCalibration
from optivoyage.demand.seasonality import SEASON_COLUMNS, Backend, DestinationSeasonality
from optivoyage.features.modeling import FeatureTable

FloatArray = NDArray[np.float64]
KEYS = ["product_id", "stay_week", "decision_lead"]
MODEL_DEFAULTS: dict[str, object] = {
    "objective": "quantile",
    "metric": "quantile",
    "num_leaves": 63,
    "learning_rate": 0.05,
    "min_data_in_leaf": 50,
    "feature_fraction": 0.8,
    "bagging_fraction": 0.8,
    "bagging_freq": 1,
    "lambda_l2": 1.0,
    "deterministic": True,
    "force_col_wise": True,
    "verbosity": -1,
}


class ForecasterOptions(TypedDict, total=False):
    """Optional reproducible model construction settings."""

    seed: int
    backend: Backend
    n_jobs: int
    num_boost_round: int
    early_stopping_rounds: int
    parameters: dict[str, object]


class LightGBMQuantileForecaster:
    """Seven demand-unit quantiles, with the last eight stay weeks reserved for CQR."""

    def __init__(
        self,
        *,
        seed: int = 7,
        backend: Backend = "auto",
        n_jobs: int = -1,
        num_boost_round: int = 1500,
        early_stopping_rounds: int = 100,
        parameters: dict[str, object] | None = None,
    ) -> None:
        self.seed = seed
        self.backend = backend
        self.n_jobs = n_jobs
        self.num_boost_round = num_boost_round
        self.early_stopping_rounds = early_stopping_rounds
        self.parameters = dict(parameters or {})
        self.models: dict[str, lgb.Booster] = {}
        self.seasonality = DestinationSeasonality(backend, n_jobs=n_jobs, seed=seed)
        self.calibration = ConformalCalibration()
        self.feature_columns: tuple[str, ...] = ()
        self.categorical_columns: tuple[str, ...] = ()
        self.categorical_levels: dict[str, list[str]] = {}
        self.training_cutoff: pd.Timestamp | None = None
        self.fit_cutoff: pd.Timestamp | None = None
        self.validation_weeks: tuple[pd.Timestamp, ...] = ()
        self.calibration_weeks: tuple[pd.Timestamp, ...] = ()
        self.training_seconds = 0.0
        self.version = "unregistered"
        self.trained_at = ""

    @property
    def hyperparameters(self) -> dict[str, object]:
        """Return reproducible training settings for the registry version hash."""
        return {
            "seed": self.seed,
            "backend": self.backend,
            "n_jobs": self.n_jobs,
            "num_boost_round": self.num_boost_round,
            "early_stopping_rounds": self.early_stopping_rounds,
            "parameters": MODEL_DEFAULTS | self.parameters,
        }

    def feature_matrix(self, frame: pd.DataFrame) -> pd.DataFrame:
        """Build an N x F matrix using fitted seasonality and training categorical levels."""
        result = frame.copy()
        result[list(SEASON_COLUMNS)] = self.seasonality.transform(frame)
        result = result[list(self.feature_columns)].copy()
        for column in self.categorical_columns:
            result[column] = pd.Categorical(
                result[column].astype(str), categories=self.categorical_levels[column]
            )
        return result.replace([np.inf, -np.inf], np.nan)

    def fit(self, table: FeatureTable) -> Self:
        """Fit log1p units; last eight weeks calibrate, prior 10% validate, earlier weeks train."""
        started = perf_counter()
        self.models = {}
        rows = table.frame.loc[
            table.frame["is_train"] & table.frame["target_unconstrained"].notna()
        ].copy()
        weeks = pd.DatetimeIndex(rows["stay_week"].unique()).sort_values()
        if len(weeks) < 20:
            raise ValueError("Quantile forecasting requires at least 20 completed stay weeks")
        if (
            not np.isfinite(rows["target_unconstrained"]).all()
            or (rows["target_unconstrained"] < 0).any()
        ):
            raise ValueError("Unconstrained demand targets must be finite and nonnegative")
        self.training_cutoff = pd.Timestamp(weeks[-1])
        self.calibration_weeks = tuple(pd.Timestamp(w) for w in weeks[-8:])
        development = weeks[:-8]
        count = max(1, int(np.ceil(len(development) * 0.1)))
        self.validation_weeks = tuple(pd.Timestamp(w) for w in development[-count:])
        self.fit_cutoff = pd.Timestamp(development[-count - 1])
        fitting = rows["stay_week"] <= self.fit_cutoff
        validation = rows["stay_week"].isin(self.validation_weeks)
        calibration = rows["stay_week"].isin(self.calibration_weeks)
        self.seasonality.fit(table, self.fit_cutoff)
        family_columns = tuple(
            c
            for c in table.feature_columns
            if c.startswith(("cal_", "hist_", "pace_", "intent_", "trend_", "price_", "attr_"))
        )
        self.feature_columns = (*family_columns, *SEASON_COLUMNS, "decision_lead")
        self.categorical_columns = tuple(
            c for c in table.categorical_columns if c in self.feature_columns
        )
        self.categorical_levels = {
            c: sorted(rows.loc[fitting, c].dropna().astype(str).unique().tolist())
            for c in self.categorical_columns
        }
        matrix = self.feature_matrix(rows)
        target = np.log1p(rows["target_unconstrained"].to_numpy(float))
        # Allocate the requested CPU budget across independent quantile fits.
        # Tiny histograms otherwise spend most of their time synchronizing many
        # native threads. Each task owns its Dataset: LightGBM mutates dataset
        # parameters during train(), so sharing one across tasks is unsafe.
        jobs = min(7, effective_n_jobs(self.n_jobs))
        params: dict[str, object] = MODEL_DEFAULTS | {
            "num_threads": max(1, effective_n_jobs(self.n_jobs) // jobs),
            "seed": self.seed,
            "feature_fraction_seed": self.seed,
            "bagging_seed": self.seed,
            "data_random_seed": self.seed,
        }
        params.update(self.parameters)

        def fit_quantile(tau: float) -> lgb.Booster:
            train = lgb.Dataset(
                matrix.loc[fitting],
                label=target[fitting],
                categorical_feature=list(self.categorical_columns),
            )
            valid = lgb.Dataset(
                matrix.loc[validation],
                label=target[validation],
                reference=train,
                categorical_feature=list(self.categorical_columns),
            )
            return lgb.train(
                params | {"alpha": float(tau)},
                train,
                num_boost_round=self.num_boost_round,
                valid_sets=[valid],
                callbacks=[lgb.early_stopping(self.early_stopping_rounds, verbose=False)],
            )

        fitted = Parallel(n_jobs=jobs, prefer="threads")(
            delayed(fit_quantile)(float(tau)) for tau in QUANTILES
        )
        self.models = dict(zip(QUANTILE_COLUMNS, fitted, strict=True))
        raw = self._predict_matrix(matrix.loc[calibration])
        self.calibration = ConformalCalibration.fit(raw, target[calibration])
        self.training_seconds = perf_counter() - started
        return self

    def _predict_matrix(self, matrix: pd.DataFrame) -> FloatArray:
        if len(self.models) != 7:
            raise ValueError("Fit all quantile models before predicting")
        if matrix.empty:
            return np.empty((0, 7), dtype=np.float64)
        return np.sort(
            np.column_stack(
                [
                    np.asarray(
                        self.models[c].predict(
                            matrix, num_threads=max(1, effective_n_jobs(self.n_jobs) // 7)
                        ),
                        dtype=np.float64,
                    )
                    for c in QUANTILE_COLUMNS
                ]
            ),
            axis=1,
        )

    def predict(self, frame: pd.DataFrame) -> pd.DataFrame:
        """Return product/week/lead and seven sorted nonnegative quantiles in demand units."""
        matrix = self.feature_matrix(frame)
        quantiles = np.maximum(np.expm1(self.calibration.apply(self._predict_matrix(matrix))), 0)
        result = frame[KEYS].reset_index(drop=True).copy()
        result[QUANTILE_COLUMNS] = np.sort(quantiles, axis=1)
        return result
