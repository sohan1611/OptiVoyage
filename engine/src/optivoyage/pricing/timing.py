"""Observed supplier drift and lead-bucket allotment offer probabilities."""

import logging
from dataclasses import asdict, dataclass, replace
from datetime import date, timedelta
from math import exp, isfinite
from typing import Literal

import numpy as np
import pandas as pd

from optivoyage.data.store import DatasetStore
from optivoyage.pricing.curve import PricingInputs, optimal_point

logger = logging.getLogger(__name__)
STALE_QUOTE_AFTER_WEEKS = 1


@dataclass(frozen=True, slots=True)
class LeadTimeCurve:
    """Weekly log cost changes, offer probabilities and minimum purchase lead in weeks.

    Cost changes map lead L to the transition L -> L-1. Offer probabilities are
    marginal frequencies at the purchase week's lead, including product/weeks
    with no offers. They permit new allotments after the current offer expires.
    """

    log_cost_changes: tuple[tuple[int, float], ...] = ()
    offer_probabilities: tuple[tuple[int, float], ...] = ()
    minimum_purchase_lead: int = 0

    def __post_init__(self) -> None:
        if any(lead < 0 or not isfinite(value) for lead, value in self.log_cost_changes):
            raise ValueError("Lead buckets must be nonnegative and log cost changes finite")
        if any(
            lead < 0 or not isfinite(value) or not 0 <= value <= 1
            for lead, value in self.offer_probabilities
        ):
            raise ValueError("Offer frequencies need nonnegative leads and probabilities in [0,1]")
        if self.minimum_purchase_lead < 0:
            raise ValueError("minimum_purchase_lead must be nonnegative weeks")


@dataclass(frozen=True, slots=True)
class TimingPoint:
    """Weekly projected cost in INR/unit, offer probability and expected INR profit."""

    weeks_from_now: int
    expected_unit_cost: float
    availability_probability: float
    expected_value: float

    def to_dict(self) -> dict[str, object]:
        """Return exactly the scalar purchase-timing point contract fields."""
        return asdict(self)


@dataclass(frozen=True, slots=True)
class TimingAnalysis:
    """One product/week buying recommendation with ISO dates and INR rate change."""

    product_id: str
    travel_week: date
    recommendation: Literal["buy_now", "wait"]
    buy_by: date
    expected_rate_change: float
    availability_probability: float
    rationale: str
    points: tuple[TimingPoint, ...]
    offer_expires: date | None
    weeks_until_expiry: int | None
    expected_cost_of_waiting: float
    quote_age_weeks: int | None
    stale_quote: bool | None
    offer_expiry_reason: str | None
    quote_age_reason: str | None

    def to_dict(self) -> dict[str, object]:
        """Return JSON-ready fields matching the purchase-timing contract one to one."""
        result = asdict(self)
        result["travel_week"] = self.travel_week.isoformat()
        result["buy_by"] = self.buy_by.isoformat()
        if self.offer_expires is not None:
            result["offer_expires"] = self.offer_expires.isoformat()
        result["points"] = [point.to_dict() for point in self.points]
        return result


