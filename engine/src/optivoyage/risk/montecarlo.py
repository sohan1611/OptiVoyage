"""Fresh Monte Carlo portfolio reports using shared economic and loss-tail accounting."""

from collections.abc import Sequence

import numpy as np
import pandas as pd
from numpy.typing import ArrayLike, NDArray

from optivoyage.optimize.evaluation import evaluate_portfolio
from optivoyage.risk.inputs import ScenarioInputs
from optivoyage.risk.models import (
    DestinationRisk,
    HistogramBin,
    RiskContribution,
    RiskReport,
    StressResult,
    StressTest,
)
from optivoyage.risk.stress import apply_stress


def _histogram(profit: NDArray[np.float64]) -> tuple[HistogramBin, ...]:
    lo, hi = np.quantile(profit, [0.005, 0.995])
    if lo == hi:
        # A point mass still needs forty finite, contiguous intervals.
        padding = max(0.5, abs(float(lo)) * 1e-6)
        lo, hi = lo - padding, hi + padding
    edges = np.linspace(lo, hi, 41)
    counts, _ = np.histogram(np.clip(profit, lo, hi), bins=edges)
    return tuple(
        HistogramBin(float(edges[i]), float(edges[i + 1]), int(counts[i])) for i in range(40)
    )


def simulate_plan(
    items: pd.DataFrame,
    quantities: ArrayLike,
    scenario_inputs: ScenarioInputs,
    n_scenarios: int = 10_000,
    *,
    seed: int,
    stresses: Sequence[StressTest] = (),
) -> RiskReport:
    """Evaluate N plan lines on fresh S x M draws with an explicit out-of-sample seed.

    Quantities follow item rows; M may exceed N and scenario columns are aligned
    by item_id. Money is INR, VaR/CVaR are signed 95% losses, and all lines are
    retained. Stress transforms reuse the baseline draws without resampling.
    Histogram intervals span P0.5 to P99.5, with outer counts absorbing tails.
    """
    if (
        isinstance(n_scenarios, bool)
        or not isinstance(n_scenarios, int)
        or not 1 <= n_scenarios <= 50_000
    ):
        raise ValueError("n_scenarios must be an integer in [1, 50000]")
    scenarios = scenario_inputs.draw(n_scenarios=n_scenarios, seed=seed)
    baseline = evaluate_portfolio(items, quantities, scenarios)
    stress_results = []
    for stress in stresses:
        stressed = apply_stress(stress, scenarios, scenario_inputs, items, quantities)
        result = evaluate_portfolio(items, quantities, stressed)
        stress_results.append(
            StressResult(
                stress.stress_id,
                stress.label,
                result.expected_profit,
                result.cvar95,
                result.probability_of_loss,
                result.expected_profit - baseline.expected_profit,
            )
        )
    line_ids = items.get("line_id", items["item_id"])
    if line_ids.isna().any() or line_ids.astype(str).duplicated().any():
        raise ValueError("Plan line IDs must be unique and nonmissing")
    contributions = tuple(
        RiskContribution(
            str(line_ids.iloc[i]),
            str(row.destination_id),
            float(row.cvar_contribution),
            float(row.expected_profit),
        )
        for i, row in enumerate(baseline.per_item.itertuples(index=False))
    )
    destinations = tuple(
        DestinationRisk(
            str(row.destination_id),
            float(row.spend),
            float(row.expected_profit),
            float(row.cvar_contribution),
        )
        for row in baseline.per_destination.itertuples(index=False)
    )
    spend = float(baseline.per_item["spend"].sum())
    destination_share = (
        max((row.spend for row in destinations), default=0.0) / spend if spend else 0.0
    )
    supplier_share = (
        float(baseline.per_item.groupby("supplier_id")["spend"].sum().max()) / spend
        if spend
        else 0.0
    )
    return RiskReport(
        scenario_inputs.plan_id,
        n_scenarios,
        baseline.expected_profit,
        baseline.profit_std,
        baseline.var95,
        baseline.cvar95,
        baseline.probability_of_loss,
        baseline.expected_sell_through,
        baseline.expected_unsold_units,
        baseline.expected_unsold_cost,
        baseline.expected_lost_sales,
        _histogram(baseline.scenario_profit),
        contributions,
        destinations,
        tuple(stress_results),
        min(1.0, destination_share),
        min(1.0, supplier_share),
    )
