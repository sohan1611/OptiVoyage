"""Historical evaluation of inventory strategies on the simulated twin.

``run_backtest`` compares the five ``StrategyId`` strategies across ``SeasonId``
windows with point-in-time decisions and realized profit from hidden demand.
"""

from optivoyage.backtest.models import (
    BacktestReport,
    BacktestRequest,
    BacktestResult,
    BacktestSummary,
    SeasonId,
    StrategyId,
)
from optivoyage.backtest.runner import run_backtest
from optivoyage.backtest.seasons import supported_seasons

__all__ = [
    "BacktestReport",
    "BacktestRequest",
    "BacktestResult",
    "BacktestSummary",
    "SeasonId",
    "StrategyId",
    "run_backtest",
    "supported_seasons",
]
