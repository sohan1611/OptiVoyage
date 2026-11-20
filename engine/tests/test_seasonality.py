import numpy as np
import pandas as pd
import pytest

from optivoyage.twin.seasonality import SEASONALITY, weekly_seasonality


@pytest.mark.parametrize("profile", SEASONALITY)
def test_monthly_total(profile: str) -> None:
    values = SEASONALITY[profile]
    assert len(values) == 12
    assert sum(values) == pytest.approx(12.0, abs=1e-9)


@pytest.mark.parametrize("year", [2024, 2026])
@pytest.mark.parametrize("profile", SEASONALITY)
def test_weekly_annual_mean(profile: str, year: int) -> None:
    weeks = pd.date_range(f"{year}-01-01", f"{year}-12-31", freq="W-MON")
    values = weekly_seasonality(profile, weeks)
    assert values.shape == (len(weeks),)
    assert values.dtype == np.float64
    assert values.mean() == pytest.approx(1.0, abs=0.03)


@pytest.mark.parametrize("profile", SEASONALITY)
def test_weekly_changes_respect_monthly_profile(profile: str) -> None:
    monthly = np.asarray(SEASONALITY[profile], dtype=np.float64)
    monthly_differences = np.abs(np.roll(monthly, -1) - monthly)
    bound = 0.26 * monthly_differences.max() + 1e-9
    weeks = pd.date_range("2026-01-01", "2027-01-31", freq="W-MON")
    values = weekly_seasonality(profile, weeks)
    differences = np.abs(np.diff(values))
    assert differences.max() <= bound

    last_december = np.flatnonzero((weeks.year == 2026) & (weeks.month == 12))[-1]
    first_january = np.flatnonzero((weeks.year == 2027) & (weeks.month == 1))[0]
    assert first_january == last_december + 1
    assert abs(values[first_january] - values[last_december]) <= bound


@pytest.mark.parametrize("profile", SEASONALITY)
def test_periodic_linear_month_midpoints_and_continuity(profile: str) -> None:
    months = pd.date_range("2025-12-01", "2027-02-01", freq="MS")
    midpoints = months[:-1] + (months[1:] - months[:-1]) / 2
    expected = np.asarray(SEASONALITY[profile])[midpoints.month - 1]
    np.testing.assert_allclose(weekly_seasonality(profile, midpoints), expected)
    for boundary in pd.date_range("2026-01-01", "2027-01-01", freq="MS"):
        near = pd.DatetimeIndex(
            [boundary - pd.Timedelta(seconds=1), boundary + pd.Timedelta(seconds=1)]
        )
        assert abs(np.diff(weekly_seasonality(profile, near))[0]) < 1e-5


def test_empty_unknown_and_missing_dates() -> None:
    assert weekly_seasonality("beach_india", pd.DatetimeIndex([])).size == 0
    with pytest.raises(ValueError, match="Unknown seasonality"):
        weekly_seasonality("unknown", pd.DatetimeIndex([]))
    with pytest.raises(ValueError, match="non-missing"):
        weekly_seasonality("beach_india", pd.DatetimeIndex([pd.NaT]))
