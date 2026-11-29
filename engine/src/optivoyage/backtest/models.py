"""Frozen seasonal strategy contracts; money is INR and ratios are dimensionless."""

import re
from dataclasses import asdict, dataclass
from datetime import date, datetime
from enum import StrEnum
from math import isfinite

from optivoyage.demand.remaining import (
    DEFAULT_LONG_LEAD_PICKUP,
    MAX_LONG_PICKUP_LEAD,
    MIN_LONG_PICKUP_LEAD,
)
from optivoyage.optimize.sale_price import DEFAULT_SALE_PRICE_CALIBRATION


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
class SeasonSpec:
    """Named inclusive Monday travel bounds, optionally limited to destination IDs.

    Dates retain their original years. Empty destination_ids means the entire
    catalog. The decision defaults to twelve weeks before the start. Names are
    unique slugs and cannot shadow the legacy preset season identifiers.
    """

    name: str
    start: date
    end: date
    destination_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[a-z0-9]+(?:[-_][a-z0-9]+)*", self.name) or self.name in SeasonId:
            raise ValueError("Season name must be a lowercase slug distinct from preset seasons")
        if self.start > self.end or self.start.weekday() != 0 or self.end.weekday() != 0:
            raise ValueError("Season start/end must be ordered inclusive Monday dates")
        if len(set(self.destination_ids)) != len(self.destination_ids) or any(
            not re.fullmatch(r"[a-z0-9]+(?:[-_][a-z0-9]+)*", value)
            for value in self.destination_ids
        ):
            raise ValueError("Season destination IDs must be unique lowercase slugs")

    @property
    def value(self) -> str:
        """Return the stable season identifier shared with legacy string enums."""
        return self.name

    def to_dict(self) -> dict[str, object]:
        """Return original inclusive travel dates and destination scope for a JSON report."""
        return {
            "name": self.name,
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "destination_ids": list(self.destination_ids),
        }


type Season = SeasonId | SeasonSpec

LEGACY_DECISION_LEAD_WEEKS = 8
DEFAULT_DECISION_LEAD_WEEKS = 12


def validate_decision_lead(value: int) -> None:
    """Require a positive whole number of weeks before the first stay."""
    if type(value) is not int or value < 1:
        raise ValueError("decision_lead_weeks must be a positive integer")


@dataclass(frozen=True, slots=True)
class BacktestRequest:
    """Maximum INR spend per season, explicit seed and requested strategy/season IDs."""

    budget: float
    seed: int
    strategies: tuple[StrategyId, ...] = tuple(StrategyId)
    seasons: tuple[Season, ...] = tuple(SeasonId)
    risk_aversion: float = 0.5
    decision_lead_weeks: int = DEFAULT_DECISION_LEAD_WEEKS
    sale_price_calibration: bool = DEFAULT_SALE_PRICE_CALIBRATION
    long_lead_pickup: bool = DEFAULT_LONG_LEAD_PICKUP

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
        validate_decision_lead(self.decision_lead_weeks)
        if not isinstance(self.sale_price_calibration, bool):
            raise ValueError("sale_price_calibration must be a boolean")
        if not isinstance(self.long_lead_pickup, bool):
            raise ValueError("long_lead_pickup must be a boolean")
        strategies = tuple(StrategyId(value) for value in self.strategies)
        seasons = tuple(
            value if isinstance(value, SeasonSpec) else SeasonId(value) for value in self.seasons
        )
        if not strategies or len(set(strategies)) != len(strategies):
            raise ValueError("strategies must be nonempty and unique")
        if not seasons or len({value.value for value in seasons}) != len(seasons):
            raise ValueError("seasons must be nonempty and unique")
        object.__setattr__(self, "strategies", strategies)
        object.__setattr__(self, "seasons", seasons)

    def to_dict(self) -> dict[str, object]:
        """Return JSON-ready fields with arrays and string enum values."""
        payload: dict[str, object] = {
            "budget": float(self.budget),
            "seed": self.seed,
            "strategies": [value.value for value in self.strategies],
            "seasons": [value.value for value in self.seasons],
            "risk_aversion": float(self.risk_aversion),
        }
        windows = [value.to_dict() for value in self.seasons if isinstance(value, SeasonSpec)]
        if windows:
            payload["season_windows"] = windows
        # Older eight-week reports encode their lead by omitting this field.
        if self.decision_lead_weeks != LEGACY_DECISION_LEAD_WEEKS:
            payload["decision_lead_weeks"] = self.decision_lead_weeks
        if self.sale_price_calibration != DEFAULT_SALE_PRICE_CALIBRATION:
            payload["sale_price_calibration"] = self.sale_price_calibration
        if (
            self.long_lead_pickup != DEFAULT_LONG_LEAD_PICKUP
            and MIN_LONG_PICKUP_LEAD <= self.decision_lead_weeks <= MAX_LONG_PICKUP_LEAD
        ):
            payload["long_lead_pickup"] = self.long_lead_pickup
        return payload


@dataclass(frozen=True, slots=True)
class BacktestResult:
    """One realized portfolio: gross unsold acquisition cost and loss-tail CVaR in INR."""

    strategy: StrategyId
    season: Season
    spend: float
    realized_profit: float
    realized_roi: float | None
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
    mean_roi: float | None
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
