"""Lot-hinge integer purchasing with exact scenario recourse and a loss-CVaR penalty."""

import logging
from dataclasses import dataclass, replace
from time import perf_counter
from typing import Literal

import numpy as np
import pandas as pd
from scipy.optimize import Bounds, LinearConstraint
from scipy.sparse import coo_matrix, csc_matrix, hstack, vstack

from optivoyage.demand.baseline import QUANTILE_COLUMNS, QUANTILES
from optivoyage.optimize._portfolio import (
    FloatArray,
    IntArray,
    PortfolioData,
    feasible_quantities,
    loss_tail,
    prepare_data,
    risk_objective,
    scenario_profit_matrix,
    validate_options,
)
from optivoyage.optimize.distributions import QuantileDistributions
from optivoyage.optimize.greedy import allocate_greedy
from optivoyage.optimize.solver import deterministic_milp as milp
from optivoyage.optimize.solver import effective_time_limit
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
class SolverInfo:
    """Requested planning mode, actual solver and reported MIP diagnostics."""

    requested: Literal["fast", "exact"]
    actual: Literal["greedy_lagrangian", "milp_cvar"]
    status: Literal["optimal", "feasible", "fallback", "heuristic"]
    gap: float | None = None
    time_limit_s: float | None = None
    fallback_reason: str | None = None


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
    time_limit_s: float | None

    @property
    def solver(self) -> SolverInfo:
        """Expose only certified optimality and gaps for the selected portfolio."""
        if self.fallback:
            return SolverInfo(
                "exact",
                "greedy_lagrangian",
                "fallback",
                time_limit_s=self.time_limit_s,
                fallback_reason=self.message,
            )
        return SolverInfo(
            "exact",
            "milp_cvar",
            "optimal" if self.solver_status == 0 else "feasible",
            self.gap,
            self.time_limit_s,
        )


@dataclass(frozen=True, slots=True)
class _Model:
    objective: FloatArray
    integrality: IntArray
    lower: FloatArray
    upper: FloatArray
    matrix: csc_matrix
    constraint_upper: FloatArray
    size: ModelSize
    hinge_items: IntArray
    hinge_knots: IntArray
    scale: float


def _reallocation_loss(data: PortfolioData, quantities: IntArray, incumbent: IntArray) -> float:
    increase = np.maximum(data.cost - data.salvage, 0)
    decrease = np.maximum(np.maximum(data.price, data.salvage) - data.cost, 0)
    return float(
        increase @ np.maximum(quantities - incumbent, 0)
        + decrease @ np.maximum(incumbent - quantities, 0)
    )


def _limit_reallocation_loss(
    model: _Model, data: PortfolioData, incumbent: IntArray, limit: float
) -> _Model:
    """Bound INR downside of quantity changes for any demand at unchanged prices."""
    n, offset = len(incumbent), model.size.variables
    item = np.arange(n)
    increase = np.maximum(data.cost - data.salvage, 0) / model.scale
    decrease = np.maximum(np.maximum(data.price, data.salvage) - data.cost, 0) / model.scale
    extra = coo_matrix(
        (
            np.r_[
                increase * data.lots, -np.ones(n), -decrease * data.lots, -np.ones(n), np.ones(n)
            ],
            (
                np.r_[item, item, n + item, n + item, np.full(n, 2 * n)],
                np.r_[item, offset + item, item, offset + item, offset + item],
            ),
        ),
        shape=(2 * n + 1, offset + n),
    )
    matrix = vstack(
        [hstack([model.matrix, csc_matrix((model.size.constraints, n))]), extra], format="csc"
    )
    return replace(
        model,
        objective=np.r_[model.objective, np.zeros(n)],
        integrality=np.r_[model.integrality, np.zeros(n, dtype=np.int64)],
        lower=np.r_[model.lower, np.zeros(n)],
        upper=np.r_[model.upper, np.full(n, np.inf)],
        matrix=matrix,
        constraint_upper=np.r_[
            model.constraint_upper, increase * incumbent, -decrease * incumbent, limit / model.scale
        ],
        size=replace(
            model.size, variables=offset + n, constraints=matrix.shape[0], nonzeros=int(matrix.nnz)
        ),
    )


