"""Transport adaptation of the shared observed-only pickup estimator."""

import pandas as pd

from optivoyage.data.store import DatasetStore
from optivoyage.demand.remaining import PickupProfile, fit_pickup_profiles
from optivoyage.ops.models import PickupPoint

__all__ = ["PickupProfile", "fit_pickup_profiles", "pickup_point"]


def fit_price_support(store: DatasetStore) -> dict[tuple[str, str], tuple[float, float]]:
    """Return observed P05/P95 relative-price support by destination/kind.

    Only completed stays with visible booking and quote weeks enter the sample.
    A constant-price sample identifies no actionable price interval; unsupported
    segments cannot justify new price-sensitive purchases or repricing.
    """
    cutoff = pd.Timestamp(store.config.as_of)
    bookings = store.table("bookings")
    quotes = store.table("rate_quotes")
    rows = (
        bookings.loc[
            (bookings["stay_week"] < cutoff)
            & (bookings["booking_week"] <= cutoff)
            & (bookings["units"] > 0)
        ]
        .merge(
            quotes.loc[quotes["quote_week"] <= cutoff].rename(
                columns={"quote_week": "booking_week"}
            ),
            on=["product_id", "stay_week", "booking_week"],
            validate="one_to_one",
        )
        .merge(
            store.table("products")[["product_id", "destination_id", "kind"]],
            on="product_id",
            validate="many_to_one",
        )
    )
    rows["relative"] = rows["avg_price"] / rows["market_rate"]
    bounds = rows.groupby(["destination_id", "kind"])["relative"].quantile([0.05, 0.95]).unstack()
    return {
        (str(destination), str(kind)): (float(row[0.05]), float(row[0.95]))
        for (destination, kind), row in bounds.iterrows()
    }


def pickup_point(profile: PickupProfile, lead: int, total: float, on_books: int) -> PickupPoint:
    """Return pickup bands and final net demand from the shared remaining estimator."""
    lower, share, upper = profile.fractions[min(lead, len(profile.fractions) - 1)]
    return PickupPoint(
        lead,
        on_books,
        total * lower,
        total * share,
        total * upper,
        on_books + profile.remaining(lead, total, on_books),
    )
