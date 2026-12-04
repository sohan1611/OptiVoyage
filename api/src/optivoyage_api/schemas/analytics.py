"""Job and analytical resource payloads; monetary values are INR."""

from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from optivoyage.domain.time import DeadlineStatus
from optivoyage.pipeline.planning import EmptyReason
from optivoyage_api.schemas.models import (
    MAX_BUDGET,
    MAX_RISK_AVERSION,
    ORDER_DEADLINE_DESCRIPTION,
    Monday,
    OfferControls,
    Problem,
    ProductKind,
    SolverInfo,
)


class JobKind(StrEnum):
    """Supported jobkind values."""

    EXACT_PLAN = "exact_plan"
    FRONTIER = "frontier"
    RISK_SIMULATION = "risk_simulation"
    BACKTEST = "backtest"


class JobStatus(StrEnum):
    """Supported jobstatus values."""

    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELED = "canceled"
    EXPIRED = "expired"


class Job(BaseModel):
    """Job payload with explicit nullability and contract bounds."""

    model_config = ConfigDict(allow_inf_nan=False)

    job_id: str
    kind: JobKind
    status: JobStatus
    progress: float = Field(ge=0, le=1)
    message: str
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    result_type: str | None
    result_id: str | None
    error: Problem | None


class JobEvent(BaseModel):
    """JobEvent payload with explicit nullability and contract bounds."""

    model_config = ConfigDict(allow_inf_nan=False)

    job_id: str
    status: JobStatus
    progress: float = Field(ge=0, le=1)
    message: str
    at: datetime
    error: Problem | None = None


class FrontierRequest(OfferControls):
    """FrontierRequest payload with explicit nullability and contract bounds."""

    model_config = ConfigDict(allow_inf_nan=False)

    budget: float = Field(gt=0, le=MAX_BUDGET, strict=True)
    risk_aversions: list[Annotated[float, Field(ge=0, le=MAX_RISK_AVERSION)]] = Field(
        [0, 0.1, 0.25, 0.5, 1, 2], min_length=1
    )
    budget_multipliers: list[Annotated[float, Field(gt=0)]] | None = Field(None, min_length=1)
    alpha: float = Field(0.95, ge=0.5, le=0.995)
    max_destination_share: float = Field(0.25, ge=0, le=1)
    max_supplier_share: float = Field(0.2, ge=0, le=1)
    destination_ids: list[str] | None = Field(None)
    kinds: list[ProductKind] | None = Field(None)
    horizon_start: Monday | None = Field(None)
    horizon_end: Monday | None = Field(None)

    @model_validator(mode="after")
    def ordered_horizon(self) -> Self:
        """Reject reversed horizons before queueing computation."""
        if self.horizon_start and self.horizon_end and self.horizon_start > self.horizon_end:
            raise ValueError("horizon_start must be on or before horizon_end")
        if any(
            not 0 < self.budget * multiplier <= MAX_BUDGET
            for multiplier in self.budget_multipliers or ()
        ):
            raise ValueError(
                "budget_multipliers must produce positive budgets at or below INR 10 billion"
            )
        return self


class FrontierPoint(BaseModel):
    """FrontierPoint payload with explicit nullability and contract bounds."""

    model_config = ConfigDict(allow_inf_nan=False)

    risk_aversion: float = Field(ge=0)
    budget: float = Field(gt=0)
    spend: float = Field(ge=0)
    expected_profit: float
    var_95: float
    cvar_95: float
    prob_loss: float = Field(ge=0, le=1)
    plan_id: str
    solver: SolverInfo
    empty_reason: EmptyReason | None


class Frontier(BaseModel):
    """Frontier payload with explicit nullability and contract bounds."""

    model_config = ConfigDict(allow_inf_nan=False)

    frontier_id: str
    points: list[FrontierPoint] = Field(min_length=1)
    knee_index: int = Field(ge=0)


class RiskRequest(BaseModel):
    """RiskRequest payload with explicit nullability and contract bounds."""

    model_config = ConfigDict(allow_inf_nan=False)

    plan_id: str
    n_scenarios: int = Field(10000, ge=1, le=50000)
    stress_ids: list[str] | None = Field(None)
    seed: int = Field(ge=0)


class HistogramBin(BaseModel):
    """HistogramBin payload with explicit nullability and contract bounds."""

    model_config = ConfigDict(allow_inf_nan=False)

    lo: float
    hi: float
    count: int = Field(ge=0)


class RiskContribution(BaseModel):
    """Signed INR tail loss by line. Positive adds loss and negative offsets it."""

    model_config = ConfigDict(allow_inf_nan=False)

    line_id: str
    destination_id: str
    cvar_contribution: float
    expected_profit: float


class DestinationRisk(BaseModel):
    """INR spend and signed tail-loss attribution by destination."""

    model_config = ConfigDict(allow_inf_nan=False)

    destination_id: str
    spend: float = Field(ge=0)
    expected_profit: float
    cvar_contribution: float


