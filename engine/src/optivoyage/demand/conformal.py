"""Split-conformal corrections for seven log1p demand quantiles."""

from dataclasses import dataclass
from math import ceil

import numpy as np
from numpy.typing import NDArray

FloatArray = NDArray[np.float64]
INTERVALS = ((0, 6, 0.10), (1, 5, 0.20), (2, 4, 0.50))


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
