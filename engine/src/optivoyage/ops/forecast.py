"""Comparable completed-stay pickup profiles, without any hidden data access."""

import logging
from dataclasses import dataclass

import numpy as np
import pandas as pd

from optivoyage.data.store import DatasetStore
from optivoyage.ops.models import PickupPoint, Record

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class PickupProfile(Record):
    """Normalized historical on-books P25/P50/P75 fractions, indexed by whole-week lead."""

    fractions: tuple[tuple[float, ...], ...]

    def point(self, lead: int, original_p50: float, on_books: int) -> PickupPoint:
        """Blend original unit demand with multiplicative pickup evidence as lead falls.

        The median elapsed fraction is the evidence weight. One-unit smoothing
        protects zero early pickup, and a [0.1,5] ratio bounds sparse-history noise.
        Bookings on hand refer to the uncensored revealed market, not own sales.
        """
        q25, q50, q75 = self.fractions[min(lead, len(self.fractions) - 1)]
        ratio = float(np.clip((on_books + 1) / (original_p50 * q50 + 1), 0.1, 5))
        demand = max(float(on_books), original_p50 * (1 - q50 + q50 * ratio))
        return PickupPoint(
            lead,
            on_books,
            original_p50 * q25,
            original_p50 * q50,
            original_p50 * q75,
            demand,
        )

    def elapsed(self, lead: int) -> float:
        """Return the historical median share booked by this lead, in [0,1]."""
        return self.fractions[min(lead, len(self.fractions) - 1)][1]


def fit_pickup_profiles(
    store: DatasetStore, *, max_lead: int
) -> dict[tuple[str, str], PickupProfile]:
    """Fit dimensionless local profiles from completed public stays, pooled by kind.

    Each completed product/stay is an exposure, including zero pickup at early
    leads. Destination/kind pools use kind fallback when fewer than eight stays
    are available. Net cumulative bookings are normalized by final net demand.
    """
    cutoff = pd.Timestamp(store.config.as_of)
    dimensions = store.table("products")[["product_id", "destination_id", "kind"]]
    bookings = store.table("bookings")
    cancels = store.table("cancellations")
    bookings = bookings.loc[
        (bookings["booking_week"] <= cutoff) & (bookings["stay_week"] < cutoff)
    ].copy()
    cancels = cancels.loc[
        (cancels["cancel_week"] <= cutoff) & (cancels["stay_week"] < cutoff)
    ].copy()
    bookings["lead"] = (bookings["stay_week"] - bookings["booking_week"]).dt.days // 7
    cancels["lead"] = (cancels["stay_week"] - cancels["cancel_week"]).dt.days // 7
    keys = ["product_id", "stay_week"]
    final = (
        bookings.groupby(keys)["units"]
        .sum()
        .subtract(cancels.groupby(keys)["units"].sum(), fill_value=0)
        .clip(lower=0)
    )
    final = final.loc[final > 0]
    result: dict[tuple[str, str], list[tuple[float, ...]]] = {
        (str(row.destination_id), str(row.kind)): []
        for row in dimensions.drop_duplicates(["destination_id", "kind"]).itertuples(index=False)
    }
    for lead in range(max_lead + 1):
        cumulative = bookings.loc[bookings["lead"] >= lead].groupby(keys)["units"].sum()
        cancelled = cancels.loc[cancels["lead"] >= lead].groupby(keys)["units"].sum()
        share = cumulative.subtract(cancelled, fill_value=0).reindex(final.index, fill_value=0)
        share = (share / final).clip(0, 1).rename("share").reset_index()
        share = share.merge(dimensions, on="product_id", validate="many_to_one")
        local = share.groupby(["destination_id", "kind"])["share"]
        pooled = share.groupby("kind")["share"].quantile([0.25, 0.5, 0.75])
        counts = local.size().to_dict()
        quantiles = local.quantile([0.25, 0.5, 0.75])
        for key, values in result.items():
            if counts.get(key, 0) >= 8:
                row = quantiles.loc[key]
                values.append(tuple(float(v) for v in row))
            elif key[1] in pooled.index.get_level_values("kind"):
                values.append(tuple(float(v) for v in pooled.loc[key[1]]))
            else:
                if lead == 0:
                    logger.warning("No completed pickup history for %s; using uniform profile", key)
                elapsed = max(0.0, 1 - lead / max(1, max_lead))
                values.append((0.75 * elapsed, elapsed, min(1.0, 1.25 * elapsed)))
    return {key: PickupProfile(tuple(values)) for key, values in result.items()}
