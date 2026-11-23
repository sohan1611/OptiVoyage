"""Nonnegative piecewise-linear quantile distributions and fixed-grid expectations."""

from dataclasses import dataclass, field

import numpy as np
from numpy.typing import ArrayLike, NDArray

FloatArray = NDArray[np.float64]
TAU = np.array([0, 0.05, 0.10, 0.25, 0.50, 0.75, 0.90, 0.95, 1.0])
GRID = np.linspace(0, 1, 401)
WEIGHTS = np.full(401, 1 / 400)
WEIGHTS[[0, -1]] *= 0.5


@dataclass(frozen=True, slots=True)
class QuantileDistributions:
    """N demand distributions from N x 7 quantiles in units.

    Tails extend linearly to Q(0)=max(0,q05-0.5*(q10-q05)) and
    Q(1)=q95+2*(q95-q90). Expectations use trapezoidal integration on
    401 uniformly spaced probabilities, including both endpoints. Optional
    retention in [0,1] limits final sales to retention times purchased units;
    demand quantiles themselves remain net arrival units.
    """

    quantiles: FloatArray
    retention: FloatArray | float = 1.0
    knots: FloatArray = field(init=False, repr=False)
    grid: FloatArray = field(init=False, repr=False)
    prefix: FloatArray = field(init=False, repr=False)

    def __post_init__(self) -> None:
        values = np.array(self.quantiles, dtype=np.float64, copy=True)
        if values.ndim != 2 or values.shape[1] != 7:
            raise ValueError("Demand quantiles must have shape (N, 7)")
        if not np.isfinite(values).all() or (values < 0).any() or (np.diff(values) < 0).any():
            raise ValueError("Demand quantiles must be finite, nonnegative and nondecreasing")
        knots = np.column_stack(
            (
                np.maximum(0, values[:, 0] - (values[:, 1] - values[:, 0]) * 0.5),
                values,
                values[:, -1] + (values[:, -1] - values[:, -2]) * 2,
            )
        )
        object.__setattr__(self, "quantiles", values)
        retention = np.broadcast_to(
            np.asarray(self.retention, dtype=np.float64), (len(values),)
        ).copy()
        if not np.isfinite(retention).all() or ((retention < 0) | (retention > 1)).any():
            raise ValueError("Sales retention must be finite and within [0,1]")
        object.__setattr__(self, "retention", retention)
        object.__setattr__(self, "knots", knots)
        grid = self.ppf(np.broadcast_to(GRID, (len(values), 401)))
        object.__setattr__(self, "grid", grid)
        object.__setattr__(self, "prefix", np.cumsum(grid * WEIGHTS, axis=1))

    def _values(self, value: ArrayLike) -> FloatArray:
        array = np.asarray(value, dtype=np.float64)
        return np.broadcast_to(array, (len(self.quantiles),)) if array.ndim == 0 else array

    def ppf(self, u: ArrayLike) -> FloatArray:
        """Interpolate inverse CDF at scalar, N-vector or N x K probabilities in [0,1]."""
        values = self._values(u)
        if not np.isfinite(values).all() or ((values < 0) | (values > 1)).any():
            raise ValueError("Probabilities must be finite and within [0, 1]")
        segment = np.clip(np.searchsorted(TAU, values, side="right") - 1, 0, 7)
        rows = np.arange(len(self.quantiles)).reshape((-1,) + (1,) * (values.ndim - 1))
        lower, upper = self.knots[rows, segment], self.knots[rows, segment + 1]
        return np.asarray(
            lower + (upper - lower) * (values - TAU[segment]) / (TAU[segment + 1] - TAU[segment]),
            dtype=np.float64,
        )

    def cdf(self, q: ArrayLike) -> FloatArray:
        """Return P(D <= q) for a scalar or N quantities; flat quantiles retain point masses."""
        values = self._values(q)
        segment = np.clip((self.knots <= values[:, None]).sum(axis=1) - 1, 0, 7)
        rows = np.arange(len(values))
        lower, upper = self.knots[rows, segment], self.knots[rows, segment + 1]
        fraction = np.divide(
            values - lower, upper - lower, out=np.zeros_like(values), where=upper > lower
        )
        result = TAU[segment] + fraction * (TAU[segment + 1] - TAU[segment])
        return np.asarray(
            np.where(
                values >= self.knots[:, -1], 1, np.where(values < self.knots[:, 0], 0, result)
            ).clip(0, 1),
            dtype=np.float64,
        )

    def expected_min(self, q: ArrayLike) -> FloatArray:
        """Return E[min(D,retention*q)] final sales on the fixed trapezoidal grid."""
        quantities = self._values(q) * self.retention
        return np.asarray(
            np.minimum(np.minimum(self.grid, quantities[:, None]) @ WEIGHTS, quantities),
            dtype=np.float64,
        )

    def expected_overage(self, q: ArrayLike) -> FloatArray:
        """Return E[(q-D)+] in units for N nonnegative order quantities."""
        return np.maximum(0, self._values(q) - self.expected_min(q))

    def expected_shortfall(self, q: ArrayLike) -> FloatArray:
        """Return E[(D-q)+] in units for N nonnegative order quantities."""
        return np.maximum(0, self.mean() - self.expected_min(q))

    def mean(self) -> FloatArray:
        """Return N mean demands in units on the same fixed integration grid."""
        return np.asarray(self.prefix[:, -1], dtype=np.float64)

    def item_sales(self, index: int, quantities: ArrayLike) -> FloatArray:
        """Evaluate one item's lot curve on the identical grid in O(K log 401) time."""
        q = np.asarray(quantities, dtype=np.float64) * np.asarray(self.retention)[index]
        count = np.searchsorted(self.grid[index], q, side="right")
        sums = np.where(count > 0, self.prefix[index, np.maximum(count - 1, 0)], 0)
        weight = np.where(count == 0, 0, (count - 0.5) / 400)
        weight = np.where(count == 401, 1, weight)
        return np.asarray(np.minimum(sums + q * (1 - weight), q), dtype=np.float64)
