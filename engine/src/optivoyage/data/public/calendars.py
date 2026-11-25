"""Public-holiday and festival calendars in the canonical ``calendar_events`` schema.

Dates come from the ``holidays`` package (python-holidays), which computes fixed and
lunar/lunisolar holidays from published government rules. Portugal events feed the
public hotel dataset; the India festival calendar is written to a versioned CSV for
India datasets and the Market Twin. All events are known well before travel, so they
are safe point-in-time features.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

COLUMNS = [
    "event_id",
    "name",
    "kind",
    "start_date",
    "end_date",
    "scope",
    "scope_value",
    "intensity",
]

# Portuguese districts that hold the two hotels' municipal holidays (ISO 3166-2:PT).
PORTUGAL_DESTINATIONS = {"lisbon": "11", "algarve": "08"}
HOLIDAY_INTENSITY = 0.5
LONG_WEEKEND_INTENSITY = 1.0

# India festivals worth modelling for travel demand, keyed by python-holidays names.
INDIA_FESTIVALS = {
    "Diwali": ("Diwali", 2.0),
    "Holi": ("Holi", 1.0),
    "Dussehra": ("Durga Puja / Dussehra", 1.5),
    "Pongal": ("Pongal", 0.8),
    "Onam": ("Onam", 0.8),
    "Eid al-Fitr": ("Eid al-Fitr", 1.0),
    "Christmas": ("Christmas", 1.5),
    "Republic Day": ("Republic Day", 0.5),
    "Independence Day": ("Independence Day", 0.5),
    "Gandhi Jayanti": ("Gandhi Jayanti", 0.5),
}


def _slug(text: str) -> str:
    """Lowercase ASCII id fragment: accents dropped, runs of other characters become '-'."""
    import re
    import unicodedata

    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")


def _long_weekend(day: date) -> tuple[date, date] | None:
    """Saturday to Monday or Friday to Sunday around a holiday on Monday or Friday."""
    if day.weekday() == 0:
        return day - timedelta(days=2), day
    if day.weekday() == 4:
        return day, day + timedelta(days=2)
    return None


def portugal_events(years: Iterable[int]) -> pd.DataFrame:
    """National holidays (scope all), district holidays per hotel destination, long weekends."""
    import holidays

    years = sorted(set(years))
    national = holidays.country_holidays("PT", years=years)
    rows: list[dict[str, object]] = []

    def add(day: date, name: str, kind: str, scope: str, value: str | None, end: date) -> None:
        intensity = LONG_WEEKEND_INTENSITY if kind == "long_weekend" else HOLIDAY_INTENSITY
        rows.append(
            {
                "event_id": f"pt-{_slug(value or 'all')}-{kind}-{day.isoformat()}-{_slug(name)}",
                "name": name,
                "kind": kind,
                "start_date": pd.Timestamp(day),
                "end_date": pd.Timestamp(end),
                "scope": scope,
                "scope_value": value,
                "intensity": intensity,
            }
        )

    for day, name in sorted(national.items()):
        add(day, name, "national_holiday", "all", None, day)
        if (window := _long_weekend(day)) is not None:
            add(window[0], f"{name} long weekend", "long_weekend", "all", None, window[1])
    for destination, district in PORTUGAL_DESTINATIONS.items():
        local = holidays.country_holidays("PT", subdiv=district, years=years)
        for day, name in sorted(local.items()):
            if day in national:
                continue
            add(day, name, "destination_event", "destination", destination, day)
            if (window := _long_weekend(day)) is not None:
                add(
                    window[0],
                    f"{name} long weekend",
                    "long_weekend",
                    "destination",
                    destination,
                    window[1],
                )
    frame = pd.DataFrame(rows, columns=COLUMNS).drop_duplicates("event_id")
    return frame.sort_values(["start_date", "event_id"], ignore_index=True)


def india_festivals(years: Iterable[int]) -> pd.DataFrame:
    """Major Indian festivals and national days, one row per occurrence."""
    import holidays

    calendar = holidays.country_holidays("IN", years=sorted(set(years)))
    rows: list[dict[str, object]] = []
    for day, raw_names in sorted(calendar.items()):
        for raw in str(raw_names).split("; "):
            match = next((v for k, v in INDIA_FESTIVALS.items() if raw.startswith(k)), None)
            if match is None:
                continue
            name, intensity = match
            rows.append(
                {
                    "event_id": f"in-festival-{day.isoformat()}-{_slug(name)}",
                    "name": name,
                    "kind": "festival"
                    if "Day" not in name and name != "Gandhi Jayanti"
                    else "national_holiday",
                    "start_date": pd.Timestamp(day),
                    "end_date": pd.Timestamp(day),
                    "scope": "all",
                    "scope_value": None,
                    "intensity": intensity,
                }
            )
    frame = pd.DataFrame(rows, columns=COLUMNS).drop_duplicates("event_id")
    return frame.sort_values(["start_date", "event_id"], ignore_index=True)


def write_india_csv(path: Path, years: Iterable[int] = range(2015, 2028)) -> Path:
    """Write the versioned India festival calendar with its source on every row."""
    from importlib.metadata import version

    frame = india_festivals(years)
    frame["source"] = f"python-holidays {version('holidays')} (IN government holiday rules)"
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False, date_format="%Y-%m-%d")
    return path
