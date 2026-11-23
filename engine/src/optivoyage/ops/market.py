"""The sole hidden-access boundary: return facts for one revealed event week."""

from datetime import date

import pandas as pd

from optivoyage.data.store import DatasetStore

EVENTS = {
    "bookings": "booking_week",
    "cancellations": "cancel_week",
    "rate_quotes": "quote_week",
    "allotment_offers": "offer_week",
}


class MarketReveal:
    """Cache weekly partitions privately; consumers receive only the requested week's facts.

    Opening and reading hidden tables happens exclusively here. No hidden ground
    truth, product parameters or unrevealed aggregates leave this component.
    """

    def __init__(self, store: DatasetStore) -> None:
        hidden = DatasetStore.open(
            store.path.parent.parent, store.path.name, allow_hidden=True, validate=store.validate
        )
        self._weeks: dict[str, dict[date, pd.DataFrame]] = {}
        self._empty: dict[str, pd.DataFrame] = {}
        for name, event in EVENTS.items():
            frame = hidden.hidden(f"future_{name}")
            self._empty[name] = frame.iloc[:0].copy()
            self._weeks[name] = {
                pd.Timestamp(week).date(): rows.reset_index(drop=True)
                for week, rows in frame.groupby(event, sort=False)
            }

    def reveal(self, week: date) -> dict[str, pd.DataFrame]:
        """Return copies of only one week's bookings, cancellations, quotes and offers."""
        return {
            name: weeks.get(week, self._empty[name]).copy() for name, weeks in self._weeks.items()
        }
