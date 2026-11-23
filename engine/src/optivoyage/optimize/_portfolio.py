"""Aligned portfolio inputs, scenario profits and empirical loss-tail weights."""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from numpy.typing import ArrayLike, NDArray

from optivoyage.scenarios import ScenarioSet

type FloatArray = NDArray[np.float64]
type IntArray = NDArray[np.int64]


@dataclass(frozen=True, slots=True)
class PortfolioData:
    """Validated N-vectors and S x N recourse coefficients in INR and units."""

    item_ids: tuple[str, ...]
    cost: FloatArray
    price: FloatArray
    salvage: FloatArray
    lots: IntArray
    minimum: IntArray
    available: IntArray
    destinations: tuple[str, ...]
    destination_codes: IntArray
    suppliers: tuple[str, ...]
    supplier_codes: IntArray
    demand: FloatArray
    margin: FloatArray
    purchase: FloatArray
    retention: FloatArray


def prepare_data(items: pd.DataFrame, scenarios: ScenarioSet) -> PortfolioData:
    """Validate economics and align scenario columns to the supplied candidate rows."""
    identifiers = ["item_id", "destination_id", "supplier_id"]
    economics = ["unit_cost", "selling_price", "salvage_value"]
    bounds = ["lot_size", "min_units", "available_units"]
    required = identifiers + economics + bounds
    missing = sorted(set(required) - set(items.columns))
    if missing:
        raise ValueError(f"Portfolio items require columns {missing}")
    if items[required].isna().any().any():
        raise ValueError("Portfolio economics, bounds and identifiers must be nonmissing")
    ids = tuple(items["item_id"].astype(str))
    if len(set(ids)) != len(ids) or any(not value for value in ids):
        raise ValueError("Portfolio item IDs must be unique and nonempty")
    values = items[economics + bounds].to_numpy(dtype=np.float64)
    if not np.isfinite(values).all():
        raise ValueError("Portfolio economics and unit bounds must be finite")
    cost, price, salvage, lots, minimum, available = values.T
    if (cost <= 0).any() or (price < 0).any() or (salvage < 0).any():
        raise ValueError("Unit costs must be positive; prices and salvage must be nonnegative")
    counts = values[:, 3:]
    if (
        (lots <= 0).any()
        or (counts < 0).any()
        or (counts >= 2**63).any()
        or (counts != np.floor(counts)).any()
    ):
        raise ValueError("Lot sizes must be positive integers; unit bounds nonnegative int64")
    scenario_ids = pd.Index(scenarios.item_ids)
    if scenario_ids.has_duplicates or scenario_ids.isna().any():
        raise ValueError("Scenario item IDs must be unique and nonmissing")
    columns = scenario_ids.get_indexer(ids)
    if (columns < 0).any():
        raise ValueError("Scenario item IDs must include every portfolio item")
    raw = (scenarios.demand, scenarios.price_multiplier, scenarios.cost_multiplier)
    shape = raw[0].shape
    if len(shape) != 2 or shape[0] == 0 or shape[1] != len(scenario_ids):
        raise ValueError("Scenario arrays must have shape (S > 0, number of scenario item IDs)")
    if any(array.shape != shape for array in raw):
        raise ValueError("Demand, price and cost scenario arrays must have identical shapes")
    demand, prices, costs = (np.asarray(array[:, columns], dtype=np.float64) for array in raw)
    if scenarios.sales_retention is not None and scenarios.sales_retention.shape != shape:
        raise ValueError("Scenario sales retention must have shape (S,N)")
    retention = (
        np.ones_like(demand)
        if scenarios.sales_retention is None
        else np.asarray(scenarios.sales_retention[:, columns], dtype=np.float64)
    )
    if (
        retention.shape != demand.shape
        or not np.isfinite(retention).all()
        or ((retention < 0) | (retention > 1)).any()
    ):
        raise ValueError("Scenario sales retention must have shape (S,N) and lie within [0,1]")
    if any(not np.isfinite(array).all() or (array < 0).any() for array in (demand, prices, costs)):
        raise ValueError("Scenario demands and multipliers must be finite and nonnegative")
    destinations, destination_codes = np.unique(
        items["destination_id"].astype(str), return_inverse=True
    )
    suppliers, supplier_codes = np.unique(items["supplier_id"].astype(str), return_inverse=True)
    margin = price * prices - salvage
    purchase = cost * costs - salvage
    if not np.isfinite(margin).all() or not np.isfinite(purchase).all():
        raise ValueError("Scenario-adjusted prices and costs must remain finite")
    return PortfolioData(
        ids,
        cost,
        price,
        salvage,
        lots.astype(np.int64),
        minimum.astype(np.int64),
        available.astype(np.int64),
        tuple(destinations),
        destination_codes.astype(np.int64),
        tuple(suppliers),
        supplier_codes.astype(np.int64),
        demand,
        margin,
        purchase,
        retention,
    )


