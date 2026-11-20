"""Curated simulation calendar; dates are approximate scenarios, not public-holiday advice."""

from collections.abc import Sequence
from dataclasses import asdict
from datetime import date, timedelta

import pandas as pd

from optivoyage.contracts import CalendarEvents, validate
from optivoyage.domain.enums import EventKind, EventScope
from optivoyage.domain.models import CalendarEvent

# Month/day pairs are ordered 2023 through 2027, exactly as the simulation brief.
_HOLIDAYS = (
    ("republic-day", "Republic Day", EventKind.NATIONAL_HOLIDAY, 0.15, ("01-26",) * 5),
    ("holi", "Holi", EventKind.FESTIVAL, 0.25, ("03-08", "03-25", "03-14", "03-04", "03-22")),
    (
        "good-friday",
        "Good Friday",
        EventKind.FESTIVAL,
        0.20,
        ("04-07", "03-29", "04-18", "04-03", "03-26"),
    ),
    (
        "eid-al-fitr",
        "Eid al-Fitr",
        EventKind.FESTIVAL,
        0.20,
        ("04-22", "04-11", "03-31", "03-20", "03-10"),
    ),
    ("independence-day", "Independence Day", EventKind.NATIONAL_HOLIDAY, 0.15, ("08-15",) * 5),
    (
        "raksha-bandhan",
        "Raksha Bandhan",
        EventKind.FESTIVAL,
        0.10,
        ("08-30", "08-19", "08-09", "08-28", "08-17"),
    ),
    (
        "janmashtami",
        "Janmashtami",
        EventKind.FESTIVAL,
        0.10,
        ("09-07", "08-26", "08-16", "09-04", "08-25"),
    ),
    (
        "ganesh-chaturthi",
        "Ganesh Chaturthi",
        EventKind.FESTIVAL,
        0.15,
        ("09-19", "09-07", "08-27", "09-14", "09-04"),
    ),
    ("gandhi-jayanti", "Gandhi Jayanti", EventKind.NATIONAL_HOLIDAY, 0.15, ("10-02",) * 5),
)
_DUSSEHRA = ("10-24", "10-12", "10-02", "10-20", "10-09")
_DIWALI = ("11-12", "10-31", "10-20", "11-08", "10-29")
_ONAM = (
    ("08-25", "08-29"),
    ("09-11", "09-15"),
    ("09-01", "09-05"),
    ("08-22", "08-26"),
    ("09-10", "09-14"),
)
_CARNIVAL = (
    ("02-18", "02-21"),
    ("02-10", "02-13"),
    ("03-01", "03-04"),
    ("02-14", "02-17"),
    ("02-06", "02-09"),
)
_LITERATURE = (
    ("01-19", "01-23"),
    ("02-01", "02-05"),
    ("01-30", "02-03"),
    ("01-15", "01-19"),
    ("01-21", "01-25"),
)
_PUSHKAR = (
    ("11-20", "11-27"),
    ("11-09", "11-15"),
    ("10-30", "11-05"),
    ("11-17", "11-24"),
    ("11-06", "11-14"),
)
_NYEPI = ("03-22", "03-11", "03-29", "03-19", "03-08")
_DUBAI = (("12-15", "01-28"), ("12-06", "01-12"), ("12-05", "01-11"), ("12-04", "01-10"))
_GRAND_PRIX = (("09-15", "09-17"), ("09-20", "09-22"), ("10-03", "10-05"), ("10-09", "10-11"))


