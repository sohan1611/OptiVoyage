from __future__ import annotations

import re
from datetime import date

import pandas as pd

from optivoyage.backtest.seasons import parse_season
from optivoyage.data.public.calendars import COLUMNS, india_festivals, portugal_events

ID = re.compile(r"^[a-z0-9]+(?:[-_][a-z0-9]+)*$")


def test_portugal_events_follow_the_calendar_contract() -> None:
    events = portugal_events(range(2015, 2018))
    assert list(events.columns) == COLUMNS
    assert events["event_id"].is_unique
    assert events["event_id"].map(lambda value: bool(ID.match(value))).all()
    assert (events["start_date"] <= events["end_date"]).all()
    assert set(events["kind"]) <= {"national_holiday", "long_weekend", "destination_event"}
    local = events[events["scope"] == "destination"]
    assert set(local["scope_value"]) <= {"lisbon", "algarve"}
    # Lisbon's municipal holiday (St Anthony, 13 June) is a destination event.
    st_anthony = local[(local["scope_value"] == "lisbon") & (local["start_date"].dt.month == 6)]
    assert pd.Timestamp(2016, 6, 13) in set(st_anthony["start_date"])
    national = events[events["kind"] == "national_holiday"]
    assert pd.Timestamp(2016, 12, 25) in set(national["start_date"])


def test_long_weekends_span_three_days() -> None:
    events = portugal_events([2016])
    weekends = events[events["kind"] == "long_weekend"]
    assert not weekends.empty
    assert ((weekends["end_date"] - weekends["start_date"]).dt.days == 2).all()


def test_india_festival_dates_match_published_dates() -> None:
    festivals = india_festivals(range(2015, 2028))
    diwali = set(festivals.loc[festivals["name"] == "Diwali", "start_date"].dt.date)
    holi = set(festivals.loc[festivals["name"] == "Holi", "start_date"].dt.date)
    assert {date(2016, 10, 30), date(2023, 11, 12), date(2026, 11, 8)} <= diwali
    assert {date(2016, 3, 24), date(2024, 3, 25), date(2027, 3, 22)} <= holi
    assert festivals["event_id"].map(lambda value: bool(ID.match(value))).all()


def test_parse_season_accepts_optional_destinations() -> None:
    plain = parse_season("peak:2016-08-22:2016-09-12")
    scoped = parse_season("peak:2016-08-22:2016-09-12:algarve,lisbon")
    assert plain.start == date(2016, 8, 22)
    assert scoped.destination_ids == ("algarve", "lisbon")
