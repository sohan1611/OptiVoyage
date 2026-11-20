"""Sparse two-stage integer purchasing with a portfolio loss-CVaR penalty."""

import logging
from dataclasses import dataclass
from time import perf_counter

import numpy as np
import pandas as pd
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix, csc_matrix

from optivoyage.demand.baseline import QUANTILE_COLUMNS, QUANTILES
from optivoyage.optimize._portfolio import (
    FloatArray,
    IntArray,
    PortfolioData,
    feasible_quantities,
    prepare_data,
    risk_objective,
    validate_options,
)
from optivoyage.optimize.distributions import QuantileDistributions
from optivoyage.optimize.greedy import allocate_greedy
from optivoyage.scenarios import ScenarioSet

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ModelSize:
    """Counts before solver presolve; demand ceilings are variable upper bounds."""

    items: int
    scenarios: int
    variables: int
    integer_variables: int
    constraints: int
    nonzeros: int


@dataclass(frozen=True, slots=True)
class PortfolioSolution:
    """Input-ordered integer units, INR objective and original solver diagnostics.

    Status codes are 0 optimal, 1 limit, 2 infeasible, 3 unbounded, 4 error.
    A fallback retains the solver status, clears its gap and records a warning.
    Feasibility is explicit because a greedy fallback may not meet min_items.
    """

    quantities: IntArray
    objective: float
    solver_status: int
    gap: float | None
    solve_seconds: float
    model_size: ModelSize
    fallback: bool
    message: str
    feasible: bool
    item_ids: tuple[str, ...]
    spend: float


@dataclass(frozen=True, slots=True)
class _Model:
    objective: FloatArray
    integrality: IntArray
    lower: FloatArray
    upper: FloatArray
    matrix: csc_matrix
    constraint_upper: FloatArray
    size: ModelSize


