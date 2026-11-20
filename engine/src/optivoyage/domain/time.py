"""ISO-week helpers; week-valued columns use timezone-naive midnight Mondays."""

from datetime import date, datetime
from typing import cast

import pandas as pd


def week_start(d: date | datetime | pd.Timestamp | str) -> pd.Timestamp:
    """Return the Monday containing d, normalized to timezone-naive midnight."""
    value = pd.Timestamp(d)
    if pd.isna(value):
        raise ValueError("A week requires a non-missing date")
    if value.tzinfo is not None:
        value = value.tz_localize(None)
    return cast(pd.Timestamp, value.normalize() - pd.Timedelta(days=value.weekday()))


def weeks_between(
    a: date | datetime | pd.Timestamp | str, b: date | datetime | pd.Timestamp | str
) -> pd.DatetimeIndex:
    """Return inclusive Mondays of weeks containing a and b; reversed ranges are empty."""
    return pd.date_range(week_start(a), week_start(b), freq="W-MON").as_unit("ns")
