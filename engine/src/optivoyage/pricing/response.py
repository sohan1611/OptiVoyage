"""Binomial price response from completed observed booking/search funnels."""

import logging
from dataclasses import dataclass, replace
from datetime import date
from math import isfinite, log
from typing import Literal

import numpy as np
import pandas as pd
from scipy.special import expit, logit, ndtri

from optivoyage.data.store import DatasetStore
from optivoyage.domain.time import week_start

logger = logging.getLogger(__name__)
PRIOR_A = float(logit(0.05))
PRIOR_B = -2.1
type PriceExtrapolation = Literal["baseline", "conservative_tail"]
DEFAULT_PRICE_EXTRAPOLATION: PriceExtrapolation = "conservative_tail"


@dataclass(frozen=True, slots=True)
class PriceResponse:
    """Logit response in relative price, with an optional conservative upper tail."""

    a: float = PRIOR_A
    b: float = PRIOR_B
    market_rate: float = 1.0
    sample_size: int = 0
    support_edge: float | None = None
    tail_slope: float | None = None
    slope_error: float | None = None
    observed_price_bounds: tuple[float, float] | None = None

    def __post_init__(self) -> None:
        if not all(isfinite(v) for v in (self.a, self.b, self.market_rate)):
            raise ValueError("Price-response parameters must be finite")
        if self.b >= 0 or self.market_rate <= 0 or self.sample_size < 0:
            raise ValueError(
                "Response needs a negative slope, positive rate and nonnegative sample"
            )
        if self.support_edge is not None and not 0.70 <= self.support_edge <= 1.40:
            raise ValueError("Support edge must be between 0.70 and 1.40 times market")
        if self.tail_slope is not None and (
            self.support_edge is None or not isfinite(self.tail_slope) or self.tail_slope >= 0
        ):
            raise ValueError("A tail needs a support edge and a finite negative slope")

    def conversion(self, price: float) -> float:
        """Return a probability at a finite positive selling price in INR/unit."""
        if not isfinite(price) or price <= 0:
            raise ValueError("price must be finite and positive INR/unit")
        relative = price / self.market_rate
        estimate = self.a + self.b * log(relative)
        if self.support_edge is not None and self.tail_slope is not None:
            estimate += (min(self.b, self.tail_slope) - self.b) * max(
                0.0, log(relative / self.support_edge)
            )
        return float(expit(estimate))

    def elasticity(self, price: float) -> float:
        """Return local dimensionless demand elasticity at an INR price."""
        slope = self.b
        if (
            self.support_edge is not None
            and self.tail_slope is not None
            and price / self.market_rate > self.support_edge
        ):
            slope = min(self.b, self.tail_slope)
        return slope * (1 - self.conversion(price))


def _fit(
    frame: pd.DataFrame, prior: PriceResponse, *, estimate_slope_error: bool = False
) -> PriceResponse:
    trials = frame["trials"].to_numpy(dtype=np.float64)
    successes = frame["units"].to_numpy(dtype=np.float64)
    size = int(trials.sum())
    if size < 500 or successes.sum() < 20 or len(frame) < 20:
        logger.warning("Thin price-response sample (%s searches); using pooled prior", size)
        return replace(prior, sample_size=size)
    x = frame["x"].to_numpy(dtype=np.float64)
    codes, products = pd.factorize(frame["product_id"], sort=True)
    totals = np.bincount(codes, weights=trials, minlength=len(products))
    counts = np.bincount(codes, weights=successes, minlength=len(products))
    centers = np.bincount(codes, weights=trials * x) / totals
    # Product intercepts remove between-product conversion and markup confounding.
    x = x - centers[codes]
    intercepts = logit(np.clip((counts + 0.5) / (totals + 1), 1e-6, 1 - 1e-6))
    slope = prior.b
    information = float(np.sum(trials * x**2))
    if information < 1:
        logger.warning("Insufficient within-product price variation; using pooled prior")
        return replace(prior, sample_size=size)
    for _ in range(40):
        probability = expit(intercepts[codes] + slope * x)
        weight = np.maximum(trials * probability * (1 - probability), 1e-10)
        residual = successes - trials * probability
        diagonal = np.bincount(codes, weights=weight) + 1e-6
        cross = np.bincount(codes, weights=weight * x)
        gradient = np.bincount(codes, weights=residual)
        curvature = float(np.sum(weight * x**2) + 1 - np.sum(cross**2 / diagonal))
        score = float(np.sum(residual * x) - (slope - prior.b))
        delta_b = (score - float(np.sum(cross * gradient / diagonal))) / curvature
        delta_b = float(np.clip(delta_b, -2, 2))
        next_slope = float(np.clip(slope + delta_b, -20, -0.05))
        delta_a = (gradient - cross * (next_slope - slope)) / diagonal
        intercepts += np.clip(delta_a, -1, 1)
        change = max(abs(next_slope - slope), float(np.max(np.abs(delta_a))))
        slope = next_slope
        if change < 1e-7:
            break
    # Partial pooling uses exposure, not the number of price observations.
    shrink = size / (size + 10_000)
    a = float(np.average(intercepts - slope * centers, weights=totals))
    slope_error = None
    if estimate_slope_error:
        probability = expit(intercepts[codes] + slope * x)
        weight = np.maximum(trials * probability * (1 - probability), 1e-10)
        diagonal = np.bincount(codes, weights=weight) + 1e-6
        cross = np.bincount(codes, weights=weight * x)
        information = float(np.sum(weight * x**2) + 1 - np.sum(cross**2 / diagonal))
        slope_error = 1 / information**0.5
    bounds = (float(frame["avg_price"].min()), float(frame["avg_price"].max()))
    if prior.observed_price_bounds is not None:
        low, high = prior.observed_price_bounds
        bounds = (min(low, bounds[0]), max(high, bounds[1]))
    return PriceResponse(
        shrink * a + (1 - shrink) * prior.a,
        shrink * slope + (1 - shrink) * prior.b,
        sample_size=size,
        slope_error=slope_error,
        observed_price_bounds=bounds,
    )


