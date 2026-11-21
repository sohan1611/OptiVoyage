"""Five seasonal buying strategies under identical budget, caps, lots and availability.

Every strategy returns whole-lot integer units in item order that satisfy the
same first-stage restrictions as the optimizers: zero or at least the minimum
order, at most the offered availability, total spend within the INR budget and
destination/supplier spend within their shares of that budget. Only the oracle
sees realized outcomes.
"""

import numpy as np
import pandas as pd
from numpy.typing import NDArray
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_array, csr_array, hstack, vstack

from optivoyage.backtest.evaluate import Realized
from optivoyage.demand.baseline import QUANTILE_COLUMNS
from optivoyage.optimize.distributions import QuantileDistributions
from optivoyage.optimize.greedy import allocate_greedy
from optivoyage.optimize.milp import solve_portfolio
from optivoyage.risk.inputs import ScenarioInputs

IntArray = NDArray[np.int64]


def _columns(items: pd.DataFrame) -> tuple[IntArray, IntArray, IntArray, NDArray[np.float64]]:
    lots, minimum, available = (
        items[column].to_numpy(dtype=np.int64)
        for column in ("lot_size", "min_units", "available_units")
    )
    return lots, minimum, available, items["unit_cost"].to_numpy(dtype=np.float64)


def project_feasible(
    items: pd.DataFrame,
    desired: NDArray[np.float64],
    budget: float,
    max_destination_share: float,
    max_supplier_share: float,
) -> IntArray:
    """Round desired units down to a feasible portfolio by proportional group scaling.

    Each scaling step only lowers spend, so destination, supplier and budget
    limits hold together after one pass in that order.
    """
    lots, minimum, available, cost = _columns(items)

    def snap(units: NDArray[np.float64]) -> IntArray:
        capped = np.minimum(np.maximum(units, 0.0), (available // lots) * lots)
        q = (np.floor(capped / lots) * lots).astype(np.int64)
        return np.where(q >= minimum, q, 0).astype(np.int64)

    q = snap(np.asarray(desired, dtype=np.float64))
    for column, share in (
        ("destination_id", max_destination_share),
        ("supplier_id", max_supplier_share),
    ):
        codes = pd.factorize(items[column])[0]
        spend = np.bincount(codes, weights=q * cost)
        factor = np.minimum(
            1.0, np.divide(share * budget, spend, out=np.ones_like(spend), where=spend > 0)
        )
        q = snap(np.asarray(q * factor[codes], dtype=np.float64))
    total = float(q @ cost)
    if total > budget:
        q = snap(np.asarray(q * (budget / total), dtype=np.float64))
    return q


def naive_last_year(
    items: pd.DataFrame, budget: float, destination_share: float, supplier_share: float
) -> IntArray:
    """Buy the same stay week's booked units from a year earlier, scaled into the limits."""
    desired = items["last_year_units"].to_numpy(dtype=np.float64)
    return project_feasible(items, desired, budget, destination_share, supplier_share)


def proportional(
    items: pd.DataFrame, budget: float, destination_share: float, supplier_share: float
) -> IntArray:
    """Split the budget by last-year revenue share (per destination, then product)."""
    revenue = items["last_year_revenue"].to_numpy(dtype=np.float64)
    total = revenue.sum()
    if total <= 0:
        return np.zeros(len(items), dtype=np.int64)
    desired = budget * revenue / total / items["unit_cost"].to_numpy(dtype=np.float64)
    return project_feasible(items, desired, budget, destination_share, supplier_share)


def newsvendor_greedy(
    items: pd.DataFrame, budget: float, destination_share: float, supplier_share: float
) -> IntArray:
    """The fast greedy Lagrangian plan on the season's point-in-time quantiles."""
    distributions = QuantileDistributions(items[QUANTILE_COLUMNS].to_numpy(dtype=np.float64))
    allocation = allocate_greedy(
        items, budget, destination_share, supplier_share, distributions=distributions
    )
    return np.asarray(allocation.quantities, dtype=np.int64)


def optivoyage(
    items: pd.DataFrame,
    inputs: ScenarioInputs,
    budget: float,
    destination_share: float,
    supplier_share: float,
    *,
    risk_aversion: float,
    seed: int,
) -> IntArray:
    """The exact MILP+CVaR plan on 256 point-in-time scenarios (greedy fallback inside)."""
    solution = solve_portfolio(
        items,
        inputs.draw(n_scenarios=256, seed=seed),
        budget,
        risk_aversion,
        0.95,
        destination_share,
        supplier_share,
        time_limit=20,
    )
    if not solution.feasible:
        return np.zeros(len(items), dtype=np.int64)
    return np.asarray(solution.quantities, dtype=np.int64)


def oracle(
    items: pd.DataFrame,
    realized: Realized,
    budget: float,
    destination_share: float,
    supplier_share: float,
) -> IntArray:
    """Perfect-foresight optimum of realized profit under the same restrictions (exact MILP).

    Variables per row: lots bought (integer), an order indicator (binary) and
    units sold (continuous, at most realized demand). Profit equals
    sum((price - salvage) * sold + (salvage - cost) * bought), so any other
    strategy's feasible portfolio is a feasible point and scores no higher.
    """
    n = len(items)
    if n == 0:
        return np.zeros(0, dtype=np.int64)
    lots, minimum, available, cost = _columns(items)
    salvage = items["salvage_value"].to_numpy(dtype=np.float64)
    lot_cost = lots * cost
    max_lots = available // lots
    objective = -np.concatenate(
        [(salvage - cost) * lots, np.zeros(n), np.maximum(realized.price - salvage, 0.0)]
    )

    def diag(values: NDArray[np.float64]) -> csr_array:
        return csr_array(coo_array((values, (np.arange(n), np.arange(n))), shape=(n, n)))

    zero = csr_array((n, n))
    identity = diag(np.ones(n))
    rows = [
        hstack([diag(-lots.astype(float)), zero, identity]),  # sold <= bought
        hstack([diag(-lots.astype(float)), diag(minimum.astype(float)), zero]),  # bought >= min * y
        hstack(
            [diag(lots.astype(float)), diag(-(max_lots * lots).astype(float)), zero]
        ),  # bought <= cap * y
    ]
    upper = [np.zeros(n), np.zeros(n), np.zeros(n)]
    budget_row = np.concatenate([lot_cost, np.zeros(2 * n)])
    group_rows = [budget_row[None, :]]
    group_upper = [np.array([budget])]
    for column, share in (("destination_id", destination_share), ("supplier_id", supplier_share)):
        codes, uniques = pd.factorize(items[column])
        matrix = np.zeros((len(uniques), 3 * n))
        matrix[codes, np.arange(n)] = lot_cost
        group_rows.append(matrix)
        group_upper.append(np.full(len(uniques), share * budget))
    matrix = vstack([*rows, csr_array(np.vstack(group_rows))])
    constraint = LinearConstraint(
        matrix, -np.inf, np.concatenate([*upper, np.concatenate(group_upper)])
    )
    bounds = Bounds(
        np.zeros(3 * n),
        np.concatenate([max_lots.astype(float), np.ones(n), realized.demand]),
    )
    integrality = np.concatenate([np.ones(2 * n), np.zeros(n)])
    result = milp(
        objective,
        constraints=constraint,
        bounds=bounds,
        integrality=integrality,
        options={"mip_rel_gap": 0.0, "time_limit": 120.0},
    )
    if result.x is None:
        raise RuntimeError(f"Oracle MILP failed: {result.message}")
    return np.asarray(np.rint(np.asarray(result.x[:n], dtype=np.float64)) * lots, dtype=np.int64)
