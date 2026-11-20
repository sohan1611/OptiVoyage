"""Vectorized single-period purchasing economics in INR."""

import numpy as np
from numpy.typing import ArrayLike

from optivoyage.optimize.distributions import FloatArray, QuantileDistributions


def critical_ratio(p: ArrayLike, c: ArrayLike, v: ArrayLike) -> FloatArray:
    """Return clipped economic fractiles for selling price, cost and salvage in INR/unit."""
    price, cost, salvage = np.broadcast_arrays(p, c, v)
    denominator = price - salvage
    return np.asarray(
        np.clip(
            np.divide(
                price - cost,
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
    """Return N unconstrained optimal units at F^-1((p-c)/(p-v)), with clipped fractiles."""
    ratio = critical_ratio(p, c, v)
    return np.where(ratio > 0, dist.ppf(ratio), 0)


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
