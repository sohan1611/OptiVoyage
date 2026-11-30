"""Out-of-sample profit/loss frontier and deterministic geometric knee selection."""

from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass

import numpy as np
import pandas as pd

from optivoyage.optimize._portfolio import IntArray
from optivoyage.optimize.evaluation import evaluate_portfolio
from optivoyage.optimize.milp import PortfolioSolution, solve_portfolio
from optivoyage.scenarios import ScenarioSet


@dataclass(frozen=True, slots=True)
class FrontierPoint:
    """One risk weight, nominal INR spend and fresh-sample loss/profit statistics."""

    risk_aversion: float
    spend: float
    expected_profit: float
    var95: float
    cvar95: float
    probability_of_loss: float
    solution: PortfolioSolution


@dataclass(frozen=True, slots=True)
class EfficientFrontier:
    """Points in requested weight order and their maximum-distance knee index."""

    points: tuple[FrontierPoint, ...]
    knee_index: int


@dataclass(frozen=True, slots=True)
class _Task:
    items: pd.DataFrame
    in_sample: ScenarioSet
    out_sample: ScenarioSet
    budget: float
    risk_aversion: float
    alpha: float
    destination_share: float
    supplier_share: float
    min_items: int | None
    time_limit: float
    gap: float
    minimum_quantities: IntArray | None


def _solve_point(task: _Task) -> FrontierPoint:
    solution = solve_portfolio(
        task.items,
        task.in_sample,
        task.budget,
        task.risk_aversion,
        task.alpha,
        task.destination_share,
        task.supplier_share,
        task.min_items,
        task.time_limit,
        task.gap,
        minimum_quantities=task.minimum_quantities,
    )
    if not solution.feasible:
        raise ValueError(f"No feasible frontier portfolio: {solution.message}")
    evaluation = evaluate_portfolio(task.items, solution.quantities, task.out_sample)
    return FrontierPoint(
        task.risk_aversion,
        solution.spend,
        evaluation.expected_profit,
        evaluation.var95,
        evaluation.cvar95,
        evaluation.probability_of_loss,
        solution,
    )


def _knee_index(points: tuple[FrontierPoint, ...]) -> int:
    if len(points) <= 2:
        return 0
    weights = np.asarray([point.risk_aversion for point in points])
    coordinates = np.asarray([(point.cvar95, point.expected_profit) for point in points])
    start = coordinates[int(weights.argmin())]
    chord = coordinates[int(weights.argmax())] - start
    length_squared = float(chord @ chord)
    if length_squared == 0:
        return int(weights.argmin())
    offset = coordinates - start
    projection = np.clip((offset @ chord) / length_squared, 0, 1)
    distances = np.linalg.norm(offset - projection[:, None] * chord, axis=1)
    return int(distances.argmax())


def efficient_frontier(
    items: pd.DataFrame,
    in_sample: ScenarioSet,
    out_sample: ScenarioSet,
    budget: float,
    risk_aversions: tuple[float, ...] = (0, 0.1, 0.25, 0.5, 1, 2),
    alpha: float = 0.95,
    max_destination_share: float = 0.25,
    max_supplier_share: float = 0.2,
    min_items: int | None = None,
    time_limit: float = 60,
    gap: float = 0.005,
    *,
    parallel: bool = False,
    max_workers: int | None = None,
    minimum_quantities: IntArray | None = None,
) -> EfficientFrontier:
    """Solve risk weights in order and evaluate each on independent reporting draws.

    Use 256 in-sample and 10,000 fresh out-of-sample scenarios for reporting;
    smaller samples are supported for diagnostics. Distinct seeds and separate
    demand arrays prevent accidental sample reuse. VaR/CVaR are 95% losses even
    if optimization alpha differs. Optional processes parallelize entire solves;
    callers using processes on Windows must protect their main entry point.
    Optional item-ordered unit floors apply at every risk weight.
    """
    if not risk_aversions or any(not np.isfinite(x) or x < 0 for x in risk_aversions):
        raise ValueError("risk_aversions must be a nonempty sequence of finite nonnegative weights")
    if max_workers is not None and (
        isinstance(max_workers, bool) or not isinstance(max_workers, int) or max_workers <= 0
    ):
        raise ValueError("max_workers must be a positive integer or None")
    if (
        in_sample is out_sample
        or in_sample.seed == out_sample.seed
        or np.shares_memory(in_sample.demand, out_sample.demand)
    ):
        raise ValueError("Out-of-sample reporting requires fresh scenarios with a distinct seed")
    tasks = [
        _Task(
            items,
            in_sample,
            out_sample,
            budget,
            float(weight),
            alpha,
            max_destination_share,
            max_supplier_share,
            min_items,
            time_limit,
            gap,
            minimum_quantities,
        )
        for weight in risk_aversions
    ]
    if parallel:
        with ProcessPoolExecutor(max_workers=max_workers) as pool:
            points = tuple(pool.map(_solve_point, tasks))
    else:
        points = tuple(_solve_point(task) for task in tasks)
    return EfficientFrontier(points, _knee_index(points))
