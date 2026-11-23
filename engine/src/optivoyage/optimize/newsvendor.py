"""Vectorized single-period purchasing economics in INR."""

import numpy as np
from numpy.typing import ArrayLike

from optivoyage.optimize.distributions import FloatArray, QuantileDistributions


def critical_ratio(
    p: ArrayLike, c: ArrayLike, v: ArrayLike, *, retention: ArrayLike = 1.0
) -> FloatArray:
    """Return clipped fractiles for INR prices/costs and retained sale capacity in [0,1]."""
    price, cost, salvage, retained = np.broadcast_arrays(p, c, v, retention)
    denominator = (price - salvage) * retained
    return np.asarray(
        np.clip(
            np.divide(
                denominator - cost + salvage,
                denominator,
                out=np.zeros_like(price, dtype=np.float64),
                where=denominator > 0,
            ),
            0,
            1,
        ),
        dtype=np.float64,
    )


def newsvendor_quantity(
    dist: QuantileDistributions, p: ArrayLike, c: ArrayLike, v: ArrayLike
) -> FloatArray:
    """Return N optimal purchase units, dividing the net-demand fractile by retention."""
    ratio = critical_ratio(p, c, v, retention=dist.retention)
    return np.divide(
        dist.ppf(ratio),
        dist.retention,
        out=np.zeros_like(ratio),
        where=(ratio > 0) & (np.asarray(dist.retention) > 0),
    )


def expected_profit(
    dist: QuantileDistributions, q: ArrayLike, p: ArrayLike, c: ArrayLike, v: ArrayLike
) -> FloatArray:
    """Return expected INR profit: price times sales plus salvage less purchase spend."""
    sales = dist.expected_min(q)
    return np.asarray(
        np.asarray(p) * sales
        + np.asarray(v) * (np.asarray(q) - sales)
        - np.asarray(c) * np.asarray(q),
        dtype=np.float64,
    )
