"""ISO-week helpers; week-valued columns use timezone-naive midnight Mondays."""

from datetime import date, datetime, timedelta
from typing import Literal, cast

import pandas as pd

type DeadlineStatus = Literal["expired", "due_today", "due_this_week", "upcoming"]


def order_deadline(buy_by: date) -> date:
    """Return the Sunday ending the weekly decision window for an expiry Monday."""
    return buy_by + timedelta(days=6)


def deadline_status(deadline: date, as_of: date) -> DeadlineStatus:
    """Classify the calendar deadline against the decision date; due this week spans six days."""
    days = (deadline - as_of).days
    if days < 0:
        return "expired"
    if days == 0:
        return "due_today"
    return "due_this_week" if days <= 6 else "upcoming"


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
