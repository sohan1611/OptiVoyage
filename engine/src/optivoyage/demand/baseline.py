"""Observed-booking seasonal baseline with pooled empirical uncertainty."""

from typing import Protocol, Self

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from optivoyage.features.modeling import FeatureTable

QUANTILES = np.array([0.05, 0.10, 0.25, 0.50, 0.75, 0.90, 0.95])
QUANTILE_COLUMNS = ["q05", "q10", "q25", "q50", "q75", "q90", "q95"]


class Forecaster(Protocol):
    """Fit observed training rows and return seven demand quantiles per item/week."""

    def fit(self, table: FeatureTable) -> Self: ...

    def predict(self, frame: pd.DataFrame) -> pd.DataFrame: ...


def _median(frame: pd.DataFrame) -> NDArray[np.float64]:
    ratio = frame["hist_yoy_trailing_8w_ratio"].fillna(1.0).clip(0.6, 1.6)
    seasonal = frame["hist_same_week_last_year"] * ratio
    return np.asarray(
        seasonal.fillna(frame["hist_trailing_8w_mean"]).fillna(0.0).clip(lower=0),
        dtype=np.float64,
    )


class SeasonalNaiveForecaster:
    """Seasonal-naive bookings in units; uncertainty uses training-only log residuals."""

    def __init__(self) -> None:
        self._residuals: dict[str, NDArray[np.float64]] = {}
        self._global: NDArray[np.float64] | None = None

    def fit(self, table: FeatureTable) -> Self:
        """Fit seven empirical residual quantiles pooled by destination type, then globally."""
        train = table.frame.loc[table.frame["is_train"]].copy()
        # Warm-up rows without either history estimate have no evaluable forecast.
        train = train.loc[
            train["final_bookings"].notna()
            & (train["hist_same_week_last_year"].notna() | train["hist_trailing_8w_mean"].notna())
        ]
        if train.empty:
            raise ValueError("Seasonal baseline requires observed training bookings")
        residual = np.log((train["final_bookings"].to_numpy() + 1) / (_median(train) + 1))
        self._global = np.quantile(residual, QUANTILES)
        self._residuals = {
            str(key): np.quantile(residual[indices], QUANTILES)
            for key, indices in train.groupby("attr_dest_type", observed=True).indices.items()
        }
        return self

    def predict(self, frame: pd.DataFrame) -> pd.DataFrame:
        """Return nonnegative, non-crossing q05 through q95 bookings for each input row."""
        if self._global is None:
            raise ValueError("Fit the seasonal baseline before predicting")
        result = frame[["product_id", "stay_week"]].reset_index(drop=True).copy()
        errors = np.array(
            [self._residuals.get(str(key), self._global) for key in frame["attr_dest_type"]],
            dtype=np.float64,
        ).reshape(-1, 7)
        values = _median(frame)[:, None] * np.exp(errors)
        result[QUANTILE_COLUMNS] = np.maximum.accumulate(np.maximum(values, 0), axis=1)
        return result
