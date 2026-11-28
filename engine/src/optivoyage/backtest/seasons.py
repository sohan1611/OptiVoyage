"""Season windows use Monday travel dates, inclusively.

Diwali is the Monday containing the calendar's Diwali festival plus/minus one
week (three travel weeks). Christmas selects Mondays starting December 18
through January 7 of the following year. Summer selects Mondays starting May 1
through June 15. Decisions default to twelve weeks before the first travel Monday.
A window requires a full prior year of observed stays (every travel Monday
minus 52 weeks on or after the history start, so the last-year baselines have
data), at least 26 history weeks before the decision, a decision on or before
the dataset's as-of date and all travel weeks within the simulated interval.
"""

from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from optivoyage.backtest.models import (
    DEFAULT_DECISION_LEAD_WEEKS,
    Season,
    SeasonId,
    SeasonSpec,
    validate_decision_lead,
)
from optivoyage.data.store import DatasetStore
from optivoyage.domain.time import week_start


@dataclass(frozen=True, slots=True)
class SeasonWindow:
    """Inclusive travel Mondays and the exclusive observation cutoff for a season."""

    season: Season
    weeks: tuple[pd.Timestamp, ...]
    decision_date: pd.Timestamp


def season_window(
    season: Season, calendar: pd.DataFrame, decision_lead_weeks: int = DEFAULT_DECISION_LEAD_WEEKS
) -> SeasonWindow:
    """Resolve a season from the public calendar, using Monday-start windows."""
    validate_decision_lead(decision_lead_weeks)
    lead = pd.Timedelta(weeks=decision_lead_weeks)
    if isinstance(season, SeasonSpec):
        dates = pd.date_range(season.start, season.end, freq="W-MON")
        mondays = tuple(pd.Timestamp(value).as_unit("ns") for value in dates)
        return SeasonWindow(season, mondays, mondays[0] - lead)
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
    return SeasonWindow(season, mondays, mondays[0] - lead)


def parse_season(value: str) -> SeasonSpec:
    """Parse NAME:START:END[:DEST1,DEST2], START/END inclusive ISO Monday travel dates.

    The optional fourth part scopes the season to destination IDs, so a window found on
    one dataset version can be replayed exactly on another.
    """
    parts = value.split(":")
    if len(parts) not in (3, 4):
        raise ValueError(
            "Use --season NAME:START:END[:DESTINATIONS] with ISO Monday dates YYYY-MM-DD"
        )
    try:
        start, end = date.fromisoformat(parts[1]), date.fromisoformat(parts[2])
        if len(parts) == 4:
            destinations = tuple(item for item in parts[3].split(",") if item)
            if not destinations:
                raise ValueError("destination list is empty")
            return SeasonSpec(parts[0], start, end, destinations)
        return SeasonSpec(parts[0], start, end)
    except ValueError as exc:
        raise ValueError(f"Invalid season {value!r}: {exc}") from exc


def _calendar_seasons(store: DatasetStore, calendar: pd.DataFrame) -> tuple[SeasonSpec, ...]:
    destinations = store.table("destinations")
    seasons = []
    for event in calendar.sort_values(["start_date", "event_id"]).itertuples(index=False):
        scope: tuple[str, ...] = ()
        if event.scope == "destination":
            scope = (str(event.scope_value),)
        elif event.scope == "region":
            scope = tuple(
                sorted(
                    destinations.loc[
                        destinations["region"].eq(event.scope_value), "destination_id"
                    ].tolist()
                )
            )
            if not scope:
                continue
        seasons.append(
            SeasonSpec(
                f"calendar-{event.event_id}",
                week_start(event.start_date).date(),
                week_start(event.end_date).date(),
                scope,
            )
        )
    return tuple(seasons)


