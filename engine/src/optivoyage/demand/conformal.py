"""Split-conformal corrections for log1p demand quantiles."""

import logging
from dataclasses import dataclass
from math import ceil

import numpy as np
from numpy.typing import NDArray

FloatArray = NDArray[np.float64]
INTERVALS = ((0, 6, 0.10), (1, 5, 0.20), (2, 4, 0.50))
logger = logging.getLogger(__name__)


def scale_groups(log_median: FloatArray) -> NDArray[np.int64]:
    """Return fixed order-of-magnitude groups from N predicted log1p unit medians."""
    groups: NDArray[np.int64] = np.floor(np.maximum(log_median, 0) / np.log(10)).astype(np.int64)
    return groups


@dataclass(frozen=True, slots=True)
class HorizonCalibration:
    """Signed central-80% log corrections with horizon/scale and horizon fallbacks.

    Calibration predictions must be out of sample and labels completed and visible
    before application. Groups use predicted scale, never the eventual outcome.
    The minimum counts rows within a horizon, so repeated horizons do not inflate
    a group's sample size. Dependence between routes/months still limits nominal
    exchangeable-sample coverage guarantees.
    """

    pooled: float
    rows: int
    groups: tuple[tuple[int, int, float, int], ...]
    min_rows: int = 100

    @classmethod
    def fit(
        cls,
        predictions: FloatArray,
        target: FloatArray,
        horizons: NDArray[np.int64],
        *,
        min_rows: int = 100,
    ) -> "HorizonCalibration":
        """Fit N x 3 log1p P10/P50/P90 bounds; sparse groups use a broader pool."""
        if (
            target.ndim != 1
            or predictions.shape != (len(target), 3)
            or horizons.shape != target.shape
            or not len(target)
            or min_rows < 10
        ):
            raise ValueError(
                "Calibration requires nonempty N x 3 bounds, N horizons and min_rows >= 10"
            )
        if not np.isfinite(predictions).all() or not np.isfinite(target).all():
            raise ValueError("Calibration predictions and targets must be finite")
        scores = np.maximum(predictions[:, 0] - target, target - predictions[:, 2])

        def correction(selected: FloatArray) -> float:
            rank = min(len(selected), ceil((len(selected) + 1) * 0.8))
            return float(np.partition(selected, rank - 1)[rank - 1])

        scales = scale_groups(predictions[:, 1])
        groups = []
        for horizon in np.unique(horizons):
            mask = horizons == horizon
            if int(mask.sum()) >= min_rows:
                groups.append((int(horizon), -1, correction(scores[mask]), int(mask.sum())))
            for scale in np.unique(scales[mask]):
                selected = mask & (scales == scale)
                count = int(selected.sum())
                if count >= min_rows:
                    groups.append((int(horizon), int(scale), correction(scores[selected]), count))
        return cls(correction(scores), len(target), tuple(groups), min_rows)

    def apply(self, predictions: FloatArray, horizons: NDArray[np.int64]) -> FloatArray:
        """Correct N x 3 log bounds, retaining P50 and projecting bounds around it."""
        if (
            predictions.ndim != 2
            or predictions.shape[1] != 3
            or horizons.shape != (len(predictions),)
        ):
            raise ValueError("Calibration requires N x 3 bounds and N horizons")
        result = np.array(predictions, dtype=np.float64, copy=True)
        scales = scale_groups(result[:, 1])
        adjustments = np.full(len(result), self.pooled)
        # Horizon fallbacks precede the more specific horizon/scale corrections.
        for horizon, scale, value, _ in self.groups:
            mask = horizons == horizon
            if scale >= 0:
                mask &= scales == scale
            adjustments[mask] = value
        specific = np.zeros(len(result), dtype=bool)
        for horizon, scale, _, _ in self.groups:
            if scale >= 0:
                specific |= (horizons == horizon) & (scales == scale)
        if not specific.all():
            logger.warning(
                "Using horizon/pooled log calibration for %d rows without %d horizon/scale samples",
                int((~specific).sum()),
                self.min_rows,
            )
        result[:, 0] = np.minimum(result[:, 0] - adjustments, result[:, 1])
        result[:, 2] = np.maximum(result[:, 2] + adjustments, result[:, 1])
        return result


@dataclass(frozen=True, slots=True)
class ConformalCalibration:
    """Three signed log1p-unit corrections estimated on an untouched calibration split."""

    adjustments: tuple[float, float, float] = (0.0, 0.0, 0.0)
    rows: int = 0

    @classmethod
    def fit(cls, predictions: FloatArray, target: FloatArray) -> "ConformalCalibration":
        """Fit finite-sample CQR order statistics from N x 7 predictions and N log1p targets."""
        if target.ndim != 1 or predictions.shape != (len(target), 7) or not len(target):
            raise ValueError("Calibration requires nonempty N x 7 predictions and N targets")
        if not np.isfinite(predictions).all() or not np.isfinite(target).all():
            raise ValueError("Calibration predictions and targets must be finite")
        corrections = []
        for lower, upper, alpha in INTERVALS:
            scores = np.maximum(predictions[:, lower] - target, target - predictions[:, upper])
            rank = min(len(scores), ceil((len(scores) + 1) * (1 - alpha)))
            corrections.append(float(np.partition(scores, rank - 1)[rank - 1]))
        return cls((corrections[0], corrections[1], corrections[2]), len(target))

    def apply(self, predictions: FloatArray) -> FloatArray:
        """Correct N x 7 log1p quantiles, preserving the median and enforcing non-crossing."""
        result = np.array(predictions, dtype=np.float64, copy=True)
        if result.ndim != 2 or result.shape[1] != 7:
            raise ValueError("Quantiles must have shape (N, 7)")
        for (lower, upper, _), adjustment in zip(INTERVALS, self.adjustments, strict=True):
            result[:, lower] -= adjustment
            result[:, upper] += adjustment
        # Negative corrections can bring bounds through the median. Project onto
        # the median before sorting each side so q50 remains the fitted estimate.
        result[:, :3] = np.sort(np.minimum(result[:, :3], result[:, 3, None]), axis=1)
        result[:, 4:] = np.sort(np.maximum(result[:, 4:], result[:, 3, None]), axis=1)
        return np.maximum(result, 0)
