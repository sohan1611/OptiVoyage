"""Shape-preserving demand quantiles with normal-score log1p tails."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Self

import numpy as np
from numpy.typing import ArrayLike, NDArray
from scipy.interpolate import PchipInterpolator
from scipy.special import ndtri

type FloatArray = NDArray[np.float32]
DEFAULT_LEVELS = (0.05, 0.10, 0.25, 0.50, 0.75, 0.90, 0.95)
_BLOCK = 512


@dataclass(frozen=True, slots=True)
class QuantileMarginals:
    """N nonnegative demand marginals in item order; large evaluations use float32.

    Interior log1p quantiles use PCHIP. Each tail is linear in normal score
    on the log1p scale, hence shifted lognormal, censored at zero. A flat
    outer pair gives a bounded tail; a completely flat item is a point mass.
    """

    item_ids: tuple[str, ...]
    levels: NDArray[np.float64]
    values: NDArray[np.float64]
    _coefficients: FloatArray = field(init=False, repr=False, compare=False)
    _logs: FloatArray = field(init=False, repr=False, compare=False)
    _tail_slopes: FloatArray = field(init=False, repr=False, compare=False)
    _scores: NDArray[np.float64] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        ids = tuple(self.item_ids)
        levels = np.array(self.levels, dtype=np.float64, copy=True)
        values = np.array(self.values, dtype=np.float64, copy=True)
        if not ids or len(set(ids)) != len(ids) or any(not value for value in ids):
            raise ValueError("item_ids must be nonempty and unique")
        if (
            levels.ndim != 1
            or len(levels) < 2
            or not np.isfinite(levels).all()
            or (np.diff(levels) <= 0).any()
            or levels[0] <= 0
            or levels[-1] >= 1
        ):
            raise ValueError("Quantile levels must strictly increase inside (0, 1)")
        if values.shape != (len(ids), len(levels)):
            raise ValueError("Quantile values must have shape (N items, K levels)")
        if not np.isfinite(values).all() or (values < 0).any() or (np.diff(values) < 0).any():
            raise ValueError("Quantile values must be finite, nonnegative and nondecreasing")
        logs = np.log1p(values)
        scores = np.asarray(ndtri(levels), dtype=np.float64)
        slopes = np.column_stack(
            (
                (logs[:, 1] - logs[:, 0]) / (scores[1] - scores[0]),
                (logs[:, -1] - logs[:, -2]) / (scores[-1] - scores[-2]),
            )
        )
        coefficients = np.asarray(
            PchipInterpolator(levels, logs.T, axis=0).c, dtype=np.float32
        ).reshape(4, -1)
        for array in (levels, values, coefficients, logs, slopes, scores):
            array.setflags(write=False)
        object.__setattr__(self, "item_ids", ids)
        object.__setattr__(self, "levels", levels)
        object.__setattr__(self, "values", values)
        object.__setattr__(self, "_coefficients", coefficients)
        object.__setattr__(self, "_logs", logs.astype(np.float32))
        object.__setattr__(self, "_tail_slopes", slopes.astype(np.float32))
        object.__setattr__(self, "_scores", scores)

    @classmethod
    def from_quantiles(
        cls,
        item_ids: Sequence[str],
        levels: ArrayLike = DEFAULT_LEVELS,
        *,
        values: ArrayLike,
    ) -> Self:
        """Build N marginals from non-crossing N x K unit quantiles at K probabilities."""
        return cls(
            tuple(item_ids), np.asarray(levels, dtype=float), np.asarray(values, dtype=float)
        )

    def _ppf_block(self, u: FloatArray, out: FloatArray) -> None:
        segment = np.searchsorted(self.levels, u, side="right") - 1
        np.clip(segment, 0, len(self.levels) - 2, out=segment)
        delta = np.asarray(u - self.levels[segment], dtype=np.float32)
        index = segment * len(self.item_ids) + np.arange(len(self.item_ids))
        coefficients = self._coefficients
        np.take(coefficients[0], index, out=out)
        for degree in range(1, 4):
            out *= delta
            out += coefficients[degree, index]
        for upper in (False, True):
            mask = u > self.levels[-1] if upper else u < self.levels[0]
            rows, columns = np.nonzero(mask)
            if len(rows):
                edge = -1 if upper else 0
                slopes = self._tail_slopes[columns, int(upper)]
                # Clip only for arithmetic; restore true unbounded endpoints below.
                score = ndtri(np.clip(u[rows, columns].astype(float), 1e-15, 1 - 1e-15))
                out[rows, columns] = self._logs[columns, edge] + slopes * (
                    score - self._scores[edge]
                )
        np.maximum(out, 0, out=out)
        np.expm1(out, out=out)
        out[(u == 0) & (self._tail_slopes[:, 0] > 0)] = 0
        out[(u == 1) & (self._tail_slopes[:, 1] > 0)] = np.inf
        constant = self.values[:, 0] == self.values[:, -1]
        out[:, constant] = self.values[constant, 0]

    def ppf(self, u: ArrayLike) -> FloatArray:
        """Return S x N demands in units at finite S x N probabilities in [0, 1]."""
        probabilities = np.asarray(u)
        if probabilities.ndim != 2 or probabilities.shape[1] != len(self.item_ids):
            raise ValueError("Probabilities must have shape (S, N items)")
        if (
            not np.isfinite(probabilities).all()
            or (probabilities < 0).any()
            or (probabilities > 1).any()
        ):
            raise ValueError("Probabilities must be finite and within [0, 1]")
        result = np.empty(probabilities.shape, dtype=np.float32)
        for start in range(0, len(probabilities), _BLOCK):
            self._ppf_block(probabilities[start : start + _BLOCK], result[start : start + _BLOCK])
        return result

    def cdf(self, x: ArrayLike) -> FloatArray:
        """Invert a fixed probability grid for S x N unit quantities, including point masses.

        A scalar or N-vector is also accepted. The rightmost grid probability
        at repeated demands preserves P(D <= x); infinities map to exact endpoints.
        """
        quantities = np.asarray(x, dtype=float)
        if quantities.ndim == 0:
            quantities = np.broadcast_to(quantities, (len(self.item_ids),))
        if quantities.ndim not in (1, 2) or quantities.shape[-1] != len(self.item_ids):
            raise ValueError("Quantities must be scalar, N-vector or S x N matrix")
        if np.isnan(quantities).any():
            raise ValueError("Quantities must not contain NaN")
        grid = np.unique(
            np.concatenate(
                (
                    np.linspace(0, 1, 4097),
                    np.geomspace(1e-12, 0.01, 128),
                    1 - np.geomspace(1e-12, 0.01, 128),
                    self.levels,
                )
            )
        )
        demands = self.ppf(np.broadcast_to(grid[:, None], (len(grid), len(self.item_ids))))
        result = np.empty(quantities.shape, dtype=np.float32)
        for column in range(len(self.item_ids)):
            values = demands[:, column]
            # Collapse plateaus to their upper probability for a right-continuous CDF.
            last = np.r_[values[1:] != values[:-1], True]
            finite = last & np.isfinite(values)
            result[..., column] = np.interp(
                quantities[..., column], values[finite], grid[finite], left=0, right=1
            )
        return result
