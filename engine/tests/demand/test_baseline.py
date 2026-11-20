"""Deterministic observed-booking baseline and pooled residual checks."""

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from optivoyage.demand.baseline import QUANTILE_COLUMNS, SeasonalNaiveForecaster
from optivoyage.features.modeling import FeatureTable


def sample() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "product_id": ["a", "b", "c", "d"],
            "stay_week": pd.to_datetime(["2026-01-05"] * 4),
            "attr_dest_type": ["beach", "beach", "hill", "hill"],
            "is_train": [True] * 4,
            "hist_same_week_last_year": [100.0, 100, np.nan, 0],
            "hist_trailing_8w_mean": [80.0, 80, 25, 0],
            "hist_yoy_trailing_8w_ratio": [9.0, 0.1, 1, 1],
            "final_bookings": [160.0, 60, 25, 0],
        }
    )


def test_quantiles_and_fallbacks() -> None:
    frame = sample()
    model = SeasonalNaiveForecaster().fit(FeatureTable(frame, (), ()))
    predicted = model.predict(frame)
    assert_frame_equal(predicted, model.predict(frame))
    np.testing.assert_allclose(predicted["q50"], [160, 60, 25, 0])
    assert (predicted[QUANTILE_COLUMNS].to_numpy() >= 0).all()
    assert (np.diff(predicted[QUANTILE_COLUMNS], axis=1) >= 0).all()
    unknown = frame.copy()
    unknown["attr_dest_type"] = "new"
    assert np.isfinite(model.predict(unknown)[QUANTILE_COLUMNS]).all().all()


def test_future_targets_never_fit() -> None:
    frame = sample()
    future = frame.copy()
    future["is_train"] = False
    future["final_bookings"] = 1e12
    model = SeasonalNaiveForecaster().fit(FeatureTable(frame, (), ()))
    altered = SeasonalNaiveForecaster().fit(FeatureTable(pd.concat([frame, future]), (), ()))
    assert_frame_equal(model.predict(frame), altered.predict(frame))
    with pytest.raises(ValueError, match="before predicting"):
        SeasonalNaiveForecaster().predict(frame)
    with pytest.raises(ValueError, match="training"):
        SeasonalNaiveForecaster().fit(FeatureTable(future, (), ()))


def test_empirical_residual_quantiles() -> None:
    frame = sample()
    frame["final_bookings"] = [80.0, 120, 40, 0]
    model = SeasonalNaiveForecaster().fit(FeatureTable(frame, (), ()))
    errors = np.log(np.array([81 / 161, 121 / 61]))
    expected = 160 * np.exp(np.quantile(errors, [0.05, 0.1, 0.25, 0.5, 0.75, 0.9, 0.95]))
    np.testing.assert_allclose(
        model.predict(frame).iloc[0][QUANTILE_COLUMNS].to_numpy(float), expected
    )
