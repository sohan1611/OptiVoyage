"""Grouped log conformal coverage, finite-sample ranks and sparse-group fallbacks."""

from math import ceil

import numpy as np
import pytest

from optivoyage.demand.conformal import HorizonCalibration, scale_groups


def test_horizon_scale_coverage_and_unchanged_median() -> None:
    rng = np.random.default_rng(51)
    size = 24_000
    horizon = np.tile(np.array([1, 2, 3], dtype=np.int64), size // 3)
    median = np.where(np.arange(size) % 2, 4.0, 10.0)
    sigma = 0.08 * horizon * np.where(median > 5, 2, 1)
    actual = median + rng.normal(size=size) * sigma
    raw = median[:, None] + np.array([-0.04, 0, 0.04])
    fitted = HorizonCalibration.fit(raw[:12_000], actual[:12_000], horizon[:12_000])
    corrected = fitted.apply(raw[12_000:], horizon[12_000:])
    np.testing.assert_array_equal(corrected[:, 1], raw[12_000:, 1])
    for lead in (1, 2, 3):
        for scale in (1, 4):
            mask = (horizon[12_000:] == lead) & (scale_groups(median[12_000:]) == scale)
            covered = (actual[12_000:][mask] >= corrected[mask, 0]) & (
                actual[12_000:][mask] <= corrected[mask, 2]
            )
            assert 0.76 <= covered.mean() <= 0.84


def test_sparse_groups_fall_back_to_horizon_then_pooled() -> None:
    # Each scale is sparse; horizon 1 has enough rows in total, horizon 2 does not.
    horizons = np.array([1] * 120 + [2] * 20, dtype=np.int64)
    medians = np.tile(np.array([4.0, 10.0]), 70)
    raw = medians[:, None] + np.array([-0.1, 0, 0.1])
    actual = medians + np.r_[np.linspace(-1, 1, 120), np.full(20, 2)]
    fitted = HorizonCalibration.fit(raw, actual, horizons)
    assert [(h, s, n) for h, s, _, n in fitted.groups] == [(1, -1, 120)]
    scores = np.maximum(raw[:, 0] - actual, actual - raw[:, 2])
    expected = np.sort(scores)[ceil(141 * 0.8) - 1]
    assert fitted.pooled == expected
    probe = np.tile([3.9, 4, 4.1], (3, 1))
    corrected = fitted.apply(probe, np.array([1, 2, 99], dtype=np.int64))
    assert corrected[0, 2] == pytest.approx(4.1 + fitted.groups[0][2])
    np.testing.assert_array_equal(corrected[1], corrected[2])
    assert corrected[2, 2] == pytest.approx(4.1 + expected)


def test_signed_shrinkage_order_projection_and_empty_predictions() -> None:
    actual = np.full(120, 5.0)
    raw = np.tile([1.0, 5.0, 9.0], (120, 1))
    horizons = np.ones(120, dtype=np.int64)
    fitted = HorizonCalibration.fit(raw, actual, horizons)
    assert fitted.pooled == -4
    np.testing.assert_array_equal(fitted.apply(raw, horizons), np.full((120, 3), 5.0))
    assert fitted.apply(np.empty((0, 3)), np.array([], dtype=np.int64)).shape == (0, 3)
    for predictions, target, leads in (
        (np.empty((0, 3)), np.array([]), np.array([], dtype=np.int64)),
        (np.zeros((2, 7)), np.zeros(2), np.ones(2, dtype=np.int64)),
        (raw, actual, horizons[:1]),
    ):
        with pytest.raises(ValueError, match="requires"):
            HorizonCalibration.fit(predictions, target, leads)
    with pytest.raises(ValueError, match="finite"):
        HorizonCalibration.fit(raw, np.full(120, np.nan), horizons)