def _reference_cut(
    model: _Model,
    data: PortfolioData,
    quantities: IntArray,
    risk_aversion: float,
    alpha: float,
    floor: float,
) -> _Model:
    """Add the exact expected-loss curve plus one valid weighted CVaR tail."""
    item_profits = scenario_profit_matrix(data, quantities)
    profits = item_profits.sum(axis=1)
    weights = np.full(len(profits), 1 / len(profits))
    if risk_aversion:
        weights += risk_aversion * loss_tail(-profits, alpha)[2]
    weighted_purchase = weights @ data.purchase
    coefficients = np.zeros(model.size.variables)
    n = len(quantities)
    for i in range(n):
        if model.lower[i] == model.upper[i]:
            if quantities[i] > 0:
                item_loss = -item_profits[:, i]
                coefficients[i] = float(weights @ item_loss) / (quantities[i] / data.lots[i])
            continue
        maximum = int(data.available[i] // data.lots[i])
        if not maximum:
            continue
        sales_lot = data.lots[i] * data.retention[:, i]
        bounded = np.minimum(data.demand[:, i], maximum * sales_lot)
        knots = np.floor(
            np.divide(bounded, sales_lot, out=np.zeros_like(bounded), where=sales_lot > 0)
        ).astype(np.int64)
        remainder = bounded - knots * sales_lot
        margin = np.maximum(data.margin[:, i], 0)
        below, above = margin * (sales_lot - remainder), margin * remainder
        coefficients[i] = weighted_purchase[i] * data.lots[i] + float(
            weights @ (-margin * sales_lot + np.where(knots == 0, below, 0))
        )
        bends = np.bincount(knots, weights=weights * below, minlength=maximum + 2) + np.bincount(
            knots + 1, weights=weights * above, minlength=maximum + 2
        )
        hinges = np.flatnonzero(model.hinge_items == i)
        coefficients[2 * n + hinges] = bends[model.hinge_knots[hinges]]
    row = csc_matrix((coefficients / model.scale)[None, :])
    matrix = vstack([model.matrix, row], format="csc")
    return replace(
        model,
        matrix=matrix,
        constraint_upper=np.r_[model.constraint_upper, -floor / model.scale],
        size=replace(model.size, constraints=model.size.constraints + 1, nonzeros=int(matrix.nnz)),
    )


def _build_model(
    data: PortfolioData,
    budget: float,
    risk_aversion: float,
    alpha: float,
    destination_share: float,
    supplier_share: float,
    min_items: int | None,
    objective_floor: float | None = None,
    fixed_quantities: IntArray | None = None,
    complete_hinges: bool = False,
    minimum_quantities: IntArray | None = None,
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
    base_loss = np.asfortranarray(
        data.purchase * lots - margin * sales_lots + np.where(floor == 0, below, 0)
    )
    thresholds = np.concatenate([floor.ravel(), (floor + 1).ravel()])
    coefficients = np.concatenate([below.ravel(), above.ravel()])
    owners, draws = np.tile(cell_items, 2), np.tile(cell_scenarios, 2)
    active = (thresholds > 0) & (thresholds < maximum[owners]) & (coefficients > 0)
    pairs, inverse = np.unique(
        np.column_stack([owners[active], thresholds[active]]), axis=0, return_inverse=True
    )
    if complete_hinges:
        counts = np.maximum(0, maximum - 1)
        starts = np.r_[0, np.cumsum(counts)]
        pairs = (
            np.column_stack(
                [
                    np.repeat(item, counts),
                    np.concatenate([np.arange(1, max(1, int(limit))) for limit in maximum]),
                ]
            )
            if n
            else np.empty((0, 2), dtype=np.int64)
        )
        inverse = starts[owners[active]] + thresholds[active] - 1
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
    if minimum_quantities is not None:
        lower[:n] = minimum_quantities // data.lots
        lower[n : 2 * n] = minimum_quantities > 0
    if fixed_quantities is not None:
        fixed = fixed_quantities >= 0
        fixed_lots = fixed_quantities / data.lots
        lower[:n][fixed] = upper[:n][fixed] = fixed_lots[fixed]
        lower[n : 2 * n][fixed] = upper[n : 2 * n][fixed] = fixed_quantities[fixed] > 0
        fixed_hinges = fixed[hinge_items]
        hinge_values = np.maximum(0, fixed_lots[hinge_items] - hinge_knots)
        lower[hinge[fixed_hinges]] = upper[hinge[fixed_hinges]] = hinge_values[fixed_hinges]
    integrality = np.zeros(variables, dtype=np.int64)
    integrality[: 2 * n] = 1
    destination_start = 1
    supplier_start = destination_start + len(data.destinations)
    minimum_start = supplier_start + len(data.suppliers)
    maximum_start = minimum_start + n
    hinge_start = maximum_start + n
    tail_start = hinge_start + hinges
    diversity_row = tail_start + scenarios
    floor_row = diversity_row + int(min_items is not None)
    constraints = floor_row + int(objective_floor is not None)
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
    if objective_floor is not None:
        nonzero = np.flatnonzero(objective)
        rows.append(np.full(len(nonzero), floor_row, dtype=np.int64))
        columns.append(nonzero)
        values.append(objective[nonzero])
        constraint_upper[floor_row] = -objective_floor / scale
    matrix = coo_matrix(
        (np.concatenate(values), (np.concatenate(rows), np.concatenate(columns))),
        shape=(constraints, variables),
    ).tocsc()
    matrix.eliminate_zeros()
    size = ModelSize(n, scenarios, variables, 2 * n, constraints, int(matrix.nnz))
    return _Model(
        objective,
        integrality,
        lower,
        upper,
        matrix,
        constraint_upper,
        size,
        hinge_items,
        hinge_knots,
        scale,
    )


def _greedy_quantities(
    items: pd.DataFrame,
    data: PortfolioData,
    budget: float,
    destination_share: float,
    supplier_share: float,
    minimum_quantities: IntArray | None,
) -> IntArray:
    if not len(items):
        return np.zeros(0, dtype=np.int64)
    distributions = None
    if not set(QUANTILE_COLUMNS).issubset(items.columns):
        distributions = QuantileDistributions(np.quantile(data.demand, QUANTILES, axis=0).T)
    return allocate_greedy(
        items,
        budget,
        destination_share,
        supplier_share,
        distributions=distributions,
        minimum_quantities=minimum_quantities,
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
    incumbent_quantities: IntArray | None = None,
    reference_data: PortfolioData | None = None,
    reference_floor: float | None = None,
    fixed_quantities: IntArray | None = None,
    max_reallocation_loss: float | None = None,
    time_limit_s: float | None = None,
    minimum_quantities: IntArray | None = None,
) -> PortfolioSolution:
    greedy = _greedy_quantities(
        items, data, budget, destination_share, supplier_share, minimum_quantities
    )
    greedy_value = risk_objective(data, greedy, risk_aversion, alpha)
    if minimum_quantities is not None and not min_items:
        floor_value = risk_objective(data, minimum_quantities, risk_aversion, alpha)
        if floor_value > greedy_value:
            greedy, greedy_value = minimum_quantities.copy(), floor_value
    elif not min_items and greedy_value < 0:
        greedy = np.zeros(len(items), dtype=np.int64)
        greedy_value = 0.0
    if incumbent_quantities is not None:
        incumbent_value = risk_objective(data, incumbent_quantities, risk_aversion, alpha)
        reference_valid = (
            reference_data is None
            or reference_floor is None
            or risk_objective(reference_data, greedy, risk_aversion, alpha)
            >= reference_floor - 1e-6
        )
        fixed_valid = fixed_quantities is None or np.all(
            (fixed_quantities < 0) | (greedy == fixed_quantities)
        )
        loss_valid = (
            max_reallocation_loss is None
            or _reallocation_loss(data, greedy, incumbent_quantities)
            <= max_reallocation_loss + 1e-6
        )
        if (
            incumbent_value > greedy_value
            or not reference_valid
            or not fixed_valid
            or not loss_valid
            or not feasible_quantities(
                data, greedy, budget, destination_share, supplier_share, min_items
            )
        ):
            greedy, greedy_value = incumbent_quantities.copy(), incumbent_value
    candidate_valid = quantities is not None and feasible_quantities(
        data, quantities, budget, destination_share, supplier_share, min_items
    )
    if candidate_valid and minimum_quantities is not None:
        assert quantities is not None
        candidate_valid = bool(np.all(quantities >= minimum_quantities))
    if candidate_valid and fixed_quantities is not None:
        candidate_valid = bool(np.all((fixed_quantities < 0) | (quantities == fixed_quantities)))
    if candidate_valid and max_reallocation_loss is not None:
        assert quantities is not None
        assert incumbent_quantities is not None
        candidate_valid = (
            _reallocation_loss(data, quantities, incumbent_quantities)
            <= max_reallocation_loss + 1e-6
        )
    if candidate_valid and reference_data is not None and reference_floor is not None:
        assert quantities is not None
        candidate_valid = (
            risk_objective(reference_data, quantities, risk_aversion, alpha)
            >= reference_floor - 1e-6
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
        if candidate_valid:
            message += "; greedy incumbent has a better evaluated objective"
        elif quantities is not None:
            message += "; solver incumbent failed portfolio validation"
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
        time_limit_s,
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
    *,
    incumbent_quantities: IntArray | None = None,
    free_item_ids: tuple[str, ...] | None = None,
    reference_scenarios: ScenarioSet | None = None,
    max_reallocation_loss: float | None = None,
    minimum_quantities: IntArray | None = None,
) -> PortfolioSolution:
    """Buy whole lots under INR budget/caps, maximizing mean profit minus lambda CVaR.

    Supply screened economics rows including every incumbent purchase and an
    aligned ScenarioSet (usually 256 in-sample draws). Extra scenario columns
    are allowed. Sales are continuous; activation and lot counts are integer.
    Retain a feasible time-limited incumbent, otherwise return an explicitly
    diagnosed greedy fallback. The returned objective is recomputed from sales.
    Optional feasible incumbent units supply a model objective floor and survive
    solver failure. With free_item_ids, other rows stay fixed to the incumbent;
    their spend and joint scenario profit remain in every constraint.
    Optional reference draws add a second objective floor at the incumbent;
    deterministic convex-loss cuts enforce it without enlarging scenario recourse.
    An optional INR reallocation-loss cap bounds the demand-independent downside
    of changing incumbent units at unchanged selling prices and acquisition costs.
    Optional feasible item-ordered unit floors apply to the MILP and its fallback.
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
    if minimum_quantities is not None and (
        minimum_quantities.shape != (len(items),)
        or not np.issubdtype(minimum_quantities.dtype, np.integer)
        or not feasible_quantities(
            data, minimum_quantities, budget, max_destination_share, max_supplier_share, None
        )
    ):
        raise ValueError("minimum_quantities must be feasible whole-lot floors in item order")
    objective_floor, fixed_quantities = None, None
    if incumbent_quantities is not None:
        incumbent_quantities = np.asarray(incumbent_quantities)
        if (
            incumbent_quantities.shape != (len(items),)
            or not np.issubdtype(incumbent_quantities.dtype, np.integer)
            or (
                minimum_quantities is not None and (incumbent_quantities < minimum_quantities).any()
            )
            or not feasible_quantities(
                data,
                incumbent_quantities,
                budget,
                max_destination_share,
                max_supplier_share,
                min_items,
            )
        ):
            raise ValueError(
                "incumbent_quantities must be a feasible integer N-vector in item order"
            )
        objective_floor = risk_objective(data, incumbent_quantities, risk_aversion, alpha)
    if free_item_ids is not None:
        if incumbent_quantities is None or not set(free_item_ids).issubset(data.item_ids):
            raise ValueError("free_item_ids require an incumbent and must identify portfolio rows")
        fixed_quantities = np.where(
            items["item_id"].isin(free_item_ids), -1, incumbent_quantities
        ).astype(np.int64)
    model = _build_model(
        data,
        budget,
        risk_aversion,
        alpha,
        max_destination_share,
        max_supplier_share,
        min_items,
        objective_floor,
        fixed_quantities,
        reference_scenarios is not None,
        minimum_quantities,
    )
    if max_reallocation_loss is not None:
        if (
            incumbent_quantities is None
            or not np.isfinite(max_reallocation_loss)
            or max_reallocation_loss < 0
        ):
            raise ValueError(
                "max_reallocation_loss requires an incumbent and finite nonnegative INR"
            )
        model = _limit_reallocation_loss(model, data, incumbent_quantities, max_reallocation_loss)
    reference, reference_floor = None, None
    if reference_scenarios is not None:
        if incumbent_quantities is None:
            raise ValueError("reference_scenarios require incumbent_quantities")
        reference = prepare_data(items, reference_scenarios)
        reference_floor = risk_objective(reference, incumbent_quantities, risk_aversion, alpha)
        model = _reference_cut(
            model, reference, incumbent_quantities, risk_aversion, alpha, reference_floor
        )
    quantities = None
    status, solver_gap, message = 4, None, "Solver did not run"
    try:
        if len(items):
            for _ in range(32):
                result = milp(
                    model.objective,
                    integrality=model.integrality,
                    bounds=Bounds(model.lower, model.upper),
                    constraints=LinearConstraint(model.matrix, -np.inf, model.constraint_upper),
                    options={"time_limit": time_limit, "mip_rel_gap": gap},
                )
                status, message = int(result.status), str(result.message)
                if status not in (0, 1) or result.x is None:
                    break
                raw_lots = np.asarray(result.x[: len(items)], dtype=np.float64)
                rounded = np.rint(raw_lots)
                if np.isfinite(raw_lots).all() and np.all(np.abs(raw_lots - rounded) <= 1e-5):
                    quantities = rounded.astype(np.int64) * data.lots
                else:
                    message += "; invalid integer incumbent"
                    break
                reported_gap = getattr(result, "mip_gap", None)
                if reported_gap is not None and np.isfinite(reported_gap):
                    solver_gap = float(reported_gap)
                if reference is None or reference_floor is None:
                    break
                if (
                    risk_objective(reference, quantities, risk_aversion, alpha)
                    >= reference_floor - 1e-6
                ):
                    break
                model = _reference_cut(
                    model, reference, quantities, risk_aversion, alpha, reference_floor
                )
                quantities = None
            else:
                status, solver_gap = 1, None
                message = "Reference objective separation reached its deterministic 32-cut limit"
    except (RuntimeError, ValueError, OSError) as exc:
        status, solver_gap, quantities = 4, None, None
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
        incumbent_quantities,
        reference,
        reference_floor,
        fixed_quantities,
        max_reallocation_loss,
        effective_time_limit(time_limit) if len(items) else None,
        minimum_quantities,
    )
