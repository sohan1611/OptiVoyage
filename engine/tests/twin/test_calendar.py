from datetime import date

import pandas as pd
import pytest

from optivoyage.twin.calendar import build_calendar


def test_diwali_and_nyepi() -> None:
    events = build_calendar(date(2026, 1, 1), date(2026, 12, 31), ["bali", "goa"])
    diwali = events.loc[events["event_id"] == "diwali-2026"].iloc[0]
    assert diwali["start_date"] == pd.Timestamp("2026-11-06")
    assert diwali["end_date"] == pd.Timestamp("2026-11-13")
    nyepi = events.loc[events["event_id"] == "nyepi-2026-bali"].iloc[0]
    assert nyepi["intensity"] == -0.60
    assert nyepi["start_date"] == pd.Timestamp("2026-03-19")


@pytest.mark.parametrize(
    ("year", "start", "end"),
    [
        (2023, "2023-01-26", "2023-01-29"),
        (2024, "2024-01-26", "2024-01-28"),
        (2026, "2026-01-24", "2026-01-26"),
        (2023, "2023-08-12", "2023-08-15"),
    ],
)
def test_derived_long_weekends(year: int, start: str, end: str) -> None:
    events = build_calendar(date(year, 1, 1), date(year, 12, 31), ["goa"])
    weekend = events.loc[events["event_id"] == f"long-weekend-{start}"].iloc[0]
    assert weekend["start_date"] == pd.Timestamp(start)
    assert weekend["end_date"] == pd.Timestamp(end)
    assert weekend["intensity"] == 0.25
    assert weekend["scope"] == "all"
    assert pd.isna(weekend["scope_value"])
    weekends = events.loc[events["kind"] == "long_weekend"]
    assert not weekends.duplicated(["start_date", "end_date"]).any()


def test_date_and_destination_filtering() -> None:
    events = build_calendar(date(2026, 11, 10), date(2026, 11, 18), ["jaipur"])
    assert events["event_id"].is_unique
    assert (events["start_date"] <= pd.Timestamp("2026-11-18")).all()
    assert (events["end_date"] >= pd.Timestamp("2026-11-10")).all()
    assert set(events["scope_value"].dropna()) == {"jaipur"}
    assert "diwali-2026" in set(events["event_id"])
    assert "pushkar-fair-2026-jaipur" in set(events["event_id"])
    assert "pushkar-fair-2026-udaipur" not in set(events["event_id"])


def test_expansion_and_no_duplicate_ids() -> None:
    events = build_calendar(
        date(2023, 1, 1),
        date(2027, 12, 31),
        ["kochi", "munnar", "alleppey", "jaipur", "udaipur", "bali"],
    )
    assert events["event_id"].is_unique
    onam = events.loc[events["event_id"].str.startswith("onam-2026")]
    assert set(onam["scope_value"]) == {"kochi", "munnar", "alleppey"}
    assert (onam["start_date"] == pd.Timestamp("2026-08-22")).all()
    assert (onam["end_date"] == pd.Timestamp("2026-08-26")).all()
    assert not events["scope_value"].eq("goa").any()


def test_cross_year_windows() -> None:
    events = build_calendar(date(2027, 1, 1), date(2027, 1, 1), ["dubai", "rann_of_kutch"])
    expected = {
        "new-year-2026": ("2026-12-30", "2027-01-01"),
        "winter-school-break-2026": ("2026-12-22", "2027-01-02"),
        "dubai-shopping-festival-2026-dubai": ("2026-12-04", "2027-01-10"),
        "rann-utsav-2026-rann_of_kutch": ("2026-11-10", "2027-02-20"),
    }
    for event_id, (start, end) in expected.items():
        row = events.loc[events["event_id"] == event_id].iloc[0]
        assert row["start_date"] == pd.Timestamp(start)
        assert row["end_date"] == pd.Timestamp(end)


def test_empty_calendar_and_reversed_range() -> None:
    events = build_calendar(date(2026, 2, 2), date(2026, 2, 2), [])
    assert events.empty
    assert str(events["start_date"].dtype) == "datetime64[ns]"
    with pytest.raises(ValueError, match="start must not follow"):
        build_calendar(date(2026, 2, 3), date(2026, 2, 2), ["goa"])
