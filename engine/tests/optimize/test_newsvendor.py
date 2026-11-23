"""Analytic single-period normal-demand purchasing checks."""

import numpy as np
import pytest
from scipy.stats import norm

from optivoyage.demand.baseline import QUANTILES
from optivoyage.optimize.distributions import QuantileDistributions
from optivoyage.optimize.newsvendor import expected_profit, newsvendor_quantity


def test_normal_newsvendor_and_expected_min() -> None:
    mean, sigma, price, cost, salvage = 100.0, 15.0, 200.0, 100.0, 20.0
    dist = QuantileDistributions(norm.ppf(QUANTILES, loc=mean, scale=sigma)[None, :])
    fractile = (price - cost) / (price - salvage)
    analytic_quantity = norm.ppf(fractile, loc=mean, scale=sigma)
    quantity = newsvendor_quantity(dist, price, cost, salvage)
    assert quantity[0] == pytest.approx(analytic_quantity, rel=0.01)
    z = (quantity[0] - mean) / sigma
    analytic_sales = mean * norm.cdf(z) - sigma * norm.pdf(z) + quantity[0] * norm.sf(z)
    assert dist.expected_min(quantity)[0] == pytest.approx(analytic_sales, rel=0.01)
    assert expected_profit(dist, quantity, price, cost, salvage)[0] == pytest.approx(
        price * dist.expected_min(quantity)[0]
        + salvage * dist.expected_overage(quantity)[0]
        - cost * quantity[0]
    )


def test_unprofitable_and_degenerate() -> None:
    dist = QuantileDistributions(np.full((2, 7), 10.0))
    np.testing.assert_array_equal(newsvendor_quantity(dist, [1, 0], [2, 0], [0, 0]), 0)


def test_retained_capacity_has_correct_purchase_optimum_and_cash_profit() -> None:
    dist = QuantileDistributions(np.full((1, 7), 100.0), 0.8)
    quantity = newsvendor_quantity(dist, 100, 60, 20)
    np.testing.assert_allclose(quantity, 125)
    np.testing.assert_allclose(expected_profit(dist, quantity, 100, 60, 20), 3_000)
    assert expected_profit(dist, quantity - 1, 100, 60, 20)[0] < 3_000
    assert expected_profit(dist, quantity + 1, 100, 60, 20)[0] < 3_000