def _peak_seasons(
    store: DatasetStore, decision_lead_weeks: int = DEFAULT_DECISION_LEAD_WEEKS
) -> tuple[SeasonSpec, ...]:
    """Select a four-week peak per destination/year from visible 52-week-lagged bookings."""
    validate_decision_lead(decision_lead_weeks)
    lead = pd.Timedelta(weeks=decision_lead_weeks)
    bookings = store.table("bookings")
    products = store.table("products")[["product_id", "destination_id"]]
    facts = bookings.merge(products, on="product_id", validate="many_to_one")
    start = week_start(store.config.history_start)
    as_of = pd.Timestamp(store.config.as_of)
    # A source ending partway through a week cannot supply a completed outcome for that week.
    completed_end = week_start(as_of)
    if as_of.day_of_week != 6:
        completed_end -= pd.Timedelta(weeks=1)
    end = min(completed_end, week_start(store.config.horizon_end))
    facts = facts.loc[facts["booking_week"].le(as_of) & facts["stay_week"].le(end)]
    seasons = []
    for destination, group in facts.groupby("destination_id", sort=True, observed=True):
        weekly = group.groupby("stay_week")["units"].sum()
        for year in range(start.year + 1, end.year + 1):
            candidates = pd.date_range(f"{year}-01-01", f"{year}-12-31", freq="W-MON")
            candidates = candidates[
                (candidates >= start + pd.Timedelta(weeks=52))
                & (candidates - lead >= start + pd.Timedelta(weeks=26))
                & (candidates + pd.Timedelta(weeks=3 - 52) < candidates - lead)
                & (candidates + pd.Timedelta(weeks=3) <= end)
                & ((candidates + pd.Timedelta(weeks=3)).year == year)
            ]
            score = np.zeros(len(candidates), dtype=np.float64)
            covered = np.ones(len(candidates), dtype=np.bool_)
            for offset in range(4):
                travel = candidates + pd.Timedelta(weeks=offset)
                prior = travel - pd.Timedelta(weeks=52)
                values = weekly.reindex(prior).to_numpy(dtype=np.float64)
                covered &= np.isfinite(values) & travel.isin(weekly.index)
                score += np.nan_to_num(values, nan=0.0)
            eligible = np.flatnonzero(covered & (score > 0))
            if not len(eligible):
                continue
            # Dates are sorted, so an equal-score tie selects the earliest window.
            first = candidates[eligible[np.argmax(score[eligible])]]
            seasons.append(
                SeasonSpec(
                    f"peak-{destination}-{year}",
                    first.date(),
                    (first + pd.Timedelta(weeks=3)).date(),
                    (str(destination),),
                )
            )
    return tuple(sorted(seasons, key=lambda s: (s.start, s.name)))


def supported_seasons(
    store: DatasetStore, *, decision_lead_weeks: int = DEFAULT_DECISION_LEAD_WEEKS
) -> tuple[Season, ...]:
    """Keep preset season IDs identical; derive imported calendar or prior-year peak windows.

    Imports use calendar event dates/scopes when supplied. Without events, select
    one four-week window per destination/year by maximum gross room/seat units
    in the corresponding 52-week-earlier window, breaking ties by earliest date.
    Every selected week and prior-year week must have observations. Selection
    uses prior-year stays that completed before the decision.
    """
    validate_decision_lead(decision_lead_weeks)
    candidates: tuple[Season, ...] = tuple(SeasonId)
    if store.manifest.get("dataset_type") == "imported":
        calendar = store.table("calendar_events")
        candidates = (
            _calendar_seasons(store, calendar)
            if not calendar.empty
            else _peak_seasons(store, decision_lead_weeks)
        )
    supported: list[Season] = []
    for season in candidates:
        try:
            resolve_seasons(store, (season,), decision_lead_weeks=decision_lead_weeks)
        except ValueError:
            continue
        supported.append(season)
    return tuple(supported)


def resolve_seasons(
    store: DatasetStore,
    seasons: tuple[Season, ...],
    *,
    decision_lead_weeks: int = DEFAULT_DECISION_LEAD_WEEKS,
) -> tuple[SeasonWindow, ...]:
    """Validate every requested window up front and name all unsupported season IDs."""
    validate_decision_lead(decision_lead_weeks)
    calendar = store.table("calendar_events")
    start, end = week_start(store.config.history_start), week_start(store.config.horizon_end)
    windows = []
    unavailable = []
    for season in seasons:
        try:
            window = season_window(season, calendar, decision_lead_weeks)
        except ValueError:
            unavailable.append(season.value)
            continue
        if (
            window.decision_date - start < pd.Timedelta(weeks=26)
            or window.weeks[0] - pd.Timedelta(weeks=52) < start
            or window.weeks[-1] > end
            or window.decision_date > week_start(store.config.as_of)
            or (
                isinstance(season, SeasonSpec)
                and window.weeks[-1] + pd.Timedelta(days=6) > pd.Timestamp(store.config.as_of)
            )
        ):
            unavailable.append(season.value)
        else:
            windows.append(window)
    if unavailable:
        raise ValueError("Unavailable seasons: " + ", ".join(unavailable))
    scoped = {
        value
        for season in seasons
        if isinstance(season, SeasonSpec)
        for value in season.destination_ids
    }
    if scoped:
        unknown = scoped - set(store.table("destinations")["destination_id"])
        if unknown:
            raise ValueError(f"Unknown season destination IDs: {sorted(unknown)}")
    return tuple(windows)
