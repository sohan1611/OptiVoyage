"""Destination-level annual seasonality with a portable Fourier fallback."""

import importlib
import logging
from dataclasses import dataclass
from typing import Literal, Protocol, Self, cast

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from numpy.typing import NDArray

from optivoyage.domain.time import week_start
from optivoyage.features.modeling import FeatureTable

logger = logging.getLogger(__name__)
Backend = Literal["auto", "prophet", "fourier"]
REGRESSORS = ("cal_event_intensity", "cal_long_weekend", "cal_school_vacation")
SEASON_COLUMNS = ("season_yhat", "season_ratio")
FloatArray = NDArray[np.float64]


class _Prophet(Protocol):
    def add_regressor(self, name: str) -> object: ...
    def fit(self, df: pd.DataFrame, **kwargs: object) -> object: ...
    def predict(self, df: pd.DataFrame) -> pd.DataFrame: ...


def _design(frame: pd.DataFrame, regressors: tuple[str, ...]) -> FloatArray:
    years = (frame["stay_week"] - pd.Timestamp("2000-01-03")).dt.days.to_numpy(float) / 365.25
    angle = 2 * np.pi * years[:, None] * np.arange(1, 4)[None, :]
    return np.column_stack(
        [np.ones(len(frame)), np.sin(angle), np.cos(angle), frame[list(regressors)].to_numpy(float)]
    )


def _prophet_frame(frame: pd.DataFrame, regressors: tuple[str, ...]) -> pd.DataFrame:
    return (
        frame[["stay_week", *regressors]]
        .rename(columns={"stay_week": "ds"})
        .astype(dict.fromkeys(regressors, float))
    )


@dataclass(frozen=True, slots=True)
class _Destination:
    mean: float
    backend: str
    regressors: tuple[str, ...]
    coefficients: FloatArray | None = None
    prophet: _Prophet | None = None

    def predict(self, frame: pd.DataFrame) -> FloatArray:
        if self.prophet is not None:
            values = self.prophet.predict(_prophet_frame(frame, self.regressors))["yhat"]
            return np.maximum(np.asarray(values, dtype=np.float64), 0)
        if self.coefficients is None:
            raise ValueError("Seasonality model has no fitted coefficients")
        return np.maximum(np.expm1(_design(frame, self.regressors) @ self.coefficients), 0)


def _fit_destination(frame: pd.DataFrame, backend: Backend, seed: int) -> _Destination:
    regressors = tuple(c for c in REGRESSORS if c in frame)
    cutoff = frame["stay_week"].max()
    mean = float(frame.loc[frame["stay_week"] > cutoff - pd.Timedelta(weeks=52), "y"].mean())
    if backend != "fourier":
        try:
            module = importlib.import_module("prophet")
            prophet = cast(
                _Prophet,
                module.Prophet(
                    yearly_seasonality=True,
                    weekly_seasonality=False,
                    daily_seasonality=False,
                    uncertainty_samples=0,
                ),
            )
            for column in regressors:
                prophet.add_regressor(column)
            training = _prophet_frame(frame, regressors)
            training["y"] = frame["y"].to_numpy(float)
            prophet.fit(training, seed=seed)
            return _Destination(mean, "prophet", regressors, prophet=prophet)
        except Exception as exc:
            logger.warning(
                "Prophet unavailable for %s; fitting Fourier seasonality: %s",
                frame["attr_destination_id"].iloc[0],
                exc,
            )
    coefficients = np.asarray(
        np.linalg.lstsq(_design(frame, regressors), np.log1p(frame["y"]), rcond=None)[0],
        dtype=np.float64,
    )
    return _Destination(mean, "fourier", regressors, coefficients=coefficients)


