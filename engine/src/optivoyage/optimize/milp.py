"""Lot-hinge integer purchasing with exact scenario recourse and a loss-CVaR penalty."""

import logging
from dataclasses import dataclass
from time import perf_counter

import numpy as np
import pandas as pd
from scipy.optimize import Bounds, LinearConstraint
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
from optivoyage.optimize.solver import deterministic_milp as milp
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
    n, scenarios = len(data.item_ids), len(data.demand)
    item = np.arange(n, dtype=np.int64)
    scenario = np.arange(scenarios, dtype=np.int64)
    cell_items = np.tile(item, scenarios)
    cell_scenarios = np.repeat(scenario, n)
    maximum = data.available // data.lots
    first = np.maximum(1, (data.minimum + data.lots - 1) // data.lots)
    margin = np.maximum(data.margin, 0)
    lots = data.lots.astype(float)
    sales_lots = lots * data.retention
    bounded_demand = np.minimum(data.demand, data.available * data.retention)
    floor = np.floor(
        np.divide(
            bounded_demand, sales_lots, out=np.zeros_like(bounded_demand), where=sales_lots > 0
        )
    ).astype(np.int64)
    remainder = bounded_demand - floor * sales_lots
    below = margin * (sales_lots - remainder)
    above = margin * remainder
    # For integer x: min(D, lot*x) = lot*x - (lot-r)*(x-k)+ - r*(x-k-1)+.
    # Share each lot hinge across all scenarios, eliminating S*N sales variables.
    base_loss = data.purchase * lots - margin * sales_lots + np.where(floor == 0, below, 0)
    thresholds = np.concatenate([floor.ravel(), (floor + 1).ravel()])
    coefficients = np.concatenate([below.ravel(), above.ravel()])
    owners, draws = np.tile(cell_items, 2), np.tile(cell_scenarios, 2)
    active = (thresholds > 0) & (thresholds < maximum[owners]) & (coefficients > 0)
    pairs, inverse = np.unique(
        np.column_stack([owners[active], thresholds[active]]), axis=0, return_inverse=True
    )
    hinge_items, hinge_knots = pairs[:, 0], pairs[:, 1]
    hinges = len(pairs)
    hinge = 2 * n + np.arange(hinges, dtype=np.int64)
    eta = 2 * n + hinges
    u = eta + 1 + scenario
    variables = eta + 1 + scenarios
    # Monetary rows and the objective share a currency scale; lot rows stay unitless.
    scale = max(1.0, float(np.median(data.cost * lots))) if n else 1.0
    base_loss /= scale
    coefficients = coefficients[active] / scale
    objective = np.zeros(variables)
    objective[:n] = base_loss.mean(axis=0)
    objective[hinge] = np.bincount(inverse, weights=coefficients, minlength=hinges) / scenarios
    objective[eta] = risk_aversion
    objective[u] = risk_aversion / ((1 - alpha) * scenarios)
    lower = np.zeros(variables)
    lower[eta] = -np.inf
    upper = np.full(variables, np.inf)
    upper[:n], upper[n : 2 * n] = maximum, 1
    upper[hinge] = maximum[hinge_items] - hinge_knots
    integrality = np.zeros(variables, dtype=np.int64)
    integrality[: 2 * n] = 1
    destination_start = 1
    supplier_start = destination_start + len(data.destinations)
    minimum_start = supplier_start + len(data.suppliers)
    maximum_start = minimum_start + n
    hinge_start = maximum_start + n
    tail_start = hinge_start + hinges
    diversity_row = tail_start + scenarios
    constraints = diversity_row + int(min_items is not None)
    spend = data.cost * lots / scale
    rows = [
        np.zeros(n, dtype=np.int64),
        destination_start + data.destination_codes,
        supplier_start + data.supplier_codes,
        minimum_start + item,
        minimum_start + item,
        maximum_start + item,
        maximum_start + item,
        hinge_start + np.arange(hinges),
        hinge_start + np.arange(hinges),
        tail_start + cell_scenarios,
        tail_start + draws[active],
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
        hinge_items,
        hinge,
        cell_items,
        2 * n + inverse,
        np.full(scenarios, eta, dtype=np.int64),
        u,
    ]
    values = [
        spend,
        spend,
        spend,
        -np.ones(n),
        first.astype(float),
        np.ones(n),
        -maximum.astype(float),
        np.ones(hinges),
        -np.ones(hinges),
        base_loss.ravel(),
        coefficients,
        -np.ones(scenarios),
        -np.ones(scenarios),
    ]
    constraint_upper = np.zeros(constraints)
    constraint_upper[0] = budget / scale
    constraint_upper[destination_start:supplier_start] = destination_share * budget / scale
    constraint_upper[supplier_start:minimum_start] = supplier_share * budget / scale
    constraint_upper[hinge_start:tail_start] = hinge_knots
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
    size = ModelSize(n, scenarios, variables, 2 * n, constraints, int(matrix.nnz))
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
        if len(items):
            result = milp(
                model.objective,
                integrality=model.integrality,
                bounds=Bounds(model.lower, model.upper),
                constraints=LinearConstraint(model.matrix, -np.inf, model.constraint_upper),
                options={"time_limit": time_limit, "mip_rel_gap": gap},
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
    logger.info(
        "Portfolio solve: %s items x %s scenarios, status=%s, gap=%s, seconds=%.3f: %s",
        model.size.items,
        model.size.scenarios,
        status,
        solver_gap,
        perf_counter() - started,
        message,
    )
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
