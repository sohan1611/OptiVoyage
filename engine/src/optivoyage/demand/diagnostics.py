"""Comparable central-interval diagnostics for monthly and weekly demand forecasts."""

import numpy as np
import pandas as pd

from optivoyage.demand.conformal import scale_groups


def interval_diagnostics(frame: pd.DataFrame) -> dict[str, object]:
    """Score N rows with actual/p10/p50/p90, horizon and date in original demand units.

    Pinball averages P10/P50/P90 and is normalized by mean actual demand. Scale
    groups use fixed predicted-median decades; seasons are calendar quarters,
    allowing comparisons without retrospective outcome-based segmentation.
    Miss rates use all rows as denominator; shares of misses are also explicit.
    """
    data = frame.copy()
    data["scale"] = scale_groups(np.log1p(data["p50"].to_numpy(float)))
    data["season"] = "Q" + data["date"].dt.quarter.astype(str)

    def score(rows: pd.DataFrame) -> dict[str, float | int | None]:
        actual = rows["actual"].to_numpy(float)
        bounds = rows[["p10", "p50", "p90"]].to_numpy(float)
        if not len(actual) or not np.isfinite(actual).all() or not np.isfinite(bounds).all():
            raise ValueError("Interval diagnostics require nonempty finite targets and predictions")
        if (actual < 0).any() or (bounds < 0).any() or (np.diff(bounds, axis=1) < 0).any():
            raise ValueError("Interval diagnostics require nonnegative targets and ordered bounds")
        below = int((actual < bounds[:, 0]).sum())
        above = int((actual > bounds[:, 2]).sum())
        errors = actual[:, None] - bounds
        tau = np.array([0.1, 0.5, 0.9])
        pinball = float(np.maximum(tau * errors, (tau - 1) * errors).mean())
        return {
            "rows": len(actual),
            "coverage_p10_p90": 1 - (below + above) / len(actual),
            "below_p10": below / len(actual),
            "above_p90": above / len(actual),
            "below_share_of_misses": below / (below + above) if below + above else None,
            "above_share_of_misses": above / (below + above) if below + above else None,
            "mean_interval_width": float((bounds[:, 2] - bounds[:, 0]).mean()),
            "pinball_units": pinball,
            "pinball": pinball / float(actual.mean()) if actual.sum() else None,
            "wape": float(np.abs(errors[:, 1]).sum() / actual.sum()) if actual.sum() else None,
        }

    return {
        **score(data),
        **{
            f"by_{column}": {
                str(key): score(group) for key, group in data.groupby(column, observed=True)
            }
            for column in ("horizon", "scale", "season")
        },
        "scale_rule": "floor(log10(1 + predicted P50)); group k spans [10**k - 1, 10**(k+1) - 1) units",
        "season_rule": "target calendar quarter; no outcome-based season selection",
    }