class DestinationSeasonality:
    """One annual destination model; targets are deduplicated across decision leads."""

    def __init__(self, backend: Backend = "auto", *, n_jobs: int = -1, seed: int = 7) -> None:
        if backend not in {"auto", "prophet", "fourier"}:
            raise ValueError("Seasonality backend must be auto, prophet or fourier")
        self.backend = backend
        self.n_jobs = n_jobs
        self.seed = seed
        self.cutoff: pd.Timestamp | None = None
        self.models: dict[str, _Destination] = {}

    @property
    def backends(self) -> dict[str, str]:
        """Return the actual backend used for each destination, including fallbacks."""
        return {key: model.backend for key, model in self.models.items()}

    def fit(self, table: FeatureTable, cutoff: pd.Timestamp) -> Self:
        """Aggregate item demand into destination/weeks using only completed stays <= cutoff."""
        self.cutoff = week_start(cutoff)
        rows = table.frame.loc[
            table.frame["is_train"]
            & (table.frame["stay_week"] <= self.cutoff)
            & table.frame["target_unconstrained"].notna()
        ].drop_duplicates(["product_id", "stay_week"])
        if rows.empty:
            raise ValueError("Seasonality requires completed unconstrained demand at the cutoff")
        aggregations = {"target_unconstrained": "sum"} | {
            c: "first" for c in REGRESSORS if c in rows
        }
        weekly = (
            rows.groupby(["attr_destination_id", "stay_week"], observed=True, as_index=False)
            .agg(aggregations)
            .rename(columns={"target_unconstrained": "y"})
        )
        groups = [
            (str(key), group.sort_values("stay_week"))
            for key, group in weekly.groupby("attr_destination_id", observed=True, sort=True)
        ]
        fitted = Parallel(n_jobs=self.n_jobs, prefer="threads")(
            delayed(_fit_destination)(group, self.backend, self.seed) for _, group in groups
        )
        self.models = dict(zip((key for key, _ in groups), fitted, strict=True))
        return self

    def transform(self, frame: pd.DataFrame) -> pd.DataFrame:
        """Return season_yhat in destination units and a dimensionless trailing-52-week ratio."""
        if not self.models:
            raise ValueError("Fit destination seasonality before transforming rows")
        result = pd.DataFrame(index=frame.index, columns=list(SEASON_COLUMNS), dtype=float)
        for key, indices in frame.groupby("attr_destination_id", observed=True).indices.items():
            model = self.models.get(str(key))
            if model is None:
                raise ValueError(f"No fitted destination seasonality for {key}")
            subset = frame.iloc[indices]
            # Predict each destination/week only once, even with many products/leads.
            unique = subset.drop_duplicates("stay_week").set_index("stay_week", drop=False)
            values = pd.Series(model.predict(unique), index=unique.index)
            yhat = subset["stay_week"].map(values).to_numpy(float)
            result.iloc[indices, 0] = yhat
            result.iloc[indices, 1] = yhat / model.mean if model.mean > 0 else 0.0
        return result

    def to_dict(self) -> dict[str, object]:
        """Serialize fitted seasonality, including Prophet state, without executable pickles."""
        models: dict[str, object] = {}
        for key, model in self.models.items():
            prophet_json: str | None = None
            if model.prophet is not None:
                module = importlib.import_module("prophet.serialize")
                prophet_json = str(module.model_to_json(model.prophet))
            models[key] = {
                "mean": model.mean,
                "backend": model.backend,
                "regressors": model.regressors,
                "coefficients": model.coefficients.tolist()
                if model.coefficients is not None
                else None,
                "prophet": prophet_json,
            }
        return {"cutoff": str(self.cutoff), "models": models}

    @classmethod
    def from_dict(cls, payload: dict[str, object]) -> Self:
        """Restore seasonality from JSON metadata saved alongside the quantile models."""
        result = cls()
        result.cutoff = pd.Timestamp(str(payload["cutoff"]))
        for key, value in cast(dict[str, dict[str, object]], payload["models"]).items():
            prophet = None
            if value["prophet"] is not None:
                module = importlib.import_module("prophet.serialize")
                prophet = cast(_Prophet, module.model_from_json(value["prophet"]))
            coefficients = value["coefficients"]
            result.models[key] = _Destination(
                float(cast(float, value["mean"])),
                str(value["backend"]),
                tuple(cast(list[str], value["regressors"])),
                None if coefficients is None else np.asarray(coefficients, dtype=np.float64),
                prophet,
            )
        return result
