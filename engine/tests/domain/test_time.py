"""Decision-clock deadlines for weekly supplier quotes."""

from datetime import date

import pytest

from optivoyage.domain.time import deadline_status, order_deadline


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (16, "expired"),
        (20, "due_today"),
        (21, "due_this_week"),
        (24, "due_this_week"),
        (26, "due_this_week"),
        (27, "upcoming"),
        (30, "upcoming"),
    ],
)
def test_deadline_status_at_decision_date(day: int, expected: str) -> None:
    assert deadline_status(date(2026, 11, day), date(2026, 11, 20)) == expected


def test_expiry_monday_is_orderable_through_sunday() -> None:
    deadline = order_deadline(date(2026, 11, 16))
    assert deadline == date(2026, 11, 22)
    assert deadline_status(deadline, date(2026, 11, 20)) == "due_this_week"
    assert deadline_status(deadline, date(2026, 11, 22)) == "due_today"
    assert deadline_status(deadline, date(2026, 11, 23)) == "expired"
