"""Explain final portfolio constraints and unpurchased offers."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Literal

import numpy as np
import pandas as pd

from optivoyage.opportunity.scorer import score_items
from optivoyage.optimize._portfolio import IntArray, loss_tail, prepare_data, scenario_profit_matrix
from optivoyage.optimize.purchase import purchase_distributions
from optivoyage.scenarios import ScenarioSet

INR_TOLERANCE = 1e-7

type ExclusionReason = Literal[
    "negative_margin",
    "risk_penalty",
    "budget_exhausted",
    "destination_cap",
    "supplier_cap",
    "no_availability",
    "excluded_by_request",
    "other",
]


@dataclass(frozen=True, slots=True)
class ConstraintDiagnostic:
    """One final-allocation limit, observed use and remaining slack in its stated units."""

    name: str
    limit: float
    used: float
    slack: float
    binding: bool
    detail: str


@dataclass(frozen=True, slots=True)
class ExcludedOffer:
    """An unpurchased candidate and its expected INR margin per unit in the first order."""

    offer_id: str
    product_id: str
    product_name: str
    destination_name: str
    supplier_name: str
    kind: str
    travel_week: date
    unit_cost: float
    expected_unit_margin: float
    reason: ExclusionReason
    detail: str


def _share(name: str, budget: float, share: float, spends: pd.Series) -> ConstraintDiagnostic:
    largest = float(spends.max()) if not spends.empty else 0.0
    largest_groups = spends.index[(spends - largest).abs() <= INR_TOLERANCE].tolist()
    bound = spends.index[(spends - budget * share).abs() <= INR_TOLERANCE].tolist()
    detail = (
        f"Fraction of budget. Largest: {', '.join(largest_groups) if largest else 'none'}. "
        f"At cap: {', '.join(bound) or 'none'}."
    )
    return ConstraintDiagnostic(
        name, share, largest / budget, share - largest / budget, bool(bound), detail
    )


def _scenario_marginal(
    items: pd.DataFrame,
    q: IntArray,
    scenarios: ScenarioSet,
    risk_aversion: float,
    alpha: float,
) -> Callable[[int, int], tuple[float, float]]:
    data = prepare_data(items, scenarios)
    current = scenario_profit_matrix(data, q)
    total = current.sum(axis=1)
    baseline_cvar = loss_tail(-total, alpha)[1] if risk_aversion else 0.0

    def marginal(index: int, units: int) -> tuple[float, float]:
        quantity = q[index] + units
        capacity = np.multiply(data.retention[:, index], quantity, dtype=np.float64)
        sales = np.minimum(data.demand[:, index], capacity)
        profit = np.maximum(data.margin[:, index], 0) * sales - data.purchase[:, index] * quantity
        delta = profit - current[:, index]
        gain = float(delta.mean())
        penalty = (
            risk_aversion * (loss_tail(-(total + delta), alpha)[1] - baseline_cvar)
            if risk_aversion
            else 0.0
        )
        return gain, penalty

    return marginal


def allocation_diagnostics(
    candidates: pd.DataFrame,
    eligible: pd.DataFrame,
    items: pd.DataFrame,
    quantities: IntArray,
    budget: float,
    destination_share: float,
    supplier_share: float,
    *,
    scenarios: ScenarioSet | None = None,
    risk_aversion: float = 0,
    alpha: float = 0.95,
    free_item_ids: tuple[str, ...] | None = None,
) -> tuple[tuple[ConstraintDiagnostic, ...], tuple[ExcludedOffer, ...]]:
    """Check final INR/quantity limits and explain up to 50 zero-quantity candidates.

    Money binds within INR 1e-7 (also used for share caps before division).
    Availability binds at exact equality on a purchased line. Lot rounding
    checks the largest affordable partial block for each candidate when a
    whole block does not fit. The reported INR is the highest spend among
    those partial blocks with a positive marginal objective. This holds the
    current allocation, availability, activation minimum and spend caps fixed.

    Check adding one lot to the final allocation, or the smallest permitted
    order on an inactive line. Greedy checks the forecast's expected profit.
    MILP uses the actual optimization scenarios and recalculates the change
    in joint loss CVaR with the new lot. This is a one-order check, so a
    positive feasible increment or screened/fixed row gets an explicit
    'other' explanation when no known constraint applies. Expected unit
    margin falls back to the forecast on rows without optimization scenarios.
    """
    q = pd.Series(quantities, index=items.index).reindex(candidates.index, fill_value=0)
    cost = candidates["unit_cost"]
    spend = q * cost
    budget_used = float(quantities @ items["unit_cost"].to_numpy(dtype=np.float64))
    remaining = max(0.0, budget - budget_used)
    destinations = spend.groupby(candidates["destination_id"]).sum()
    suppliers = spend.groupby(candidates["supplier_id"]).sum()
    destination_spend = candidates["destination_id"].map(destinations).astype("float64")
    supplier_spend = candidates["supplier_id"].map(suppliers).astype("float64")
    destination_room = budget * destination_share - destination_spend
    supplier_room = budget * supplier_share - supplier_spend
    lots, minimum, available = (
        candidates[key] for key in ("lot_size", "min_units", "available_units")
    )
    first = np.maximum(lots, (minimum + lots - 1) // lots * lots)
    block = first.where(q == 0, lots)
    dist = purchase_distributions(candidates)
    costs, prices, salvage = (
        candidates[column].to_numpy(dtype=np.float64)
        for column in ("unit_cost", "selling_price", "salvage_value")
    )
    scenario_marginal = (
        _scenario_marginal(items, quantities, scenarios, risk_aversion, alpha)
        if scenarios is not None and len(items)
        else None
    )
    modeled = dict(zip(items["item_id"], range(len(items)), strict=True))
    free = set(free_item_ids) if free_item_ids is not None else modeled.keys()
    allowed = set(eligible["item_id"])

    def marginal(index: int, item_id: str, increment: int) -> tuple[float, float]:
        if scenario_marginal is not None and item_id in modeled:
            return scenario_marginal(modeled[item_id], increment)
        prior = int(q.iloc[index])
        order = np.array([prior, prior + increment])
        sales = dist.item_sales(index, order)
        profit = (prices[index] - salvage[index]) * sales + (salvage[index] - costs[index]) * order
        return float(profit[1] - profit[0]), 0.0

    purchased = q > 0
    at_limit = int((purchased & (q == available)).sum())
    lines = int(purchased.sum())
    rounding = 0.0
    headroom = np.minimum(remaining, np.minimum(destination_room, supplier_room))
    smaller = np.minimum(available - q, np.floor(headroom / cost))
    rounding_rows = (
        (smaller < block)
        & (smaller >= np.maximum(1, minimum.where(q == 0, 1)))
        & candidates["item_id"].isin(free)
    )
    rounding_spend = (smaller * cost).where(rounding_rows, 0.0)
    for index in np.argsort(-rounding_spend.to_numpy(), kind="stable").tolist():
        if rounding_spend.iloc[index] <= INR_TOLERANCE:
            break
        gain, penalty = marginal(index, candidates["item_id"].iloc[index], int(smaller.iloc[index]))
        if gain - penalty > INR_TOLERANCE:
            rounding = float(rounding_spend.iloc[index])
            break
    constraints = (
        ConstraintDiagnostic(
            "budget",
            budget,
            budget_used,
            budget - budget_used,
            abs(budget - budget_used) <= INR_TOLERANCE,
            "Acquisition spend in INR.",
        ),
        _share(
            "destination_share",
            budget,
            destination_share,
            destinations.loc[destinations.index.isin(eligible["destination_id"])],
        ),
        _share(
            "supplier_share",
            budget,
            supplier_share,
            suppliers.loc[suppliers.index.isin(eligible["supplier_id"])],
        ),
        ConstraintDiagnostic(
            "offer_availability",
            lines,
            at_limit,
            lines - at_limit,
            at_limit > 0,
            "Purchased lines at their available-units limit.",
        ),
        ConstraintDiagnostic(
            "lot_rounding",
            remaining,
            rounding,
            remaining - rounding,
            rounding > INR_TOLERANCE,
            "INR that could buy a smaller block on one eligible line if its lot size were relaxed.",
        ),
    )

    def explain(
        index: int, item_id: str, gain: float, penalty: float
    ) -> tuple[ExclusionReason, str]:
        increment = int(block.iloc[index])
        price = float(cost.iloc[index]) * increment
        if item_id not in allowed:
            return (
                "excluded_by_request",
                "The offer was outside the shortlist or explicitly excluded.",
            )
        if increment > available.iloc[index]:
            return (
                "no_availability",
                f"The offer has fewer than {increment} units for a first order.",
            )
        if price > remaining + INR_TOLERANCE:
            return (
                "budget_exhausted",
                f"The first order costs INR {price:.2f}, above the remaining budget.",
            )
        if price > destination_room.iloc[index] + INR_TOLERANCE:
            return "destination_cap", "Adding the first order would exceed this destination's cap."
        if price > supplier_room.iloc[index] + INR_TOLERANCE:
            return "supplier_cap", "Adding the first order would exceed this supplier's cap."
        if item_id not in modeled:
            return "other", "The offer was screened out before optimization."
        if item_id not in free:
            return "other", "Quantity was held at the incumbent value outside the active solve set."
        if gain < -INR_TOLERANCE and gain - penalty <= INR_TOLERANCE:
            return "negative_margin", f"The first order adds expected profit of INR {gain:.2f}."
        if gain > INR_TOLERANCE and gain <= penalty:
            return (
                "risk_penalty",
                f"The first order adds INR {gain:.2f} in expected profit and INR {penalty:.2f} in weighted tail loss.",
            )
        return (
            "other",
            f"The first order changes the objective by INR {gain - penalty:.2f}. "
            "The post-solve check found no applicable exclusion reason.",
        )

    positions = dict(zip(candidates["item_id"], range(len(candidates)), strict=True))
    exclusions = []
    for offer in score_items(candidates.loc[~purchased], rank_limit=50):
        index = positions[offer.item_id]
        row = candidates.iloc[index]
        increment = int(block.iloc[index])
        gain, penalty = marginal(index, offer.item_id, increment)
        reason, detail = explain(index, offer.item_id, gain, penalty)
        exclusions.append(
            ExcludedOffer(
                str(row["offer_id"]),
                offer.product_id,
                offer.product_name,
                offer.destination_name,
                str(row["supplier_name"]),
                offer.kind,
                offer.travel_week,
                offer.unit_cost,
                gain / increment,
                reason,
                detail,
            )
        )
    return constraints, tuple(exclusions)
