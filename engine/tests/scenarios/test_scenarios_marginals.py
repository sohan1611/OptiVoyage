"""Quantile knots, monotonicity, shifted-lognormal tails and CDF atoms."""

import numpy as np
import pytest
from scipy.interpolate import PchipInterpolator
from scipy.special import ndtri

from optivoyage.scenarios import QuantileMarginals
from optivoyage.scenarios.marginals import DEFAULT_LEVELS


def test_knots_pchip_tails_and_degenerate_items() -> None:
    levels = np.asarray(DEFAULT_LEVELS)
    values = np.array([[2, 5, 12, 20, 35, 60, 90], [7] * 7, [0] * 7], dtype=float)
    marginals = QuantileMarginals.from_quantiles(["a", "b", "c"], values=values)
    np.testing.assert_allclose(marginals.ppf(np.tile(levels[:, None], (1, 3))), values.T, rtol=1e-6)
    probabilities = np.array([0.001, 0.03, 0.18, 0.6, 0.98, 0.999])
    expected = PchipInterpolator(levels, np.log1p(values[0]))(probabilities)
    for edge, inner, mask in ((0, 1, probabilities < 0.05), (-1, -2, probabilities > 0.95)):
        slope = (np.log1p(values[0, edge]) - np.log1p(values[0, inner])) / (
            ndtri(levels[edge]) - ndtri(levels[inner])
        )
        expected[mask] = np.log1p(values[0, edge]) + slope * (
            ndtri(probabilities[mask]) - ndtri(levels[edge])
        )
    result = marginals.ppf(np.tile(probabilities[:, None], (1, 3)))
    np.testing.assert_allclose(result[:, 0], np.expm1(np.maximum(expected, 0)), rtol=2e-6)
    np.testing.assert_array_equal(result[:, 1:], np.tile([7, 0], (len(probabilities), 1)))
    assert result.dtype == np.float32
    endpoints = marginals.ppf(np.tile([[0.0], [1.0]], (1, 3)))
    assert endpoints[0, 0] == 0
    assert np.isposinf(endpoints[1, 0])


def test_monotone_and_fixed_grid_cdf_inversion() -> None:
    values = np.array([[0, 0, 3, 3, 7, 8, 8], [2, 5, 12, 20, 35, 60, 90], [7] * 7])
    marginals = QuantileMarginals.from_quantiles(["a", "b", "c"], values=values)
    grid = np.linspace(0, 1, 10_001)
    sampled = marginals.ppf(np.tile(grid[:, None], (1, 3)))
    assert (sampled >= 0).all()
    assert (np.diff(sampled[:, :2], axis=0) >= -1e-5).all()
    # The lower tail is censored at zero below approximately probability 0.013.
    u = np.tile(np.array([0.02, 0.075, 0.15, 0.4, 0.8, 0.925, 0.99])[:, None], (1, 3))
    np.testing.assert_allclose(marginals.cdf(marginals.ppf(u))[:, 1], u[:, 1], atol=3e-4)
    np.testing.assert_allclose(marginals.cdf([0, -1, 7]), [0.10, 0, 1], atol=3e-4)
    np.testing.assert_array_equal(marginals.cdf(np.inf), [1, 1, 1])
    np.testing.assert_array_equal(marginals.cdf(-np.inf), [0, 0, 0])
    np.testing.assert_allclose(marginals.cdf([3, 20, 6]), [0.5, 0.5, 0], atol=3e-4)


def test_custom_levels_and_input_copy() -> None:
    values = np.array([[10, 20, 40]], dtype=float)
    levels = np.array([0.1, 0.5, 0.9])
    marginals = QuantileMarginals.from_quantiles(["a"], levels, values=values)
    values[:] = 0
    levels[:] = 0
    np.testing.assert_allclose(
        marginals.ppf([[0.1], [0.5], [0.9]]).ravel(), [10, 20, 40], rtol=1e-6
    )


@pytest.mark.parametrize(
    ("ids", "levels", "values"),
    [
        (["a", "a"], DEFAULT_LEVELS, np.zeros((2, 7))),
        (["a"], DEFAULT_LEVELS, np.zeros((2, 7))),
        (["a"], DEFAULT_LEVELS, np.array([[1, 3, 2, 4, 5, 6, 7]])),
        (["a"], DEFAULT_LEVELS, -np.ones((1, 7))),
        (["a"], DEFAULT_LEVELS, np.full((1, 7), np.nan)),
        (["a"], [0, 0.5, 1], np.ones((1, 3))),
        (["a"], [0.1, 0.5, 0.5], np.ones((1, 3))),
    ],
)
def test_invalid_marginals(ids: list[str], levels: object, values: np.ndarray) -> None:
    with pytest.raises(ValueError, match=r"item_ids|Quantile"):
        QuantileMarginals.from_quantiles(ids, levels, values=values)


@pytest.mark.parametrize("u", [np.ones((4, 2)), [[np.nan]], [[-0.1]], [[1.1]], [0.5]])
def test_invalid_probabilities(u: np.ndarray) -> None:
    marginals = QuantileMarginals.from_quantiles(["a"], values=np.ones((1, 7)))
    with pytest.raises(ValueError, match="Probabilities"):
        marginals.ppf(u)
