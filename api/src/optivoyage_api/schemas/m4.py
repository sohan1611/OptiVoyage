"""Seasonal comparisons and weekly operations payloads; money is INR."""

from datetime import date, datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from optivoyage.backtest.models import (
    DEFAULT_DECISION_LEAD_WEEKS,
    LEGACY_DECISION_LEAD_WEEKS,
    SeasonId,
    StrategyId,
)
from optivoyage.ops.models import SimActionKind
from optivoyage_api.schemas.models import MAX_BUDGET, MAX_RISK_AVERSION, Monday, ProductKind


class BacktestRequest(BaseModel):
    """Explicit seed and maximum spend per season, with unique comparison selections."""

    model_config = ConfigDict(allow_inf_nan=False)

    budget: float = Field(gt=0, le=MAX_BUDGET, strict=True)
    strategies: list[StrategyId] = Field(list(StrategyId), min_length=1)
    seasons: list[SeasonId] = Field(list(SeasonId), min_length=1)
    risk_aversion: float = Field(0.5, ge=0, le=MAX_RISK_AVERSION)
    seed: int = Field(ge=0, strict=True)
    decision_lead_weeks: int = Field(
        DEFAULT_DECISION_LEAD_WEEKS,
        ge=1,
        strict=True,
        description="Whole weeks before the first travel Monday to make the decision.",
    )

    @model_validator(mode="after")
    def unique_selections(self) -> Self:
        """Reject repeated strategy or season identifiers before queueing."""
        for name in ("strategies", "seasons"):
            values = getattr(self, name)
            if len(set(values)) != len(values):
                raise ValueError(f"{name} must contain unique identifiers")
        return self


class BacktestResult(BaseModel):
    """Realized profit, acquisition cost and unsold inventory for one comparison."""

    strategy: StrategyId
    season: SeasonId
    spend: float = Field(ge=0)
    realized_profit: float
    realized_roi: float | None
    sell_through: float = Field(ge=0, le=1)
    unsold_units: int = Field(ge=0)
    unsold_cost: float = Field(ge=0)
    lost_sales_units: int = Field(ge=0)
    cvar_95: float | None

    @model_validator(mode="after")
    def zero_spend_roi(self) -> Self:
        """Normalize previously persisted results with zero acquisition spend."""
        if self.spend == 0:
            self.realized_roi = None
        return self


class BacktestSummary(BaseModel):
    """Seasonal totals and means per strategy, including the share of oracle profit."""

    strategy: StrategyId
    total_realized_profit: float
    mean_roi: float | None
    mean_sell_through: float = Field(ge=0, le=1)
    worst_season_profit: float
    share_of_oracle: float


class BacktestReport(BaseModel):
    """Portable completed comparison with its effective season selection."""

    request: BacktestRequest
    results: list[BacktestResult]
    summary: list[BacktestSummary]
    generated_at: datetime
    simulated: Literal[True]

    @model_validator(mode="after")
    def normalize_mean_roi(self) -> Self:
        """Average only defined seasonal ROI, including for saved legacy reports."""
        for summary in self.summary:
            ratios = [
                row.realized_roi
                for row in self.results
                if row.strategy == summary.strategy and row.realized_roi is not None
            ]
            summary.mean_roi = sum(ratios) / len(ratios) if ratios else None
        return self

    @field_validator("request", mode="before")
    @classmethod
    def recorded_lead(cls, value: object) -> object:
        """Read reports without a stored decision lead as eight-week comparisons."""
        if isinstance(value, dict) and "decision_lead_weeks" not in value:
            return {**value, "decision_lead_weeks": LEGACY_DECISION_LEAD_WEEKS}
        return value


class SimSessionRequest(BaseModel):
    """Saved plan, explicit seed and optional Monday start date."""

    plan_id: str = Field(min_length=1)
    start_week: Monday | None = None
    seed: int = Field(ge=0, strict=True)


class SimKpis(BaseModel):
    """Cash flows, net sales and projected remaining stock at the simulation clock."""

    realized_revenue: float = Field(ge=0)
    realized_profit: float
    static_plan_profit: float
    units_sold: int = Field(ge=0)
    units_unsold_projected: float = Field(ge=0)
    sell_through_to_date: float = Field(ge=0, le=1)


class SimSession(BaseModel):
    """Public weekly clock and portfolio state, without internal serialized ledgers."""

    session_id: str
    plan_id: str
    current_week: date
    start_week: date
    end_week: date
    status: Literal["running", "finished"]
    kpis: SimKpis
    items: int = Field(ge=0)
    version: int = Field(ge=0)


