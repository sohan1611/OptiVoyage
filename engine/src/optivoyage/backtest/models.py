"""Frozen seasonal strategy contracts; money is INR and ratios are dimensionless."""

from dataclasses import asdict, dataclass
from datetime import datetime
from enum import StrEnum
from math import isfinite


class StrategyId(StrEnum):
    NAIVE_LAST_YEAR = "naive_last_year"
    PROPORTIONAL = "proportional"
    NEWSVENDOR_GREEDY = "newsvendor_greedy"
    OPTIVOYAGE = "optivoyage"
    ORACLE = "oracle"


class SeasonId(StrEnum):
    DIWALI_2024 = "diwali_2024"
    CHRISTMAS_2024 = "christmas_2024"
    SUMMER_2025 = "summer_2025"
    DIWALI_2025 = "diwali_2025"
    CHRISTMAS_2025 = "christmas_2025"
    SUMMER_2026 = "summer_2026"


@dataclass(frozen=True, slots=True)
class BacktestRequest:
    """Maximum INR spend per season, explicit seed and requested strategy/season IDs."""

    budget: float
    seed: int
    strategies: tuple[StrategyId, ...] = tuple(StrategyId)
    seasons: tuple[SeasonId, ...] = tuple(SeasonId)
    risk_aversion: float = 0.5

    def __post_init__(self) -> None:
        if (
            isinstance(self.budget, bool)
            or not isfinite(self.budget)
            or not 0 < self.budget <= 1e10
        ):
            raise ValueError("budget must be positive finite INR, at most 10000000000")
        if isinstance(self.seed, bool) or not isinstance(self.seed, int) or self.seed < 0:
            raise ValueError("seed must be a nonnegative integer")
        if not isfinite(self.risk_aversion) or self.risk_aversion < 0:
            raise ValueError("risk_aversion must be finite and nonnegative")
        strategies = tuple(StrategyId(value) for value in self.strategies)
        seasons = tuple(SeasonId(value) for value in self.seasons)
        if not strategies or len(set(strategies)) != len(strategies):
            raise ValueError("strategies must be nonempty and unique")
        if not seasons or len(set(seasons)) != len(seasons):
            raise ValueError("seasons must be nonempty and unique")
        object.__setattr__(self, "strategies", strategies)
        object.__setattr__(self, "seasons", seasons)

    def to_dict(self) -> dict[str, object]:
        """Return JSON-ready fields with arrays and string enum values."""
        return {
            "budget": float(self.budget),
            "seed": self.seed,
            "strategies": [value.value for value in self.strategies],
            "seasons": [value.value for value in self.seasons],
            "risk_aversion": float(self.risk_aversion),
        }


@dataclass(frozen=True, slots=True)
class BacktestResult:
    """One realized portfolio: gross unsold acquisition cost and loss-tail CVaR in INR."""

    strategy: StrategyId
    season: SeasonId
    spend: float
    realized_profit: float
    realized_roi: float
    sell_through: float
    unsold_units: int
    unsold_cost: float
    lost_sales_units: int
    cvar_95: float | None

    def to_dict(self) -> dict[str, object]:
        """Return the result contract, including an explicit nullable loss CVaR."""
        return {**asdict(self), "strategy": self.strategy.value, "season": self.season.value}


@dataclass(frozen=True, slots=True)
class BacktestSummary:
    """Seasonal totals and arithmetic means; oracle share is zero if its total is zero."""

    strategy: StrategyId
    total_realized_profit: float
    mean_roi: float
    mean_sell_through: float
    worst_season_profit: float
    share_of_oracle: float

    def to_dict(self) -> dict[str, object]:
        """Return contract fields with a string strategy ID."""
        return {**asdict(self), "strategy": self.strategy.value}


@dataclass(frozen=True, slots=True)
class BacktestReport:
    """Simulated outcomes, dated at the dataset evaluation clock for reproducibility."""

    request: BacktestRequest
    results: tuple[BacktestResult, ...]
    summary: tuple[BacktestSummary, ...]
    generated_at: datetime
    simulated: bool = True

    def to_dict(self) -> dict[str, object]:
        """Return exactly the report contract with an ISO timezone-aware timestamp."""
        return {
            "request": self.request.to_dict(),
            "results": [value.to_dict() for value in self.results],
            "summary": [value.to_dict() for value in self.summary],
            "generated_at": self.generated_at.isoformat(),
            "simulated": self.simulated,
        }
