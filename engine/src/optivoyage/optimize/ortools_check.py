"""Independent small-instance SCIP formulation for integer portfolio verification."""

from time import perf_counter

import numpy as np
import pandas as pd

from optivoyage.optimize._portfolio import prepare_data, validate_options
from optivoyage.optimize.milp import ModelSize, PortfolioSolution, _finish_solution
from optivoyage.scenarios import ScenarioSet

try:
    from ortools.linear_solver import pywraplp
except ImportError:
    pywraplp = None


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
    """Cross-check at most 20 items and 2,048 scenario-item pairs using SCIP.

    Economics, quantities and CVaR use the same INR/unit conventions as the
    sparse solver, but variables and constraints are built independently.
    Requires the optional ortools dependency and a SCIP-enabled installation.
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
    n, s = len(items), len(data.demand)
    if n > 20 or s * n > 2048:
        raise ValueError("SCIP cross-check is limited to 20 items and 2,048 scenario-item pairs")
    if pywraplp is None:
        raise ImportError("SCIP cross-check requires the optional ortools dependency")
    solver = pywraplp.Solver.CreateSolver("SCIP")
    if solver is None:
        raise RuntimeError("The installed OR-Tools does not provide the SCIP solver")
    solver.SetSolverSpecificParametersAsString(f"limits/gap = {gap}")
    infinity = solver.infinity()
    lots = [solver.IntVar(0, int(data.available[i] // data.lots[i]), f"n_{i}") for i in range(n)]
    active = [solver.BoolVar(f"y_{i}") for i in range(n)]
    sales = [
        [solver.NumVar(0, float(data.demand[j, i]), f"x_{j}_{i}") for i in range(n)]
        for j in range(s)
    ]
    eta = solver.NumVar(-infinity, infinity, "eta")
    excess = [solver.NumVar(0, infinity, f"u_{j}") for j in range(s)]
    budget_row = solver.Constraint(-infinity, budget)
    destinations = [
        solver.Constraint(-infinity, max_destination_share * budget) for _ in data.destinations
    ]
    suppliers = [solver.Constraint(-infinity, max_supplier_share * budget) for _ in data.suppliers]
    objective = solver.Objective()
    nonzeros = 0
    for i in range(n):
        lot = int(data.lots[i])
        unit_spend = float(data.cost[i]) * lot
        budget_row.SetCoefficient(lots[i], unit_spend)
        destinations[int(data.destination_codes[i])].SetCoefficient(lots[i], unit_spend)
        suppliers[int(data.supplier_codes[i])].SetCoefficient(lots[i], unit_spend)
        minimum = max(1, int(data.minimum[i]) // lot + int(data.minimum[i] % lot > 0))
        maximum = int(data.available[i]) // lot
        lower = solver.Constraint(-infinity, 0)
        lower.SetCoefficient(lots[i], -1)
        lower.SetCoefficient(active[i], minimum)
        upper = solver.Constraint(-infinity, 0)
        upper.SetCoefficient(lots[i], 1)
        upper.SetCoefficient(active[i], -maximum)
        objective.SetCoefficient(lots[i], -float(data.purchase[:, i].mean()) * lot)
        nonzeros += 6 + int(maximum != 0)
    for j in range(s):
        tail = solver.Constraint(-infinity, 0)
        tail.SetCoefficient(eta, -1)
        tail.SetCoefficient(excess[j], -1)
        nonzeros += 2
        for i in range(n):
            bound = solver.Constraint(-infinity, 0)
            bound.SetCoefficient(sales[j][i], 1)
            bound.SetCoefficient(lots[i], -int(data.lots[i]) * float(data.retention[j, i]))
            purchase = float(data.purchase[j, i]) * int(data.lots[i])
            margin = float(data.margin[j, i])
            tail.SetCoefficient(lots[i], purchase)
            tail.SetCoefficient(sales[j][i], -margin)
            objective.SetCoefficient(sales[j][i], margin / s)
            nonzeros += 2 + int(purchase != 0) + int(margin != 0)
        objective.SetCoefficient(excess[j], -risk_aversion / ((1 - alpha) * s))
    objective.SetCoefficient(eta, -risk_aversion)
    objective.SetMaximization()
    if min_items is not None:
        diversity = solver.Constraint(min_items, infinity)
        for variable in active:
            diversity.SetCoefficient(variable, 1)
        nonzeros += n
    size = ModelSize(n, s, solver.NumVariables(), 2 * n, solver.NumConstraints(), nonzeros)
    remaining = time_limit - (perf_counter() - started)
    quantities, reported_gap = None, None
    status, message = 1, "SCIP time limit exhausted during model construction"
    if remaining > 0:
        solver.SetTimeLimit(max(1, int(remaining * 1000)))
        result = solver.Solve()
        status = {0: 0, 1: 1, 2: 2, 3: 3}.get(result, 4)
        message = f"SCIP solve status {result}"
        if result in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE):
            quantities = np.rint([variable.solution_value() for variable in lots]).astype(np.int64)
            quantities *= data.lots
            value, bound = float(objective.Value()), float(objective.BestBound())
            if np.isfinite(bound):
                reported_gap = max(0.0, bound - value) / max(abs(value), 1e-12)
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
        reported_gap,
        message,
        size,
        started,
    )