class AdvanceRequest(BaseModel):
    """Reveal one to eight weekly market observations."""

    weeks: int = Field(1, ge=1, le=8, strict=True)
    expected_version: int | None = Field(None, ge=0, strict=True)


class PickupPoint(BaseModel):
    """Revealed bookings and forecast quantiles in units for one lead week."""

    lead: int = Field(ge=0)
    bookings_on_hand: int = Field(ge=0)
    expected_p25: float = Field(ge=0)
    expected_p50: float = Field(ge=0)
    expected_p75: float = Field(ge=0)
    reforecast_demand: float = Field(ge=0)


class PickupSeries(BaseModel):
    """Ordered revealed pickup observations for a selected plan line."""

    weeks: list[PickupPoint]


class SimAlert(BaseModel):
    """Operational signal, recommended action and projected INR profit impact."""

    alert_id: str
    week: date
    kind: Literal["pickup_lag", "pickup_surge", "release_deadline", "unsold_stock"]
    product_id: str
    product_name: str
    travel_week: date
    severity: Literal["info", "warning", "critical"]
    message: str
    recommended_action: SimActionKind
    expected_impact: float
    status: Literal["open", "accepted", "dismissed"]
    exposure: float | None = Field(description="Acquisition cost of unsold inventory in INR.")
    weeks_to_travel: int | None = Field(description="Whole weeks until travel at the alert week.")
    priority: float | None = Field(description="Exposure divided by (1 + weeks_to_travel).")
    repeats: int = Field(ge=0, description="Number of earlier open alerts merged into this alert.")


class SimActionRequest(BaseModel):
    """Alert-bound operation and optional action-specific scalar parameters."""

    alert_id: str
    action: SimActionKind
    parameters: dict[str, object] | None = None
    expected_version: int | None = Field(None, ge=0, strict=True)
    dry_run: bool = Field(False, strict=True)
    allow_budget_overrun: bool = Field(False, strict=True)


class ActionDeltas(BaseModel):
    """Incremental cash, acquisition spend, unsold exposure, units and expected profit."""

    cash: float
    spend: float
    exposure: float
    inventory: float
    projected_profit: float


class SimActionResult(BaseModel):
    """Applied operation and updated portfolio cash flows."""

    alert_id: str
    action: SimActionKind
    applied: bool
    expected_impact: float
    message: str
    kpis: SimKpis
    version: int = Field(ge=0)
    dry_run: bool
    budget_policy: Literal["plan_budget", "allow_overrun"]
    deltas: ActionDeltas


class SimEvent(BaseModel):
    """Weekly audit event with nullable units and INR amount."""

    week: date
    kind: Literal["booking", "cancellation", "alert", "action", "release", "resale", "markdown"]
    product_id: str | None
    units: int | None = Field(ge=0)
    amount: float | None
    message: str


class InventoryLedgerAmounts(BaseModel):
    """Revealed inventory quantities and cumulative INR cash flows."""

    purchased_units: int = Field(ge=0)
    topped_up_units: int = Field(ge=0)
    sold_units: int = Field(ge=0, description="Customer sales net of cancellations.")
    released_units: int = Field(ge=0)
    resold_units: int = Field(ge=0)
    remaining_unsold_units: int = Field(ge=0, description="Unsold units that have yet to settle.")
    expired_units: int = Field(ge=0, description="Unsold units settled at travel without salvage.")
    salvaged_units: int = Field(
        ge=0, description="Unsold units settled at travel with positive salvage."
    )
    projected_unsold_units: float = Field(
        ge=0, description="Modeled surplus, as reported by the session KPI."
    )
    cost_inr: float = Field(ge=0, description="Original and top-up acquisition costs.")
    revenue_inr: float = Field(
        description="Customer receipts net of refunds, plus releases, resales and salvage."
    )
    profit_inr: float


class InventoryLedgerRow(InventoryLedgerAmounts):
    """One product and travel week in native room-night or seat units."""

    product_id: str
    travel_week: date
    supplier_id: str
    kind: ProductKind
    cancelled_units: int | None = Field(ge=0)
    cancellation_reason: str | None


class InventoryLedgerTotals(InventoryLedgerAmounts):
    """Session totals on the same accounting basis as the current session KPIs."""

    cancelled_units: int = Field(ge=0)
    static_plan_profit: float
    sell_through_to_date: float = Field(ge=0, le=1)


class InventoryLedger(BaseModel):
    """Committed inventory and movements through the last revealed session week."""

    session_id: str
    plan_id: str
    current_week: date
    revealed_week: date
    version: int = Field(ge=0)
    rows: list[InventoryLedgerRow]
    totals: InventoryLedgerTotals