class StressResult(BaseModel):
    """StressResult payload with explicit nullability and contract bounds."""

    model_config = ConfigDict(allow_inf_nan=False)

    stress_id: str
    label: str
    expected_profit: float
    cvar_95: float
    prob_loss: float = Field(ge=0, le=1)
    delta_profit: float


class RiskReport(BaseModel):
    """RiskReport payload with explicit nullability and contract bounds."""

    model_config = ConfigDict(allow_inf_nan=False)

    plan_id: str
    n_scenarios: int = Field(ge=1, le=50000)
    expected_profit: float
    std: float = Field(ge=0)
    var_95: float
    cvar_95: float
    prob_loss: float = Field(ge=0, le=1)
    expected_sell_through: float = Field(ge=0, le=1)
    expected_unsold_units: float = Field(ge=0)
    expected_unsold_cost: float = Field(ge=0)
    expected_lost_sales_units: float = Field(ge=0)
    histogram: list[HistogramBin]
    contributions: list[RiskContribution]
    by_destination: list[DestinationRisk]
    stress_results: list[StressResult]
    largest_destination_spend_share: float = Field(
        ge=0,
        le=1,
        description="Largest destination's fraction of total spend, or zero for no spend.",
    )
    largest_supplier_spend_share: float = Field(
        ge=0, le=1, description="Largest supplier's fraction of total spend, or zero for no spend."
    )


class StressTest(BaseModel):
    """StressTest payload with explicit nullability and contract bounds."""

    model_config = ConfigDict(allow_inf_nan=False)

    stress_id: str
    label: str
    description: str
    kind: Literal[
        "destination_shock", "cancellation_spike", "fx_move", "price_war", "event_cancelled"
    ]
    parameters: dict[str, object]


class PricingPoint(BaseModel):
    """PricingPoint payload with explicit nullability and contract bounds."""

    model_config = ConfigDict(allow_inf_nan=False)

    price: float = Field(ge=0)
    conversion: float = Field(ge=0, le=1)
    expected_demand: float = Field(ge=0)
    expected_revenue: float = Field(ge=0)
    expected_profit: float
    in_support: bool | None
    within_guardrails: bool


class MarkdownStep(BaseModel):
    """MarkdownStep payload with explicit nullability and contract bounds."""

    model_config = ConfigDict(allow_inf_nan=False)

    days_before: int = Field(ge=0)
    price: float = Field(ge=0)
    trigger: str


class PriceSupportBand(BaseModel):
    """Minimum and maximum observed selling prices in INR per unit."""

    min: float = Field(gt=0)
    max: float = Field(gt=0)


class PricingCurve(BaseModel):
    """PricingCurve payload with explicit nullability and contract bounds."""

    model_config = ConfigDict(allow_inf_nan=False)

    product_id: str
    travel_week: date
    unit_cost: float = Field(ge=0)
    market_rate: float = Field(ge=0)
    current_price: float = Field(ge=0)
    optimal_price: float = Field(ge=0)
    elasticity: float
    points: list[PricingPoint]
    markdown_ladder: list[MarkdownStep]
    break_even_price: float | None = Field(
        description="(Acquisition cost minus expected salvage) per expected unit sold, "
        "holding the expected sales mix at optimal_price fixed, in INR."
    )
    break_even_reason: str | None
    price_floor: float = Field(gt=0)
    price_cap: float = Field(gt=0)
    support_band: PriceSupportBand | None
    support_reason: str | None


class TimingPoint(BaseModel):
    """TimingPoint payload with explicit nullability and contract bounds."""

    model_config = ConfigDict(allow_inf_nan=False)

    weeks_from_now: int = Field(ge=0)
    expected_unit_cost: float = Field(ge=0)
    availability_probability: float = Field(ge=0, le=1)
    expected_value: float


class TimingAnalysis(BaseModel):
    """TimingAnalysis payload with explicit nullability and contract bounds."""

    model_config = ConfigDict(allow_inf_nan=False)

    product_id: str
    travel_week: date
    recommendation: Literal["buy_now", "wait"]
    buy_by: date = Field(description="Recommended purchase week.")
    order_deadline: date = Field(description=ORDER_DEADLINE_DESCRIPTION)
    deadline_status: DeadlineStatus
    expected_rate_change: float
    availability_probability: float = Field(ge=0, le=1)
    rationale: str
    points: list[TimingPoint]
    offer_expires: date | None
    weeks_until_expiry: int | None
    expected_cost_of_waiting: float = Field(
        description="Rate change at buy_by times offer availability at buy_by, in INR per unit."
    )
    quote_age_weeks: int | None = Field(
        description="Whole weeks since the market reference quote at the dataset decision week."
    )
    stale_quote: bool | None = Field(description="True when quote_age_weeks is greater than one.")
    offer_expiry_reason: str | None
    quote_age_reason: str | None
