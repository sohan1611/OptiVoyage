"""Historical evaluation of inventory strategies on the simulated twin.

``run_backtest`` compares the five ``StrategyId`` strategies across ``SeasonId``
windows with point-in-time decisions and realized profit from hidden demand.
"""

from typing import TYPE_CHECKING

from optivoyage.backtest.models import (
    BacktestReport,
    BacktestRequest,
    BacktestResult,
    BacktestSummary,
    SeasonId,
    SeasonSpec,
    StrategyId,
)
from optivoyage.backtest.seasons import supported_seasons

__all__ = [
    "BacktestReport",
    "BacktestRequest",
    "BacktestResult",
    "BacktestSummary",
    "SeasonId",
    "SeasonSpec",
    "StrategyId",
    "run_backtest",
    "supported_seasons",
]


if TYPE_CHECKING:
    from optivoyage.backtest.runner import run_backtest


def __getattr__(name: str) -> object:
    """Load historical evaluation only when its public runner is requested."""
    if name == "run_backtest":
        from optivoyage.backtest.runner import run_backtest

        return run_backtest
    raise AttributeError(name)
