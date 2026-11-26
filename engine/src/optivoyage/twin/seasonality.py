"""Monthly seasonal shapes and periodic interpolation at actual calendar month midpoints."""

import numpy as np
import numpy.typing as npt
import pandas as pd

SEASONALITY: dict[str, tuple[float, ...]] = {
    "beach_india": (1.45, 1.30, 1.05, 0.85, 0.80, 0.55, 0.45, 0.50, 0.65, 1.05, 1.40, 1.95),
    "hill_india": (1.15, 0.85, 0.80, 1.10, 1.55, 1.50, 0.80, 0.65, 0.70, 0.90, 0.85, 1.15),
    "himalaya_summer": (0.25, 0.25, 0.40, 0.70, 1.60, 2.10, 2.10, 1.90, 1.40, 0.70, 0.30, 0.30),
    "heritage_india": (1.40, 1.30, 1.15, 0.80, 0.60, 0.55, 0.60, 0.65, 0.80, 1.15, 1.45, 1.55),
    "spiritual": (1.10, 1.05, 1.10, 0.95, 0.85, 0.80, 0.80, 0.85, 0.95, 1.15, 1.25, 1.15),
    "kerala": (1.30, 1.15, 1.00, 0.85, 0.70, 0.60, 0.65, 0.95, 1.05, 1.10, 1.20, 1.45),
    "island_india": (1.45, 1.35, 1.25, 1.10, 0.95, 0.50, 0.40, 0.45, 0.55, 0.90, 1.35, 1.75),
    "city_india": (1.00, 1.05, 1.05, 0.95, 0.95, 0.90, 0.90, 0.95, 1.00, 1.05, 1.10, 1.10),
    "desert_winter": (1.90, 1.60, 0.70, 0.30, 0.20, 0.15, 0.20, 0.25, 0.40, 0.80, 2.50, 3.00),
    "middle_east": (1.45, 1.35, 1.25, 1.00, 0.70, 0.55, 0.60, 0.60, 0.70, 1.05, 1.25, 1.50),
    "southeast_asia": (1.15, 1.05, 1.00, 1.05, 1.15, 1.00, 0.85, 0.80, 0.80, 0.95, 1.00, 1.20),
    "southeast_asia_beach": (
        1.25,
        1.15,
        1.05,
        1.05,
        1.10,
        0.85,
        0.75,
        0.75,
        0.75,
        0.95,
        1.05,
        1.30,
    ),
    "maldives": (1.45, 1.40, 1.30, 1.15, 0.85, 0.65, 0.70, 0.70, 0.65, 0.85, 1.00, 1.30),
    "hill_international": (0.85, 0.95, 1.20, 1.25, 1.05, 0.70, 0.60, 0.65, 0.95, 1.35, 1.35, 1.10),
    "europe_summer": (0.55, 0.55, 0.75, 0.95, 1.30, 1.55, 1.55, 1.45, 1.20, 0.90, 0.60, 0.65),
}


def weekly_seasonality(profile: str, weeks: pd.DatetimeIndex) -> npt.NDArray[np.float64]:
    """Interpolate dimensionless monthly levels periodically, returning one float64 per date.

    Anchors are the temporal midpoints of actual calendar months, including leap years.
    Interpolation wraps through adjacent December/January anchors without boundary steps.
    The supplied steep desert/Himalaya profiles can change by more than 0.15 per week.
    """
    if profile not in SEASONALITY:
        raise ValueError(f"Unknown seasonality profile {profile!r}")
    if weeks.tz is not None or weeks.hasnans:
        raise ValueError("Seasonality dates must be timezone-naive and non-missing")
    if len(weeks) == 0:
        return np.empty(0, dtype=np.float64)
    months = pd.date_range(
        f"{weeks.min().year - 1}-12-01",
        f"{weeks.max().year + 1}-02-01",
        freq="MS",
    )
    midpoints = months[:-1] + (months[1:] - months[:-1]) / 2
    levels = np.asarray(SEASONALITY[profile], dtype=np.float64)[midpoints.month - 1]
    return np.asarray(
        np.interp(
            weeks.as_unit("ns").asi8.astype(np.float64),
            midpoints.as_unit("ns").asi8.astype(np.float64),
            levels,
        ),
        dtype=np.float64,
    )


def calibrate_flight_demand(
    expected: npt.NDArray[np.float64],
    weeks: pd.DatetimeIndex,
    monthly_multipliers: tuple[float, ...],
) -> npt.NDArray[np.float64]:
    """Reshape domestic expected units [product, week], preserving each annual total.

    Each week's factor averages its seven calendar-day month factors. Normalize
    against the original expected units per product and year of the stay Monday,
    including partial boundary years, after events, growth and shocks. This
    preserves pre-capacity volume; realized bookings need not be unchanged.
    """
    if expected.size == 0 or all(value == 1.0 for value in monthly_multipliers):
        return expected.copy()
    days = weeks.to_numpy()[:, None] + np.arange(7) * np.timedelta64(1, "D")
    months = pd.DatetimeIndex(days.ravel()).month.to_numpy().reshape(-1, 7)
    factors = np.asarray(monthly_multipliers, dtype=np.float64)[months - 1].mean(axis=1)
    adjusted: npt.NDArray[np.float64] = expected * factors[None, :]
    # Calendar-year loops are small; products and stay weeks remain vectorized.
    for year in weeks.year.unique():
        mask = weeks.year == year
        original_total = expected[:, mask].sum(axis=1)
        adjusted_total = adjusted[:, mask].sum(axis=1)
        scale = np.divide(
            original_total,
            adjusted_total,
            out=np.ones_like(original_total),
            where=adjusted_total > 0,
        )
        adjusted[:, mask] *= scale[:, None]
    return adjusted