def build_calendar(start: date, end: date, destinations: Sequence[str]) -> pd.DataFrame:
    """Return validated inclusive event windows overlapping [start, end].

    Dates cover curated 2023-2027 scenarios. Annual cross-year windows also include
    the preceding season so January 2023 is covered. Destination events expand to
    selected destinations only; global events appear once and retain scope=all.
    """
    if start > end:
        raise ValueError("Calendar start must not follow end")
    selected = set(destinations)
    events: list[CalendarEvent] = []
    weekend_spans: set[tuple[date, date]] = set()

    def add(
        slug: str,
        name: str,
        kind: EventKind,
        intensity: float,
        first: date,
        last: date,
        targets: tuple[str, ...] = (),
    ) -> None:
        if first > end or last < start:
            return
        if targets:
            for destination in targets:
                if destination in selected:
                    events.append(
                        CalendarEvent(
                            f"{slug}-{first.year}-{destination}",
                            name,
                            kind,
                            first,
                            last,
                            EventScope.DESTINATION,
                            destination,
                            intensity,
                        )
                    )
        else:
            events.append(
                CalendarEvent(
                    f"{slug}-{first.year}",
                    name,
                    kind,
                    first,
                    last,
                    EventScope.ALL,
                    None,
                    intensity,
                )
            )

    # Derive bridges from the complete single-day list before overlap filtering.
    for i, year in enumerate(range(2023, 2028)):
        for slug, name, kind, intensity, dates in _HOLIDAYS:
            day = date.fromisoformat(f"{year}-{dates[i]}")
            add(slug, name, kind, intensity, day, day)
            offsets = {0: (-2, 0), 1: (-3, 0), 3: (0, 3), 4: (0, 2)}
            if day.weekday() in offsets:
                lo, hi = offsets[day.weekday()]
                weekend_spans.add((day + timedelta(days=lo), day + timedelta(days=hi)))
        dussehra = date.fromisoformat(f"{year}-{_DUSSEHRA[i]}")
        add(
            "dussehra", "Dussehra", EventKind.FESTIVAL, 0.35, dussehra - timedelta(days=4), dussehra
        )
        add(
            "durga-puja",
            "Durga Puja",
            EventKind.DESTINATION_EVENT,
            0.70,
            dussehra - timedelta(days=4),
            dussehra,
            ("kolkata",),
        )
        diwali = date.fromisoformat(f"{year}-{_DIWALI[i]}")
        add(
            "diwali",
            "Diwali",
            EventKind.FESTIVAL,
            0.60,
            diwali - timedelta(days=2),
            diwali + timedelta(days=5),
        )
        add(
            "christmas",
            "Christmas",
            EventKind.FESTIVAL,
            0.50,
            date(year, 12, 24),
            date(year, 12, 26),
        )
        add(
            "summer-school-vacation",
            "Summer school vacation",
            EventKind.SCHOOL_VACATION,
            0.30,
            date(year, 5, 15),
            date(year, 6, 30),
        )
        for slug, name, intensity, windows, targets in (
            ("onam", "Onam", 0.40, _ONAM, ("kochi", "munnar", "alleppey")),
            ("goa-carnival", "Goa Carnival", 0.35, _CARNIVAL, ("goa",)),
            (
                "jaipur-literature-festival",
                "Jaipur Literature Festival",
                0.30,
                _LITERATURE,
                ("jaipur",),
            ),
            ("pushkar-fair", "Pushkar Fair", 0.30, _PUSHKAR, ("jaipur", "udaipur")),
        ):
            first_md, last_md = windows[i]
            add(
                slug,
                name,
                EventKind.DESTINATION_EVENT,
                intensity,
                date.fromisoformat(f"{year}-{first_md}"),
                date.fromisoformat(f"{year}-{last_md}"),
                targets,
            )
        if year <= 2026:
            add(
                "sunburn-festival",
                "Sunburn Festival",
                EventKind.DESTINATION_EVENT,
                0.60,
                date(year, 12, 28),
                date(year, 12, 30),
                ("goa",),
            )
            first_md, last_md = _DUBAI[i]
            add(
                "dubai-shopping-festival",
                "Dubai Shopping Festival",
                EventKind.DESTINATION_EVENT,
                0.45,
                date.fromisoformat(f"{year}-{first_md}"),
                date.fromisoformat(f"{year + 1}-{last_md}"),
                ("dubai",),
            )
            first_md, last_md = _GRAND_PRIX[i]
            add(
                "singapore-grand-prix",
                "Singapore Grand Prix",
                EventKind.DESTINATION_EVENT,
                0.50,
                date.fromisoformat(f"{year}-{first_md}"),
                date.fromisoformat(f"{year}-{last_md}"),
                ("singapore",),
            )
        add(
            "songkran",
            "Songkran",
            EventKind.DESTINATION_EVENT,
            0.35,
            date(year, 4, 13),
            date(year, 4, 15),
            ("bangkok", "phuket"),
        )
        nyepi = date.fromisoformat(f"{year}-{_NYEPI[i]}")
        add(
            "nyepi",
            "Nyepi, day of silence",
            EventKind.DESTINATION_EVENT,
            -0.60,
            nyepi,
            nyepi,
            ("bali",),
        )

    for year in range(2022, 2028):
        add(
            "new-year",
            "New Year",
            EventKind.FESTIVAL,
            0.60,
            date(year, 12, 30),
            date(year + 1, 1, 1),
        )
        add(
            "winter-school-break",
            "Winter school break",
            EventKind.SCHOOL_VACATION,
            0.20,
            date(year, 12, 22),
            date(year + 1, 1, 2),
        )
        add(
            "rann-utsav",
            "Rann Utsav",
            EventKind.DESTINATION_EVENT,
            0.40,
            date(year, 11, 10),
            date(year + 1, 2, 20),
            ("rann_of_kutch",),
        )

    for first, last in sorted(weekend_spans):
        if first <= end and last >= start:
            events.append(
                CalendarEvent(
                    f"long-weekend-{first.isoformat()}",
                    "Long weekend",
                    EventKind.LONG_WEEKEND,
                    first,
                    last,
                    EventScope.ALL,
                    None,
                    0.25,
                )
            )
    frame = pd.DataFrame(
        [asdict(event) for event in events], columns=list(CalendarEvents.to_schema().columns)
    )
    return validate("calendar_events", frame).sort_values(
        ["start_date", "event_id"],
        ignore_index=True,
    )