def _drifts(frame: pd.DataFrame, event: str, stay: str, value: str) -> pd.DataFrame:
    ordered = frame.sort_values(["product_id", stay, event]).copy()
    groups = ordered.groupby(["product_id", stay], sort=False)
    previous_time = groups[event].shift()
    previous_value = groups[value].shift()
    steps = (ordered[event] - previous_time).dt.days / 7
    valid = (steps >= 1) & (ordered[value] > 0) & (previous_value > 0)
    ordered = ordered.loc[valid].copy()
    if ordered.empty:
        return pd.DataFrame(columns=["product_id", "lead", "drift"])
    ordered["steps"] = steps.loc[valid].astype(int)
    ordered["drift"] = np.log(ordered[value] / previous_value.loc[valid]) / ordered["steps"]
    ordered["lead"] = ((ordered[stay] - previous_time.loc[valid]).dt.days // 7).astype(int)
    # Spread multiweek supplier quote changes over each intervening lead bucket.
    repeated = ordered.loc[ordered.index.repeat(ordered["steps"])].copy()
    offsets = repeated.groupby(level=0, sort=False).cumcount()
    repeated["lead"] -= offsets
    return repeated[["product_id", "lead", "drift"]]


def _pool(
    frame: pd.DataFrame, column: str, products: pd.DataFrame
) -> dict[tuple[str, str], dict[int, float]]:
    if frame.empty:
        return {}
    kinds = frame.groupby(["kind", "lead"])[column].agg(["mean", "count"])
    groups = frame.groupby(["destination_id", "kind", "lead"])[column].agg(["mean", "count"])
    result: dict[tuple[str, str], dict[int, float]] = {}
    for (destination, kind, lead), row in groups.iterrows():
        weight = float(row["count"]) / (float(row["count"]) + 20)
        prior = float(kinds.loc[(kind, lead), "mean"])
        result.setdefault((str(destination), str(kind)), {})[int(lead)] = (
            weight * float(row["mean"]) + (1 - weight) * prior
        )
    # Unobserved local buckets inherit kind estimates at that lead.
    for product in products.drop_duplicates(["destination_id", "kind"]).itertuples(index=False):
        kind = str(product.kind)
        if kind in kinds.index.get_level_values("kind"):
            values = result.setdefault((str(product.destination_id), kind), {})
            for lead, row in kinds.loc[kind].iterrows():
                values.setdefault(int(lead), float(row["mean"]))
    return result


def fit_timing_curves(store: DatasetStore) -> dict[tuple[str, str], LeadTimeCurve]:
    """Estimate weekly log cost drift and marginal offer frequencies from public history.

    Completed stays only are used. Supplier quote changes take precedence over
    market-rate drift where available. Rate quotes supply the exposure denominator,
    including item/weeks with no allotment. Destination/kind offer frequencies
    shrink toward kind frequencies by sample size. The latest purchase lead is
    the minimum observed offer lead; no future or hidden observations are read.
    """
    cutoff = pd.Timestamp(store.config.as_of)
    products = store.table("products")[["product_id", "destination_id", "kind"]]
    quotes = store.table("rate_quotes")
    quotes = quotes.loc[(quotes["stay_week"] <= cutoff) & (quotes["quote_week"] <= cutoff)]
    offers = store.table("allotment_offers")
    offers = offers.loc[(offers["travel_week"] <= cutoff) & (offers["offer_week"] <= cutoff)]
    market = _pool(
        _drifts(quotes, "quote_week", "stay_week", "market_rate").merge(products, on="product_id"),
        "drift",
        products,
    )
    supplier = _pool(
        _drifts(offers, "offer_week", "travel_week", "unit_cost").merge(products, on="product_id"),
        "drift",
        products,
    )
    offers = offers.copy()
    offers["lead"] = (offers["travel_week"] - offers["offer_week"]).dt.days // 7
    exposures = quotes[["product_id", "stay_week", "quote_week"]].copy()
    exposures["lead"] = (exposures["stay_week"] - exposures["quote_week"]).dt.days // 7
    keys = ["product_id", "stay_week", "lead"]
    offered = offers.rename(columns={"travel_week": "stay_week"})[keys].drop_duplicates()
    exposures = (
        exposures[keys]
        .drop_duplicates()
        .merge(offered.assign(offered=1.0), on=keys, how="left", validate="one_to_one")
        .fillna({"offered": 0.0})
    )
    probabilities = _pool(exposures.merge(products, on="product_id"), "offered", products)
    offer_dimensions = offers.merge(products, on="product_id", validate="many_to_one")
    minimum = offer_dimensions.groupby(["destination_id", "kind"])["lead"].min().to_dict()
    kind_minimum = offer_dimensions.groupby("kind")["lead"].min().to_dict()
    global_minimum = int(offers["lead"].min()) if not offers.empty else 0
    result = {}
    for row in products.drop_duplicates(["destination_id", "kind"]).itertuples(index=False):
        key = (str(row.destination_id), str(row.kind))
        drift = market.get(key, {}) | supplier.get(key, {})
        if not drift:
            logger.warning("No observed rate drift for %s; assuming unchanged cost", key)
        if key not in probabilities:
            logger.warning("No observed offer exposures for %s; future availability is zero", key)
        result[key] = LeadTimeCurve(
            tuple(sorted(drift.items())),
            tuple(sorted(probabilities.get(key, {}).items())),
            int(minimum.get(key, kind_minimum.get(key[1], global_minimum))),
        )
    return result


def timing_analysis(
    inputs: PricingInputs,
    curves: LeadTimeCurve,
    *,
    as_of: date,
    decision_deadline: date | None = None,
    current_offer_expiry: date | None = None,
    market_quote_week: date | None = None,
) -> TimingAnalysis:
    """Compare weekly buying value through the deadline with a 1% current-profit tolerance.

    Current-offer availability applies through its expiry; later weeks use the
    empirical probability of a new allotment at that lead. The last week is travel
    minus the minimum observed purchase lead, optionally shortened by an explicit
    deadline. Capacity stays fixed and salvage is capped below projected cost.
    """
    if as_of >= inputs.travel_week:
        raise ValueError("Purchase timing requires travel after as_of")
    if market_quote_week is not None and market_quote_week > as_of:
        raise ValueError("Market quote must be visible as of the decision week")
    expired = current_offer_expiry is not None and current_offer_expiry < as_of
    deadline = inputs.travel_week - timedelta(weeks=curves.minimum_purchase_lead)
    deadline = min(deadline, inputs.travel_week - timedelta(days=1))
    if decision_deadline is not None:
        deadline = min(deadline, decision_deadline)
    weeks = max(0, (deadline - as_of).days // 7)
    lead = (inputs.travel_week - as_of).days // 7
    changes, probabilities = dict(curves.log_cost_changes), dict(curves.offer_probabilities)
    quantity = inputs.capacity()
    cost, availability = inputs.unit_cost, (0.0 if expired else 1.0)
    points: list[TimingPoint] = []
    for offset in range(weeks + 1):
        if offset:
            bucket = lead - offset + 1
            cost *= exp(changes.get(bucket, 0.0))
            purchase_date = as_of + timedelta(weeks=offset)
            availability = (
                1.0
                if current_offer_expiry is not None and purchase_date <= current_offer_expiry
                else probabilities.get(lead - offset, 0.0)
            )
        projected = replace(
            inputs, unit_cost=cost, salvage_value=min(inputs.salvage_value, 0.95 * cost)
        )
        profit = optimal_point(projected, quantity).expected_profit
        points.append(TimingPoint(offset, cost, availability, availability * profit))
    current_profit = points[0].expected_value
    tolerance = 0.01 * abs(current_profit)
    eligible = (
        [point for point in points if point.availability_probability > 0] if expired else points
    )
    best = max((point.expected_value for point in eligible), default=0.0)
    recommendation: Literal["buy_now", "wait"] = (
        "wait" if expired or best - current_profit > tolerance else "buy_now"
    )
    selected = next(
        (point for point in reversed(eligible) if best - point.expected_value <= tolerance),
        points[0],
    )
    buy_by = as_of + timedelta(weeks=selected.weeks_from_now)
    rationale = (
        f"{'Wait' if recommendation == 'wait' else 'Buy now'}: current expected profit is INR "
        f"{current_profit:,.2f}; best availability-weighted value is INR {best:,.2f} "
        f"(1% tolerance INR {tolerance:,.2f}). By {buy_by.isoformat()}, unit cost changes by "
        f"INR {selected.expected_unit_cost - inputs.unit_cost:,.2f} and estimated availability is "
        f"{selected.availability_probability:.1%}, using observed allotment frequencies after offer expiry."
    )
    rate_change = selected.expected_unit_cost - inputs.unit_cost
    quote_age = (as_of - market_quote_week).days // 7 if market_quote_week is not None else None
    return TimingAnalysis(
        inputs.product_id,
        inputs.travel_week,
        recommendation,
        buy_by,
        rate_change,
        selected.availability_probability,
        f"Current supplier offer expired. {rationale}" if expired else rationale,
        tuple(points),
        current_offer_expiry,
        (current_offer_expiry - as_of).days // 7 if current_offer_expiry is not None else None,
        rate_change * selected.availability_probability,
        quote_age,
        quote_age > STALE_QUOTE_AFTER_WEEKS if quote_age is not None else None,
        None if current_offer_expiry is not None else "No supplier offer expiry was supplied.",
        None if market_quote_week is not None else "No market quote week was supplied.",
    )
