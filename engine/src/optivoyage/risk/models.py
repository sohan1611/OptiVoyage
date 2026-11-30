"""Immutable risk-report records with JSON-compatible contract field names."""

from dataclasses import asdict, dataclass
from typing import Literal

type StressKind = Literal[
    "destination_shock", "cancellation_spike", "fx_move", "price_war", "event_cancelled"
]


@dataclass(frozen=True, slots=True)
class HistogramBin:
    """INR profit interval; the first and last intervals also absorb tail observations."""

    lo: float
    hi: float
    count: int

    def to_dict(self) -> dict[str, object]:
        """Return JSON-compatible INR bounds and an integer observation count."""
        return asdict(self)


@dataclass(frozen=True, slots=True)
class RiskContribution:
    """Signed INR tail loss by line. Positive adds loss and negative offsets it."""

    line_id: str
    destination_id: str
    cvar_contribution: float
    expected_profit: float

    def to_dict(self) -> dict[str, object]:
        """Return line identifiers and signed INR profit/loss contributions."""
        return asdict(self)


@dataclass(frozen=True, slots=True)
class DestinationRisk:
    """Destination totals in INR. Positive tail contributions increase portfolio loss."""

    destination_id: str
    spend: float
    expected_profit: float
    cvar_contribution: float

    def to_dict(self) -> dict[str, object]:
        """Return destination identifiers and additive INR totals."""
        return asdict(self)


@dataclass(frozen=True, slots=True)
class StressResult:
    """Paired stress outcome in INR and probability units."""

    stress_id: str
    label: str
    expected_profit: float
    cvar_95: float
    prob_loss: float
    delta_profit: float

    def to_dict(self) -> dict[str, object]:
        """Return stressed loss CVaR and profit change relative to identical baseline draws."""
        return asdict(self)


@dataclass(frozen=True, slots=True)
class StressTest:
    """Named deterministic transformation with explicit, serializable assumptions."""

    stress_id: str
    label: str
    description: str
    kind: StressKind
    parameters: dict[str, object]

    def to_dict(self) -> dict[str, object]:
        """Return catalogue metadata, including a copy of all transformation parameters."""
        return asdict(self)


@dataclass(frozen=True, slots=True)
class RiskReport:
    """Out-of-sample INR profit distribution, loss-tail attribution and paired stresses."""

    plan_id: str
    n_scenarios: int
    expected_profit: float
    std: float
    var_95: float
    cvar_95: float
    prob_loss: float
    expected_sell_through: float
    expected_unsold_units: float
    expected_unsold_cost: float
    expected_lost_sales_units: float
    histogram: tuple[HistogramBin, ...]
    contributions: tuple[RiskContribution, ...]
    by_destination: tuple[DestinationRisk, ...]
    stress_results: tuple[StressResult, ...]
    largest_destination_spend_share: float
    largest_supplier_spend_share: float

    def to_dict(self) -> dict[str, object]:
        """Return the report with nested JSON arrays, native numeric types and INR money."""
        result = asdict(self)
        result["histogram"] = [value.to_dict() for value in self.histogram]
        result["contributions"] = [value.to_dict() for value in self.contributions]
        result["by_destination"] = [value.to_dict() for value in self.by_destination]
        result["stress_results"] = [value.to_dict() for value in self.stress_results]
        return result
