"""The sole hidden-access boundary: return facts for one revealed event week."""

import hashlib
from datetime import date
from math import floor

import numpy as np
import pandas as pd
from scipy.special import expit

from optivoyage.data.store import DatasetStore

EVENTS = {
    "bookings": "booking_week",
    "cancellations": "cancel_week",
    "rate_quotes": "quote_week",
    "allotment_offers": "offer_week",
}
RESALE_DEPTH_SHARE = 0.2
RESALE_FILL_PROBABILITY = 0.65


class MarketReveal:
    """Cache weekly partitions privately; consumers receive only the requested week's facts.

    Opening and reading hidden tables happens exclusively here. No hidden ground
    truth, product parameters or unrevealed aggregates leave this component.
    """

    def __init__(self, store: DatasetStore) -> None:
        hidden = DatasetStore.open(
            store.path.parent.parent, store.path.name, allow_hidden=True, validate=store.validate
        )
        self._parameters = {
            str(row.product_id): (float(row.conv_ref), float(row.price_elasticity))
            for row in hidden.hidden("product_params").itertuples(index=False)
        }
        self._visible: date | None = None
        self._weeks: dict[str, dict[date, pd.DataFrame]] = {}
        self._empty: dict[str, pd.DataFrame] = {}
        for name, event in EVENTS.items():
            frame = hidden.hidden(f"future_{name}")
            self._empty[name] = frame.iloc[:0].copy()
            self._weeks[name] = {
                pd.Timestamp(week).date(): rows.reset_index(drop=True)
                for week, rows in frame.groupby(event, sort=False)
            }
        self._demand: dict[date, dict[tuple[str, date], tuple[int, float, float]]] = {}
        for week, bookings in self._weeks["bookings"].items():
            quotes = self._weeks["rate_quotes"].get(week, self._empty["rate_quotes"])
            rows = bookings.merge(
                quotes[["product_id", "stay_week", "market_rate"]],
                on=["product_id", "stay_week"],
                validate="one_to_one",
            )
            if len(rows) != len(bookings):
                raise ValueError(f"Bookings on {week} require matching revealed market quotes")
            self._demand[week] = {
                (str(row.product_id), pd.Timestamp(row.stay_week).date()): (
                    int(row.units),
                    float(row.avg_price),
                    float(row.market_rate),
                )
                for row in rows.itertuples(index=False)
            }

    def reveal(self, week: date) -> dict[str, pd.DataFrame]:
        """Return copies of only one week's bookings, cancellations, quotes and offers."""
        self._visible = week
        return {
            name: weeks.get(week, self._empty[name]).copy() for name, weeks in self._weeks.items()
        }

    def booking_units(
        self, week: date, product_id: str, travel_week: date, price: float, rounding: float
    ) -> int:
        """Realize units at an executed INR price using the twin's private conversion law.

        Only the revealed week's accepted bookings and their actual average price
        form the reference. No fitted policy coefficient or unrevealed demand is
        used, and no hidden coefficient leaves this boundary.
        """
        if week != self._visible:
            raise ValueError("Booking execution requires the currently revealed week")
        row = self._demand.get(week, {}).get((product_id, travel_week))
        if row is None:
            return 0
        units, reference_price, rate = row
        conversion, elasticity = self._parameters[product_id]

        def probability(selling_price: float) -> float:
            return float(
                np.clip(
                    2 * conversion * expit(elasticity * (selling_price / rate / 1.10 - 1)), 0, 1
                )
            )

        adjusted = units * probability(price) / max(probability(reference_price), 1e-12)
        return max(0, floor(adjusted + rounding))

    def resale_fill(
        self,
        week: date,
        product_id: str,
        travel_week: date,
        units: int,
        seed: int,
        offset: int,
    ) -> int:
        """Fill a bounded pre-travel resale order using independent per-unit Bernoulli trials."""
        if week != self._visible or week >= travel_week:
            raise ValueError("Resale execution requires a revealed week before travel")
        row = self._demand.get(week, {}).get((product_id, travel_week))
        depth = floor((row[0] if row else 0) * RESALE_DEPTH_SHARE)
        if units < 0 or offset < 0 or units + offset > depth:
            raise ValueError("Resale order exceeds this line-week's remaining market depth")
        identity = f"resale:{product_id}:{travel_week}:{week}".encode()
        digest = int.from_bytes(hashlib.sha256(identity).digest()[:8], "little")
        rng = np.random.default_rng([seed, digest])
        trials = rng.random(offset + units)[offset:]
        return int(np.count_nonzero(trials < RESALE_FILL_PROBABILITY))