def fit_price_responses(
    store: DatasetStore,
    *,
    as_of: date | None = None,
    extrapolation: PriceExtrapolation = DEFAULT_PRICE_EXTRAPOLATION,
) -> dict[tuple[str, str], PriceResponse]:
    """Fit destination/kind logit responses from completed stays and as-of public facts.

    Search exposures exclude sold-out searches; bookings and quotes join on the
    same event week. Kind fits use product intercepts, then destination fits
    shrink toward kind fits by search sample size. The conservative response
    extends the body past the kind's observed P99 with a slope fitted to its
    upper quartile, lowered by a one-sided 95% Wald adjustment. Tail rows need
    to precede the decision week. Thin upper tails use the body response.
    """
    if extrapolation not in ("baseline", "conservative_tail"):
        raise ValueError("Unknown price extrapolation policy")
    cutoff = pd.Timestamp(min(as_of or store.config.as_of, store.config.as_of))
    searches = store.table("searches")
    bookings = store.table("bookings")
    quotes = store.table("rate_quotes")
    searches = searches.loc[(searches["stay_week"] <= cutoff) & (searches["search_week"] <= cutoff)]
    bookings = bookings.loc[
        (bookings["stay_week"] <= cutoff) & (bookings["booking_week"] <= cutoff)
    ]
    quotes = quotes.loc[(quotes["stay_week"] <= cutoff) & (quotes["quote_week"] <= cutoff)]
    keys = ["product_id", "stay_week", "search_week"]
    frame = searches.merge(
        bookings.rename(columns={"booking_week": "search_week"}), on=keys, validate="one_to_one"
    ).merge(quotes.rename(columns={"quote_week": "search_week"}), on=keys, validate="one_to_one")
    frame["trials"] = frame["searches"] - frame["sold_out_searches"]
    frame = frame.loc[
        (frame["trials"] > 0)
        & (frame["avg_price"] > 0)
        & (frame["market_rate"] > 0)
        & (frame["units"] <= frame["trials"])
    ].copy()
    frame["x"] = np.log(frame["avg_price"] / frame["market_rate"])
    dimensions = store.table("products")[["product_id", "destination_id", "kind"]]
    frame = frame.merge(dimensions, on="product_id", validate="many_to_one")
    kinds = {
        str(kind): _fit(group, PriceResponse()) for kind, group in frame.groupby("kind", sort=True)
    }
    result = {
        (str(destination), str(kind)): _fit(group, kinds[str(kind)])
        for (destination, kind), group in frame.groupby(["destination_id", "kind"], sort=True)
    }
    for row in dimensions.drop_duplicates(["destination_id", "kind"]).itertuples(index=False):
        key = (str(row.destination_id), str(row.kind))
        if key not in result:
            logger.warning("No completed price-response observations for %s; using prior", key)
            result[key] = kinds.get(str(row.kind), PriceResponse())
    if extrapolation == "conservative_tail":
        completed = frame.loc[frame["stay_week"] < week_start(cutoff)]
        for kind, group in completed.groupby("kind", sort=True):
            if group["x"].nunique() < 2:
                continue
            known = float(np.exp(group["x"].quantile(0.99)))
            edge = max(0.70, min(known, 1.40))
            upper = group.loc[group["x"] >= group["x"].quantile(0.75)]
            tail = _fit(upper, kinds[str(kind)], estimate_slope_error=True)
            if tail.slope_error is None:
                continue
            slope = tail.b - float(ndtri(0.95)) * tail.slope_error
            for key, response in result.items():
                if key[1] == kind:
                    result[key] = replace(response, support_edge=edge, tail_slope=slope)
    return result
