"""Rank planner candidates using demand, unit margin and lot sell-through."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from math import ceil, isfinite

import numpy as np
import pandas as pd
from numpy.typing import ArrayLike

from optivoyage.optimize.distributions import QuantileDistributions
from optivoyage.optimize.newsvendor import newsvendor_quantity
from optivoyage.optimize.purchase import purchase_distributions
from optivoyage.optimize.reasons import ReasonCode, reason_codes


@dataclass(frozen=True, slots=True)
class ScoreComponents:
    """Multiply in field order to recover the score exactly."""

    demand_gap: float
    unit_margin: float
    sell_through_probability: float


@dataclass(frozen=True, slots=True)
class Opportunity:
    """Candidate contract record; score has INR-like units, not forecast profit."""

    item_id: str
    product_id: str
    product_name: str
    kind: str
    destination_id: str
    destination_name: str
    travel_week: date
    score: float
    demand_p50: float
    demand_gap: float
    unit_cost: float
    market_rate: float
    rate_discount: float
    margin: float
    sell_through_probability: float
    reasons: tuple[ReasonCode, ...]
    score_components: ScoreComponents
    demand_p10: float
    demand_p90: float
    supplier_id: str | None
    supplier_name: str | None
    offer_id: str | None
    available_units: int
    buy_by: date | None
    lead_weeks: int | None


@dataclass(frozen=True, slots=True)
class OpportunityPage:
    """Score-ordered records with a filtered total before limit/offset pagination."""

    items: tuple[Opportunity, ...]
    total: int
    limit: int
    offset: int


def score_items(
    items: pd.DataFrame,
    *,
    distributions: QuantileDistributions | None = None,
    reasons: tuple[tuple[ReasonCode, ...], ...] | None = None,
    secured_units: ArrayLike = 0,
    rank_limit: int | None = None,
) -> tuple[Opportunity, ...]:
    """Score planner rows in input order using INR/unit prices and unit demand.

    Secured units are a nonnegative scalar or aligned N-vector, subtracted from
    median demand before capping the gap by available units. The reference is
    the newsvendor quantity floored to lots, or zero below the lot-rounded
    minimum. At zero reference, evaluate P(D >= max(minimum, one lot)), rounded
    up to lots, instead of the meaningless P(D >= 0). Scores rank candidates;
    they are gap times margin times sell-through, not expected profit. An
    optional rank limit returns only the top rows, ordered by score then ID.
    """
    dist = distributions if distributions is not None else purchase_distributions(items)
    if len(dist.quantiles) != len(items):
        raise ValueError("Demand distributions must align with candidate rows")
    if reasons is not None and len(reasons) != len(items):
        raise ValueError("Reasons must align with candidate rows")
    if rank_limit is not None and rank_limit < 0:
        raise ValueError("rank_limit must be nonnegative")
    secured = np.asarray(secured_units, dtype=np.float64)
    if secured.ndim > 1 or (secured.ndim == 1 and len(secured) != len(items)):
        raise ValueError("secured_units must be a scalar or one value per candidate")
    if not np.isfinite(secured).all() or (secured < 0).any():
        raise ValueError("secured_units must be finite and nonnegative")
    cost, price, salvage, market, available, lots, minimum = (
        items[column].to_numpy(dtype=np.float64)
        for column in (
            "unit_cost",
            "selling_price",
            "salvage_value",
            "market_rate",
            "available_units",
            "lot_size",
            "min_units",
        )
    )
    if (
        not np.isfinite(
            np.column_stack((cost, price, salvage, market, available, lots, minimum))
        ).all()
        or (cost <= 0).any()
        or (market <= 0).any()
        or (lots <= 0).any()
        or (available < 0).any()
        or (minimum < 0).any()
    ):
        raise ValueError(
            "Candidates require finite economics, positive costs/rates/lots and nonnegative bounds"
        )
    first = np.maximum(lots, np.ceil(minimum / lots) * lots)
    optimal = newsvendor_quantity(dist, price, cost, salvage)
    reference = np.floor(optimal / lots) * lots
    reference = np.where(reference >= first, reference, 0)
    probability = 1 - dist.cdf(np.nextafter(np.where(reference > 0, reference, first), -np.inf))
    median = dist.quantiles[:, 3]
    gap = np.minimum(np.maximum(median - secured, 0), available)
    margin = price - cost
    scores = gap * margin * probability
    discount = 1 - cost / market
    positions = np.arange(len(items))
    rows = items
    if rank_limit is not None:
        positions = np.lexsort((items["item_id"].to_numpy(dtype=str), -scores))[:rank_limit]
        rows = items.iloc[positions]

    def optional_text(value: object) -> str | None:
        return str(value) if pd.notna(value) else None

    return tuple(
        Opportunity(
            str(row.item_id),
            str(row.product_id),
            str(row.product_name),
            str(row.kind),
            str(row.destination_id),
            str(row.destination_name),
            row.travel_week.date(),
            float(scores[i]),
            float(median[i]),
            float(gap[i]),
            float(cost[i]),
            float(market[i]),
            float(discount[i]),
            float(margin[i]),
            float(probability[i]),
            reasons[i]
            if reasons is not None
            else reason_codes(
                p50=float(median[i]),
                last_year=row.hist_same_week_last_year,
                sold_out_last_year=row.sold_out_last_year,
                cost=float(cost[i]),
                market_rate=float(market[i]),
                price=float(price[i]),
                event_intensity=row.cal_event_intensity,
                refund_share=row.refund_share,
            ),
            ScoreComponents(float(gap[i]), float(margin[i]), float(probability[i])),
            float(dist.quantiles[i, 1]),
            float(dist.quantiles[i, 5]),
            optional_text(getattr(row, "supplier_id", None)),
            optional_text(getattr(row, "supplier_name", None)),
            optional_text(getattr(row, "offer_id", None)),
            int(available[i]),
            row.buy_by.date() if pd.notna(getattr(row, "buy_by", None)) else None,
            (row.travel_week - row.offer_week).days // 7
            if pd.notna(getattr(row, "offer_week", None))
            else None,
        )
        for i, row in zip(positions, rows.itertuples(index=False), strict=True)
    )


def screen(
    items: Iterable[Opportunity], k: int = 300, max_destination_share: float = 0.15
) -> list[str]:
    """Return up to k IDs by descending score, breaking ties by ascending item ID.

    Each destination contributes at most ceil(share * k) items. When the input
    lacks enough distinct destinations, the strict cap can leave fewer than
    min(k, n) results; otherwise the next-best eligible items fill every slot.
    """
    if k < 0:
        raise ValueError("k must be nonnegative")
    if not isfinite(max_destination_share) or not 0 < max_destination_share <= 1:
        raise ValueError("max_destination_share must lie in (0, 1]")
    if k == 0:
        return []
    cap = ceil(max_destination_share * k)
    counts: dict[str, int] = {}
    selected: list[str] = []
    for item in sorted(items, key=lambda item: (-item.score, item.item_id)):
        count = counts.get(item.destination_id, 0)
        if count < cap:
            selected.append(item.item_id)
            counts[item.destination_id] = count + 1
            if len(selected) == k:
                break
    return selected