def validate_options(
    budget: float,
    risk_aversion: float,
    alpha: float,
    max_destination_share: float,
    max_supplier_share: float,
    min_items: int | None,
    time_limit: float,
    gap: float,
) -> None:
    """Reject invalid monetary limits, risk parameters and solver controls."""
    if not np.isfinite(budget) or budget <= 0:
        raise ValueError("budget must be finite and positive INR")
    if not np.isfinite(risk_aversion) or risk_aversion < 0:
        raise ValueError("risk_aversion must be finite and nonnegative")
    if not np.isfinite(alpha) or not 0 < alpha < 1:
        raise ValueError("alpha must lie strictly inside (0, 1)")
    if not (0 < max_destination_share <= 1 and 0 < max_supplier_share <= 1):
        raise ValueError("Destination and supplier shares must lie in (0, 1]")
    if min_items is not None and (
        isinstance(min_items, bool) or not isinstance(min_items, int) or min_items < 0
    ):
        raise ValueError("min_items must be a nonnegative integer or None")
    if not np.isfinite(time_limit) or time_limit <= 0:
        raise ValueError("time_limit must be finite and positive seconds")
    if not np.isfinite(gap) or gap < 0:
        raise ValueError("gap must be finite and nonnegative")


def scenario_profits(data: PortfolioData, quantities: ArrayLike) -> tuple[FloatArray, FloatArray]:
    """Return optimal sold units and item profits, both S x N, for fixed quantities.

    Recourse may withhold a sale when its scenario price is below salvage, as
    permitted by the sales upper bounds. Zero-margin units are sold on ties.
    """
    q = np.asarray(quantities, dtype=np.float64)
    if q.shape != (len(data.item_ids),) or not np.isfinite(q).all() or (q < 0).any():
        raise ValueError("quantities must be a finite nonnegative N-vector in item row order")
    sales = np.where(data.margin >= 0, np.minimum(data.demand, q * data.retention), 0.0)
    profits = data.margin * sales - data.purchase * q
    return sales, profits


def loss_tail(losses: FloatArray, alpha: float) -> tuple[float, float, FloatArray]:
    """Return empirical loss VaR, RU CVaR and normalized tail weights at alpha.

    A fractional scenario at the quantile supplies exactly (1-alpha) probability
    mass; tied quantile losses share its weight equally. Losses may be negative.
    """
    var = float(np.quantile(losses, alpha, method="inverted_cdf"))
    mass = (1 - alpha) * len(losses)
    above = losses > var
    equal = losses == var
    weights = above.astype(np.float64) / mass
    weights[equal] = max(0.0, mass - int(above.sum())) / (int(equal.sum()) * mass)
    # Remove roundoff in the empirical probability mass, including tied tails.
    weights /= weights.sum()
    return var, float(weights @ losses), weights


def risk_objective(
    data: PortfolioData, quantities: ArrayLike, risk_aversion: float, alpha: float
) -> float:
    """Evaluate mean INR profit minus risk_aversion times empirical loss CVaR."""
    _, item_profits = scenario_profits(data, quantities)
    profit = item_profits.sum(axis=1)
    return float(profit.mean()) - risk_aversion * loss_tail(-profit, alpha)[1]


def feasible_quantities(
    data: PortfolioData,
    quantities: IntArray,
    budget: float,
    destination_share: float,
    supplier_share: float,
    min_items: int | None,
) -> bool:
    """Check all first-stage restrictions after integer rounding, in INR and units."""
    q = quantities
    spend = q * data.cost
    tolerance = 1e-7
    return bool(
        (q >= 0).all()
        and (q <= data.available).all()
        and (q % data.lots == 0).all()
        and ((q == 0) | (q >= data.minimum)).all()
        and np.count_nonzero(q) >= (min_items or 0)
        and spend.sum() <= budget + tolerance
        and (
            np.bincount(data.destination_codes, weights=spend, minlength=len(data.destinations))
            <= destination_share * budget + tolerance
        ).all()
        and (
            np.bincount(data.supplier_codes, weights=spend, minlength=len(data.suppliers))
            <= supplier_share * budget + tolerance
        ).all()
    )
