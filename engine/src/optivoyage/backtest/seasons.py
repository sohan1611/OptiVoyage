"""Season windows use Monday travel dates, inclusively.

Diwali is the Monday containing the calendar's Diwali festival plus/minus one
week (three travel weeks). Christmas selects Mondays starting December 18
through January 7 of the following year. Summer selects Mondays starting May 1
through June 15. Decisions occur eight weeks before the first travel Monday.
A window requires a full prior year of observed stays (every travel Monday
minus 52 weeks on or after the history start, so the last-year baselines have
data), at least 26 history weeks before the decision, a decision on or before
the dataset's as-of date and all travel weeks within the simulated interval.
"""

from dataclasses import dataclass

import pandas as pd

from optivoyage.backtest.models import SeasonId
from optivoyage.data.store import DatasetStore
from optivoyage.domain.time import week_start


@dataclass(frozen=True, slots=True)
class SeasonWindow:
    """Inclusive travel Mondays and the exclusive observation cutoff for a season."""

    season: SeasonId
    weeks: tuple[pd.Timestamp, ...]
    decision_date: pd.Timestamp


def season_window(season: SeasonId, calendar: pd.DataFrame) -> SeasonWindow:
    """Resolve a season from the public calendar, using Monday-start windows."""
    name, year_text = season.value.rsplit("_", 1)
    year = int(year_text)
    if name == "diwali":
        events = calendar.loc[
            calendar["name"].str.casefold().eq("diwali")
            & calendar["start_date"].dt.year.eq(year)
            & calendar["kind"].eq("festival")
        ]
        if events.empty:
            raise ValueError(f"Unavailable seasons: {season.value} (no Diwali calendar event)")
        center = week_start(events["start_date"].min())
        weeks = pd.date_range(center - pd.Timedelta(weeks=1), periods=3, freq="W-MON")
    elif name == "christmas":
        weeks = pd.date_range(f"{year}-12-18", f"{year + 1}-01-07", freq="W-MON")
    else:
        weeks = pd.date_range(f"{year}-05-01", f"{year}-06-15", freq="W-MON")
    mondays = tuple(pd.Timestamp(value).as_unit("ns") for value in weeks)
    return SeasonWindow(season, mondays, mondays[0] - pd.Timedelta(weeks=8))


def supported_seasons(store: DatasetStore) -> tuple[SeasonId, ...]:
    """Return the season IDs this dataset can backtest, in contract order."""
    supported = []
    for season in SeasonId:
        try:
            resolve_seasons(store, (season,))
        except ValueError:
            continue
        supported.append(season)
    return tuple(supported)


def resolve_seasons(store: DatasetStore, seasons: tuple[SeasonId, ...]) -> tuple[SeasonWindow, ...]:
    """Validate every requested window up front and name all unsupported season IDs."""
    calendar = store.table("calendar_events")
    start, end = week_start(store.config.history_start), week_start(store.config.horizon_end)
    windows = []
    unavailable = []
    for season in seasons:
        try:
            window = season_window(season, calendar)
        except ValueError:
            unavailable.append(season.value)
            continue
        if (
            window.decision_date - start < pd.Timedelta(weeks=26)
            or window.weeks[0] - pd.Timedelta(weeks=52) < start
            or window.weeks[-1] > end
            or window.decision_date > week_start(store.config.as_of)
        ):
            unavailable.append(season.value)
        else:
            windows.append(window)
    if unavailable:
        raise ValueError("Unavailable seasons: " + ", ".join(unavailable))
    return tuple(windows)