def _build_model(
    data: PortfolioData,
    budget: float,
    risk_aversion: float,
    alpha: float,
    destination_share: float,
    supplier_share: float,
    min_items: int | None,
) -> _Model:
    n = len(data.item_ids)
    s = len(data.demand)
    cells = n * s
    item = np.arange(n, dtype=np.int64)
    scenario = np.arange(s, dtype=np.int64)
    cell = np.arange(cells, dtype=np.int64)
    cell_items = np.tile(item, s)
    cell_scenarios = np.repeat(scenario, n)
    eta = 2 * n + cells
    u = eta + 1 + scenario
    variables = eta + 1 + s
    # Minimum activation always means at least one lot, including zero minima.
    first = np.maximum(1, data.minimum // data.lots + (data.minimum % data.lots > 0))
    upper_lots = data.available // data.lots
    objective = np.zeros(variables, dtype=np.float64)
    objective[:n] = data.purchase.mean(axis=0) * data.lots
    objective[2 * n : eta] = -data.margin.ravel() / s
    objective[eta] = risk_aversion
    objective[u] = risk_aversion / ((1 - alpha) * s)
    lower = np.zeros(variables, dtype=np.float64)
    lower[eta] = -np.inf
    upper = np.full(variables, np.inf, dtype=np.float64)
    upper[:n] = upper_lots
    upper[n : 2 * n] = 1
    upper[2 * n : eta] = data.demand.ravel()
    integrality = np.zeros(variables, dtype=np.int64)
    integrality[: 2 * n] = 1

    destination_start = 1
    supplier_start = destination_start + len(data.destinations)
    minimum_start = supplier_start + len(data.suppliers)
    maximum_start = minimum_start + n
    sales_start = maximum_start + n
    tail_start = sales_start + cells
    diversity_row = tail_start + s
    constraints = diversity_row + int(min_items is not None)
    spend = data.cost * data.lots
    # COO blocks cover all scenario-item pairs using broadcast/tile, never row loops.
    rows = [
        np.zeros(n, dtype=np.int64),
        destination_start + data.destination_codes,
        supplier_start + data.supplier_codes,
        minimum_start + item,
        minimum_start + item,
        maximum_start + item,
        maximum_start + item,
        sales_start + cell,
        sales_start + cell,
        tail_start + cell_scenarios,
        tail_start + cell_scenarios,
        tail_start + scenario,
        tail_start + scenario,
    ]
    columns = [
        item,
        item,
        item,
        item,
        n + item,
        item,
        n + item,
        cell_items,
        2 * n + cell,
        cell_items,
        2 * n + cell,
        np.full(s, eta, dtype=np.int64),
        u,
    ]
    values = [
        spend,
        spend,
        spend,
        -np.ones(n),
        first.astype(np.float64),
        np.ones(n),
        -upper_lots.astype(np.float64),
        -np.tile(data.lots, s).astype(np.float64),
        np.ones(cells),
        (data.purchase * data.lots).ravel(),
        -data.margin.ravel(),
        -np.ones(s),
        -np.ones(s),
    ]
    constraint_upper = np.zeros(constraints, dtype=np.float64)
    constraint_upper[0] = budget
    constraint_upper[destination_start:supplier_start] = destination_share * budget
    constraint_upper[supplier_start:minimum_start] = supplier_share * budget
    if min_items is not None:
        rows.append(np.full(n, diversity_row, dtype=np.int64))
        columns.append(n + item)
        values.append(-np.ones(n))
        constraint_upper[diversity_row] = -min_items
    matrix = coo_matrix(
        (np.concatenate(values), (np.concatenate(rows), np.concatenate(columns))),
        shape=(constraints, variables),
    ).tocsc()
    matrix.eliminate_zeros()
    size = ModelSize(n, s, variables, 2 * n, constraints, int(matrix.nnz))
    return _Model(objective, integrality, lower, upper, matrix, constraint_upper, size)


def _greedy_quantities(
    items: pd.DataFrame,
    data: PortfolioData,
    budget: float,
    destination_share: float,
    supplier_share: float,
) -> IntArray:
    if not len(items):
        return np.zeros(0, dtype=np.int64)
    distributions = None
    if not set(QUANTILE_COLUMNS).issubset(items.columns):
        distributions = QuantileDistributions(np.quantile(data.demand, QUANTILES, axis=0).T)
    return allocate_greedy(
        items, budget, destination_share, supplier_share, distributions=distributions
    ).quantities


def _finish_solution(
    items: pd.DataFrame,
    data: PortfolioData,
    budget: float,
    risk_aversion: float,
    alpha: float,
    destination_share: float,
    supplier_share: float,
    min_items: int | None,
    quantities: IntArray | None,
    status: int,
    gap: float | None,
    message: str,
    size: ModelSize,
    started: float,
) -> PortfolioSolution:
    greedy = _greedy_quantities(items, data, budget, destination_share, supplier_share)
    greedy_value = risk_objective(data, greedy, risk_aversion, alpha)
    if not min_items and greedy_value < 0:
        greedy = np.zeros(len(items), dtype=np.int64)
        greedy_value = 0.0
    candidate_valid = quantities is not None and feasible_quantities(
        data, quantities, budget, destination_share, supplier_share, min_items
    )
    value = (
        risk_objective(data, quantities, risk_aversion, alpha)
        if quantities is not None and candidate_valid
        else -np.inf
    )
    greedy_valid = feasible_quantities(
        data, greedy, budget, destination_share, supplier_share, min_items
    )
    fallback = not candidate_valid or (greedy_valid and greedy_value > value + 1e-7)
    if fallback:
        quantities, value, gap = greedy, greedy_value, None
        message += "; using greedy fallback"
        if not greedy_valid:
            message += "; fallback does not satisfy min_items; no feasible portfolio certified"
        logger.warning("%s", message)
    assert quantities is not None
    return PortfolioSolution(
        quantities,
        value,
        status,
        gap,
        perf_counter() - started,
        size,
        fallback,
        message,
        greedy_valid if fallback else True,
        data.item_ids,
        float(quantities @ data.cost),
    )


def solve_portfolio(
    items: pd.DataFrame,
    scenarios: ScenarioSet,
    budget: float,
    risk_aversion: float = 0.5,
    alpha: float = 0.95,
    max_destination_share: float = 0.25,
    max_supplier_share: float = 0.2,
    min_items: int | None = None,
    time_limit: float = 60,
    gap: float = 0.005,
) -> PortfolioSolution:
    """Buy whole lots under INR budget/caps, maximizing mean profit minus lambda CVaR.

    Supply screened economics rows (usually the top 300 from screen) and an
    aligned ScenarioSet (usually 256 in-sample draws). Extra scenario columns
    are allowed. Sales are continuous; activation and lot counts are integer.
    Retain a feasible time-limited incumbent, otherwise return an explicitly
    diagnosed greedy fallback. The returned objective is recomputed from sales.
    """
    started = perf_counter()
    validate_options(
        budget,
        risk_aversion,
        alpha,
        max_destination_share,
        max_supplier_share,
        min_items,
        time_limit,
        gap,
    )
    data = prepare_data(items, scenarios)
    model = _build_model(
        data, budget, risk_aversion, alpha, max_destination_share, max_supplier_share, min_items
    )
    quantities = None
    status, solver_gap, message = 4, None, "Solver did not run"
    try:
        remaining = time_limit - (perf_counter() - started)
        if remaining <= 0:
            status, message = 1, "Time limit exhausted during model construction"
        else:
            result = milp(
                model.objective,
                integrality=model.integrality,
                bounds=Bounds(model.lower, model.upper),
                constraints=LinearConstraint(model.matrix, -np.inf, model.constraint_upper),
                options={"time_limit": remaining, "mip_rel_gap": gap},
            )
            status, message = int(result.status), str(result.message)
            if status in (0, 1) and result.x is not None:
                raw_lots = np.asarray(result.x[: len(items)], dtype=np.float64)
                rounded = np.rint(raw_lots)
                if np.isfinite(raw_lots).all() and np.all(np.abs(raw_lots - rounded) <= 1e-5):
                    quantities = rounded.astype(np.int64) * data.lots
                else:
                    message += "; invalid integer incumbent"
                reported_gap = getattr(result, "mip_gap", None)
                if reported_gap is not None and np.isfinite(reported_gap):
                    solver_gap = float(reported_gap)
    except (RuntimeError, ValueError, OSError) as exc:
        message = f"MILP solver failed: {exc}"
    return _finish_solution(
        items,
        data,
        budget,
        risk_aversion,
        alpha,
        max_destination_share,
        max_supplier_share,
        min_items,
        quantities,
        status,
        solver_gap,
        message,
        model.size,
        started,
    )
