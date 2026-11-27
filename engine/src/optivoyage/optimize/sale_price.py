"""Expected retail prices learned from completed, observable booking cohorts."""

from collections.abc import Mapping
from dataclasses import dataclass
from math import isfinite

import numpy as np
import pandas as pd

from optivoyage.data.store import DatasetStore
from optivoyage.domain.time import week_start

DEFAULT_SALE_PRICE_CALIBRATION = True
_KEYS = ["product_id", "stay_week"]
_PRIOR_COHORTS = 24


@dataclass(frozen=True, slots=True)
class SalePriceCalibration:
    """Multipliers by product/lead and product kind/lead, with a neutral fallback."""

    product: Mapping[tuple[str, int], float]
    kind: Mapping[tuple[str, int], float]

    def factor(self, product_id: str, kind: str, lead: int) -> float:
        """Return a dimensionless correction at an exact whole-week decision lead."""
        return self.product.get((product_id, lead), self.kind.get((kind, lead), 1.0))


def fit_sale_price_calibration(
    store: DatasetStore,
    decision: pd.Timestamp,
    leads: tuple[int, ...],
    *,
    markup_on_market: float,
    include_decision_week: bool = False,
) -> SalePriceCalibration:
    """Learn unit-weighted paid/reference ratios from stays completed before decision.

    Each historical cutoff is the stay Monday minus the requested lead in weeks.
    The reference uses the latest quote visible at that cutoff times the planner
    markup. Paid prices come from subsequent accepted units. The optional
    inclusive cutoff matches a live weekly snapshot whose current events are
    already observed. Both modes exclude current and future events from fitting.
    """
    if not isfinite(markup_on_market) or markup_on_market <= 0:
        raise ValueError("markup_on_market must be finite and positive")
    cutoff = min(week_start(decision), week_start(store.config.as_of))
    bookings = store.table("bookings")
    bookings = bookings.loc[
        bookings["stay_week"].lt(cutoff)
        & bookings["booking_week"].lt(cutoff)
        & bookings["units"].gt(0)
        & bookings["avg_price"].gt(0)
    ].copy()
    quotes = store.table("rate_quotes")
    quotes = quotes.loc[
        quotes["stay_week"].lt(cutoff)
        & quotes["quote_week"].lt(cutoff)
        & quotes["market_rate"].gt(0)
    ].sort_values("quote_week", kind="stable")
    booking_lead = (bookings["stay_week"] - bookings["booking_week"]).dt.days
    quote_lead = (quotes["stay_week"] - quotes["quote_week"]).dt.days
    bookings["revenue"] = bookings["units"] * bookings["avg_price"]
    products = store.table("products")[["product_id", "kind"]]
    product_factors: dict[tuple[str, int], float] = {}
    kind_factors: dict[tuple[str, int], float] = {}
    for lead in leads:
        days = 7 * lead
        visible = quote_lead.ge(days) if include_decision_week else quote_lead.gt(days)
        future = booking_lead.lt(days) if include_decision_week else booking_lead.le(days)
        reference = quotes.loc[visible].drop_duplicates(_KEYS, keep="last")
        paid = bookings.loc[future].groupby(_KEYS)[["units", "revenue"]].sum()
        cohorts = (
            paid.reset_index()
            .merge(reference[[*_KEYS, "market_rate"]], on=_KEYS, validate="one_to_one")
            .merge(products, on="product_id", validate="many_to_one")
        )
        if cohorts.empty:
            continue
        cohorts["ratio_sum"] = cohorts["revenue"] / (cohorts["market_rate"] * markup_on_market)
        kind_stats = cohorts.groupby("kind", observed=True).agg(
            ratio_sum=("ratio_sum", "sum"), units=("units", "sum"), stays=("units", "size")
        )
        # Sparse pools shrink to the uncalibrated quote; products shrink to their kind.
        for row in kind_stats.reset_index().itertuples(index=False):
            count = int(row.stays)
            ratio = float(row.ratio_sum) / float(row.units)
            kind_factors[(str(row.kind), lead)] = (count * ratio + _PRIOR_COHORTS) / (
                count + _PRIOR_COHORTS
            )
        product_stats = cohorts.groupby(["product_id", "kind"], observed=True).agg(
            ratio_sum=("ratio_sum", "sum"), units=("units", "sum"), stays=("units", "size")
        )
        for row in product_stats.reset_index().itertuples(index=False):
            count = int(row.stays)
            ratio = float(row.ratio_sum) / float(row.units)
            pooled = kind_factors[(str(row.kind), lead)]
            product_factors[(str(row.product_id), lead)] = (
                count * ratio + _PRIOR_COHORTS * pooled
            ) / (count + _PRIOR_COHORTS)
    return SalePriceCalibration(product_factors, kind_factors)


def calibrate_sale_prices(
    store: DatasetStore,
    items: pd.DataFrame,
    *,
    markup_on_market: float,
    include_decision_week: bool = False,
) -> pd.DataFrame:
    """Return candidate rows with calibrated INR retail centres and original costs."""
    if items.empty:
        return items
    decision = week_start(store.config.as_of)
    leads = (items["travel_week"] - decision).dt.days // 7
    model = fit_sale_price_calibration(
        store,
        decision,
        tuple(sorted(int(lead) for lead in leads.unique())),
        markup_on_market=markup_on_market,
        include_decision_week=include_decision_week,
    )
    factors = np.fromiter(
        (
            model.factor(str(product), str(kind), int(lead))
            for product, kind, lead in zip(items["product_id"], items["kind"], leads, strict=True)
        ),
        dtype=np.float64,
        count=len(items),
    )
    return items.assign(selling_price=items["selling_price"].to_numpy(dtype=np.float64) * factors)
