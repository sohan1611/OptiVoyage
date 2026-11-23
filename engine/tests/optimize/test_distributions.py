"""Tail, atom and integration consistency for demand distributions."""

import numpy as np
import pytest

from optivoyage.optimize.distributions import GRID, WEIGHTS, QuantileDistributions


def test_grid_expectations_and_tails() -> None:
    dist = QuantileDistributions(np.array([[5, 10, 25, 50, 75, 90, 95], [10] * 7], float))
    np.testing.assert_allclose(dist.ppf(0), [2.5, 10])
    np.testing.assert_allclose(dist.ppf(1), [105, 10])
    np.testing.assert_allclose(dist.cdf([50, 10]), [0.5, 1])
    np.testing.assert_allclose(dist.cdf([0, 9]), 0)
    q = np.array([30, 20])
    grid = dist.ppf(np.broadcast_to(GRID, (2, 401)))
    np.testing.assert_allclose(dist.expected_min(q), np.minimum(grid, q[:, None]) @ WEIGHTS)
    np.testing.assert_allclose(dist.expected_min(q) + dist.expected_overage(q), q)
    np.testing.assert_allclose(dist.expected_min(q) + dist.expected_shortfall(q), dist.mean())
    for i in range(2):
        quantities = np.array([0, 2.5, 10, 50, 100, 200])
        expected = np.minimum(grid[i], quantities[:, None]) @ WEIGHTS
        np.testing.assert_allclose(dist.item_sales(i, quantities), expected)


def test_retention_limits_filled_inventory_without_reducing_net_arrivals_twice() -> None:
    dist = QuantileDistributions(np.full((1, 7), 100.0), 0.8)
    np.testing.assert_allclose(dist.expected_min(50), 40)
    np.testing.assert_allclose(dist.expected_min(200), 100)
    np.testing.assert_allclose(dist.item_sales(0, [50, 200]), [40, 100])
    np.testing.assert_allclose(dist.expected_min(50) + dist.expected_overage(50), 50)
    np.testing.assert_allclose(dist.quantiles, 100)
    np.testing.assert_allclose(QuantileDistributions(np.full((1, 7), 100.0), 0).expected_min(50), 0)


@pytest.mark.parametrize(
    "quantiles", [np.zeros((2, 6)), np.array([[-1] * 7]), np.array([[7, 6, 5, 4, 3, 2, 1]])]
)
def test_invalid_quantiles(quantiles: np.ndarray) -> None:
    with pytest.raises(ValueError, match="quantiles"):
        QuantileDistributions(quantiles)
