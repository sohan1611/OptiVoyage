"""Vectorized scenario reporting with additive Euler loss-CVaR attribution."""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from numpy.typing import ArrayLike

from optivoyage.optimize._portfolio import FloatArray, loss_tail, prepare_data, scenario_profits
from optivoyage.scenarios import ScenarioSet


@dataclass(frozen=True, slots=True)
class PortfolioEvaluation:
    """INR profit/loss statistics, unit outcomes and aligned item/destination tables.

    VaR/CVaR refer to losses at 95%, so profitable tails have negative values.
    Standard deviation uses the population convention. Unsold cost is gross
    scenario acquisition cost before salvage; sell-through is a unit fraction.
    """

    expected_profit: float
    profit_std: float
    var95: float
    cvar95: float
    probability_of_loss: float
    expected_sell_through: float
    expected_units_sold: float
    expected_unsold_units: float
    expected_unsold_cost: float
    expected_lost_sales: float
    per_item: pd.DataFrame
    per_destination: pd.DataFrame
    scenario_profit: FloatArray


def evaluate_portfolio(
    items: pd.DataFrame, quantities: ArrayLike, scenarios: ScenarioSet
) -> PortfolioEvaluation:
    """Evaluate N purchased quantities against any S x N demand/price/cost draws.

    For reporting, generate 10,000 fresh out-of-sample scenarios with a distinct
    seed. Item rows may subset/reorder scenario columns. CVaR contributions use
    the same fractional, tie-balanced worst 5% tail weights as the portfolio,
    hence sum to its CVaR. Recourse withholds sales priced below salvage.
    """
    data = prepare_data(items, scenarios)
    sales, profits = scenario_profits(data, quantities)
    q = np.asarray(quantities, dtype=np.float64)
    total_profit = profits.sum(axis=1)
    var, cvar, weights = loss_tail(-total_profit, 0.95)
    sold = sales.mean(axis=0)
    unsold = q - sold
    unsold_cost = ((q - sales) * (data.purchase + data.salvage)).mean(axis=0)
    lost = (data.demand - sales).mean(axis=0)
    per_item = pd.DataFrame(
        {
            "item_id": data.item_ids,
            "destination_id": np.asarray(data.destinations, dtype=str)[data.destination_codes],
            "supplier_id": np.asarray(data.suppliers, dtype=str)[data.supplier_codes],
            "quantity": q,
            "spend": q * data.cost,
            "expected_profit": profits.mean(axis=0),
            "cvar_contribution": -(weights @ profits),
            "expected_units_sold": sold,
            "expected_unsold_units": unsold,
            "expected_unsold_cost": unsold_cost,
            "expected_lost_sales": lost,
        }
    )
    per_destination = per_item.groupby("destination_id", sort=True, as_index=False).sum(
        numeric_only=True
    )
    for frame in (per_item, per_destination):
        units = frame["quantity"].to_numpy(dtype=np.float64)
        frame["expected_sell_through"] = np.divide(
            frame["expected_units_sold"].to_numpy(dtype=np.float64),
            units,
            out=np.zeros_like(units),
            where=units > 0,
        )
    return PortfolioEvaluation(
        float(total_profit.mean()),
        float(total_profit.std()),
        var,
        cvar,
        float((total_profit < 0).mean()),
        float(sold.sum() / q.sum()) if q.sum() else 0.0,
        float(sold.sum()),
        float(unsold.sum()),
        float(unsold_cost.sum()),
        float(lost.sum()),
        per_item,
        per_destination,
        total_profit,
    )
