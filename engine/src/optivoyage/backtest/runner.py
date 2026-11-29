"""Seasonal strategy comparison on the simulated twin, with point-in-time decisions.

For each requested season the forecaster is refitted on data observed before
the decision date, every strategy buys under the same INR budget and caps, and
realized profit is scored on the twin's hidden demand. The oracle is always
solved (it anchors ``share_of_oracle``) but reported only when requested.
"""

import logging
from collections.abc import Callable
from datetime import UTC, datetime, time

import numpy as np
from numpy.typing import NDArray

from optivoyage.backtest import strategies
from optivoyage.backtest.evaluate import (
    Realized,
    evaluation_store,
    realized_outcomes,
    realized_result,
)
from optivoyage.backtest.models import (
    LEGACY_DECISION_LEAD_WEEKS,
    BacktestReport,
    BacktestRequest,
    BacktestResult,
    BacktestSummary,
    StrategyId,
)
from optivoyage.backtest.point_in_time import (
    NoSeasonOffersError,
    SeasonContext,
    build_point_in_time,
)
from optivoyage.backtest.seasons import resolve_seasons
from optivoyage.data.store import DatasetStore
from optivoyage.optimize.evaluation import evaluate_portfolio

logger = logging.getLogger(__name__)
type Progress = Callable[[float, str], None]


def _no_progress(value: float, message: str) -> None:
    pass


def decide(
    strategy: StrategyId,
    context: SeasonContext,
    request: BacktestRequest,
    *,
    destination_share: float,
    supplier_share: float,
    realized: Realized | None = None,
) -> NDArray[np.int64]:
    """Return one strategy's whole-lot units for a season (oracle needs realized outcomes)."""
    items, budget = context.items, request.budget
    if strategy is StrategyId.NAIVE_LAST_YEAR:
        return strategies.naive_last_year(items, budget, destination_share, supplier_share)
    if strategy is StrategyId.PROPORTIONAL:
        return strategies.proportional(items, budget, destination_share, supplier_share)
    if strategy is StrategyId.NEWSVENDOR_GREEDY:
        return strategies.newsvendor_greedy(items, budget, destination_share, supplier_share)
    if strategy is StrategyId.OPTIVOYAGE:
        return strategies.optivoyage(
            items,
            context.scenario_inputs(),
            budget,
            destination_share,
            supplier_share,
            risk_aversion=request.risk_aversion,
            seed=request.seed,
        )
    if realized is None:
        raise ValueError("The oracle requires realized outcomes")
    return strategies.oracle(items, realized, budget, destination_share, supplier_share)


def run_backtest(
    store: DatasetStore,
    request: BacktestRequest,
    *,
    max_destination_share: float = 0.25,
    max_supplier_share: float = 0.2,
    progress: Progress = _no_progress,
) -> BacktestReport:
    """Compare strategies per season; deterministic for the request seed (amounts in INR).

    Raises ``ValueError`` naming every requested season the dataset cannot support.
    ``progress(value, message)`` is called at phase boundaries and may raise to cancel.
    """
    windows = resolve_seasons(
        store, request.seasons, decision_lead_weeks=request.decision_lead_weeks
    )
    hidden = evaluation_store(store)
    computed = [s for s in StrategyId if s in request.strategies or s is StrategyId.ORACLE]
    results: list[BacktestResult] = []
    oracle_profit: dict[str, float] = {}
    steps = len(windows) * (len(computed) + 1)
    step = 0
    for window in windows:
        progress(step / steps, f"Refitting forecasts for {window.season.value}")
        try:
            context = build_point_in_time(
                store,
                window,
                seed=request.seed,
                sale_price_calibration=request.sale_price_calibration,
                long_lead_pickup=request.long_lead_pickup,
            )
        except NoSeasonOffersError:
            if request.decision_lead_weeks == LEGACY_DECISION_LEAD_WEEKS:
                raise
            # A decision before any eligible offer buys nothing, even with perfect foresight.
            oracle_profit[window.season.value] = 0.0
            results.extend(
                BacktestResult(
                    strategy=strategy,
                    season=window.season,
                    spend=0.0,
                    realized_profit=0.0,
                    realized_roi=None,
                    sell_through=0.0,
                    unsold_units=0,
                    unsold_cost=0.0,
                    lost_sales_units=0,
                    cvar_95=None if strategy is StrategyId.ORACLE else 0.0,
                )
                for strategy in request.strategies
            )
            step += len(computed) + 1
            continue
        step += 1
        realized = realized_outcomes(hidden, context.items)
        reporting = context.scenario_inputs().draw(n_scenarios=10_000, seed=request.seed + 1)
        for strategy in computed:
            progress(step / steps, f"{window.season.value}: {strategy.value}")
            quantities = decide(
                strategy,
                context,
                request,
                destination_share=max_destination_share,
                supplier_share=max_supplier_share,
                realized=realized,
            )
            cvar = (
                None
                if strategy is StrategyId.ORACLE
                else float(evaluate_portfolio(context.items, quantities, reporting).cvar95)
            )
            result = realized_result(
                strategy, window.season, context.items, quantities, realized, cvar
            )
            if strategy is StrategyId.ORACLE:
                oracle_profit[window.season.value] = result.realized_profit
            if strategy in request.strategies:
                results.append(result)
            step += 1
    progress(1.0, "Summarizing")
    oracle_total = sum(oracle_profit.values())
    summary = []
    for strategy in request.strategies:
        rows = [result for result in results if result.strategy is strategy]
        total = sum(result.realized_profit for result in rows)
        ratios = [result.realized_roi for result in rows if result.realized_roi is not None]
        summary.append(
            BacktestSummary(
                strategy=strategy,
                total_realized_profit=total,
                mean_roi=sum(ratios) / len(ratios) if ratios else None,
                mean_sell_through=float(np.mean([result.sell_through for result in rows])),
                worst_season_profit=min(result.realized_profit for result in rows),
                share_of_oracle=total / oracle_total if oracle_total > 0 else 0.0,
            )
        )
    order = {season: index for index, season in enumerate(request.seasons)}
    results.sort(key=lambda r: (order[r.season], request.strategies.index(r.strategy)))
    return BacktestReport(
        request=request,
        results=tuple(results),
        summary=tuple(summary),
        generated_at=datetime.combine(store.config.as_of, time(), UTC),
    )
