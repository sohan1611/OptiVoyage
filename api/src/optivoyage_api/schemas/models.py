"""Public request and response models for the inventory planning API."""

import re
from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, Literal, Self

from fastapi import Header
from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    ValidationInfo,
    computed_field,
    model_validator,
)

from optivoyage.domain.time import DeadlineStatus, deadline_status, order_deadline
from optivoyage.optimize.diagnostics import ExclusionReason
from optivoyage.pipeline.planning import EmptyReason

ORDER_DEADLINE_DESCRIPTION = (
    "Last day this quote can be ordered. The decision clock is weekly: a quote whose "
    "expiry Monday falls in the current week can be ordered until the end of that week."
)

MAX_BUDGET = 10_000_000_000
MAX_RISK_AVERSION = 100


def iso_monday(value: object) -> date:
    """Accept an ISO calendar date identifying a Monday."""
    if type(value) is date:
        parsed = value
    elif isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        parsed = date.fromisoformat(value)
    else:
        raise ValueError("Must be an ISO Monday (YYYY-MM-DD)")
    if parsed.weekday() != 0:
        raise ValueError("Must be an ISO Monday (YYYY-MM-DD)")
    return parsed


Monday = Annotated[date, BeforeValidator(iso_monday)]
IdempotencyKey = Annotated[
    str | None, Header(alias="Idempotency-Key", min_length=1, max_length=128)
]


class Problem(BaseModel):
    """Problem payload with INR monetary values and ISO dates."""

    type: str
    title: str
    status: int
    detail: str | None = Field(None)
    instance: str | None = Field(None)
    errors: list[dict[str, object]] | None = Field(None)


class ReadinessCheck(BaseModel):
    """One dependency the API needs before it can serve planning requests."""

    ok: bool
    detail: str


class ReadinessResponse(BaseModel):
    """Readiness, separate from liveness: dataset, database and job workers."""

    status: Literal["ready", "not_ready"]
    checks: dict[str, ReadinessCheck]
    jobs: dict[str, int]


class HealthResponse(BaseModel):
    """HealthResponse payload with INR monetary values and ISO dates."""

    status: str
    version: str
    engine_version: str
    environment: str


class DatasetInfo(BaseModel):
    """DatasetInfo payload with INR monetary values and ISO dates."""

    preset: str
    config_hash: str
    seed: int
    as_of: date
    history_start: date
    horizon_start: date
    horizon_end: date
    generated_at: datetime
    simulated: bool
    source: str


class CatalogCounts(BaseModel):
    """CatalogCounts payload with INR monetary values and ISO dates."""

    destinations: int
    suppliers: int
    hotel_products: int
    flight_products: int
    open_offers: int


class Capability(BaseModel):
    """Availability of one named computation and the alternative for a restricted request."""

    available: bool
    reason: str | None
    alternative: str | None


class BuildInfo(BaseModel):
    """Deployed versions, build provenance and the default computation source."""

    api_version: str
    engine_version: str
    git_sha: str | None
    built_at: datetime | None
    profile: Literal["normal", "free"]
    compute_mode: Literal["baked", "live"]


class AccountsCapability(Capability):
    """Availability of account sign-in, open registration and Google sign-in."""

    signup_available: bool
    google_client_id: str | None
    google_available: bool


class MetaResponse(BaseModel):
    """MetaResponse payload with INR monetary values and ISO dates."""

    dataset: DatasetInfo
    counts: CatalogCounts
    currency: Literal["INR"]
    engine_version: str
    default_budget: float
    capabilities: dict[str, Capability | AccountsCapability]
    build: BuildInfo


class Destination(BaseModel):
    """Destination payload with INR monetary values and ISO dates."""

    destination_id: str
    name: str
    country: str
    region: str
    dest_type: str
    airport: str
    lat: float
    lon: float
    is_international: bool
    product_count: int
    open_offer_count: int


class DestinationList(BaseModel):
    """DestinationList payload with INR monetary values and ISO dates."""

    items: list[Destination]


class ProductKind(StrEnum):
    """Supported productkind values."""

    HOTEL_ROOM = "hotel_room"
    FLIGHT_BLOCK = "flight_block"


class Product(BaseModel):
    """Product payload with INR monetary values and ISO dates."""

    product_id: str
    kind: ProductKind
    name: str
    destination_id: str
    supplier_id: str
    supplier_name: str
    star_band: int | None
    room_type: str | None
    origin: str | None
    capacity: int
    base_rate: float
    lot_size: int
    min_units: int


class ProductPage(BaseModel):
    """ProductPage payload with INR monetary values and ISO dates."""

    items: list[Product]
    total: int
    limit: int
    offset: int


class PlanMode(StrEnum):
    """Supported planmode values."""

    FAST = "fast"
    EXACT = "exact"


class OfferControls(BaseModel):
    """Optional restrictions on the eligible offers and minimum purchased units."""

    include_offer_ids: list[str] | None = Field(
        None, description="Shortlist of current offer IDs. Null allows all candidates."
    )
    exclude_offer_ids: list[str] | None = Field(None, description="Current offer IDs to exclude.")
    locked_quantities: dict[str, Annotated[int, Field(strict=True, ge=0)]] | None = Field(
        None, description="Minimum units by current offer ID, in whole lots."
    )


class PlanRequest(OfferControls):
    """PlanRequest payload with INR monetary values and ISO dates."""

    model_config = ConfigDict(allow_inf_nan=False)

    budget: float = Field(gt=0, le=MAX_BUDGET, strict=True)
    mode: PlanMode = Field(PlanMode.FAST)
    risk_aversion: float = Field(0.5, ge=0, le=MAX_RISK_AVERSION)
    alpha: float = Field(0.95, ge=0.5, le=0.995)
    max_destination_share: float = Field(0.25, ge=0, le=1)
    max_supplier_share: float = Field(0.2, ge=0, le=1)
    destination_ids: list[str] | None = Field(None)
    kinds: list[ProductKind] | None = Field(None)
    horizon_start: Monday | None = Field(None)
    horizon_end: Monday | None = Field(None)

    @model_validator(mode="after")
    def ordered_horizon(self) -> Self:
        """Reject reversed travel horizons before invoking planning."""
        if (
            self.horizon_start is not None
            and self.horizon_end is not None
            and self.horizon_start > self.horizon_end
        ):
            raise ValueError("horizon_start must be on or before horizon_end")
        return self


class JobAccepted(BaseModel):
    """Accepted job identifier and relative URLs for status and event updates."""

    job_id: str
    status_url: str = Field(json_schema_extra={"format": "uri-reference"})
    events_url: str = Field(json_schema_extra={"format": "uri-reference"})


class ReasonCode(BaseModel):
    """ReasonCode payload with INR monetary values and ISO dates."""

    model_config = ConfigDict(from_attributes=True)

    code: Literal[
        "DEMAND_SURGE",
        "SELLOUT_HISTORY",
        "RATE_BELOW_CURVE",
        "EVENT",
        "SAFE_SALVAGE",
        "HIGH_MARGIN",
    ]
    label: str


class PlanLine(BaseModel):
    """PlanLine payload with INR monetary values and ISO dates."""

    model_config = ConfigDict(
        from_attributes=True, json_schema_serialization_defaults_required=True
    )

    line_id: str
    product_id: str
    product_name: str
    kind: ProductKind
    destination_id: str
    destination_name: str
    supplier_id: str
    supplier_name: str
    travel_week: date
    offer_id: str
    buy_by: date
    quantity: int
    lot_size: int
    unit_cost: float
    selling_price: float
    salvage_value: float
    spend: float
    demand_p10: float
    demand_p50: float
    demand_p90: float
    expected_sales: float
    expected_profit: float
    sell_through_probability: float = Field(ge=0, le=1)
    critical_ratio: float = Field(ge=0, le=1)
    reasons: list[ReasonCode]
    deadline_status: DeadlineStatus = "upcoming"

    @computed_field(description=ORDER_DEADLINE_DESCRIPTION)  # type: ignore[prop-decorator]
    @property
    def order_deadline(self) -> date:
        """Return the last calendar day on which this weekly quote is orderable."""
        return order_deadline(self.buy_by)


class PlanMetrics(BaseModel):
    """PlanMetrics payload with INR monetary values and ISO dates."""

    model_config = ConfigDict(from_attributes=True)

    budget: float
    spend: float
    budget_utilization: float = Field(ge=0, le=1)
    expected_revenue: float
    expected_profit: float
    expected_roi: float | None
    var_95: float | None = None
    cvar_95: float | None = None
    prob_loss: float | None = None
    units_bought: int
    expected_units_sold: float
    expected_sell_through: float = Field(ge=0, le=1)
    expected_unsold_units: float
    expected_unsold_cost: float
    expected_lost_sales_units: float
    candidates_considered: int
    lines: int
    method: Literal["greedy_lagrangian", "milp_cvar"]
    solve_ms: float

    @model_validator(mode="after")
    def zero_spend_roi(self) -> Self:
        """Normalize previously persisted zero-spend ratios."""
        if self.spend == 0:
            self.expected_roi = None
        return self


class AllocationSlice(BaseModel):
    """AllocationSlice payload with INR monetary values and ISO dates."""

    model_config = ConfigDict(from_attributes=True)

    key: str
    label: str
    spend: float
    units: int
    expected_profit: float


class PlanAllocation(BaseModel):
    """PlanAllocation payload with INR monetary values and ISO dates."""

    model_config = ConfigDict(from_attributes=True)

    by_destination: list[AllocationSlice]
    by_kind: list[AllocationSlice]
    by_week: list[AllocationSlice]


class SolverInfo(BaseModel):
    """Requested mode, actual algorithm and certified solver diagnostics."""

    model_config = ConfigDict(from_attributes=True)

    requested: PlanMode
    actual: Literal["greedy_lagrangian", "milp_cvar"]
    status: Literal["optimal", "feasible", "fallback", "heuristic"]
    gap: float | None
    time_limit_s: float | None
    fallback_reason: str | None


class ConstraintDiagnostic(BaseModel):
    """Limit and use in INR (budget and lot rounding), budget share, or purchased lines."""

    model_config = ConfigDict(from_attributes=True, allow_inf_nan=False)

    name: Literal[
        "budget", "destination_share", "supplier_share", "offer_availability", "lot_rounding"
    ]
    limit: float
    used: float
    slack: float
    binding: bool = Field(description="Money and caps bind within INR 1e-7. Line counts are exact.")
    detail: str


class ExcludedOffer(BaseModel):
    """Zero-quantity offer with a first-order explanation and expected INR margin per unit."""

    model_config = ConfigDict(from_attributes=True, allow_inf_nan=False)

    offer_id: str
    product_id: str
    product_name: str
    destination_name: str
    supplier_name: str
    kind: ProductKind
    travel_week: date
    unit_cost: float
    expected_unit_margin: float
    reason: ExclusionReason
    detail: str


class PlanResponse(BaseModel):
    """PlanResponse payload with INR monetary values and ISO dates."""

    model_config = ConfigDict(from_attributes=True)

    plan_id: str
    created_at: datetime
    as_of: date | None = Field(description="Decision date recorded when the plan was computed.")
    status_as_of: date = Field(description="Active dataset decision date used for deadline status.")
    request: PlanRequest
    metrics: PlanMetrics
    allocation: PlanAllocation
    lines: list[PlanLine]
    solver: SolverInfo
    empty_reason: EmptyReason | None
    constraints: list[ConstraintDiagnostic]
    excluded: list[ExcludedOffer] = Field(max_length=50)

    def _classified_lines(self) -> list[PlanLine]:
        return [
            line.model_copy(
                update={"deadline_status": deadline_status(line.order_deadline, self.status_as_of)}
            )
            for line in self.lines
        ]

    def classified(self) -> Self:
        """Return a copy whose lines carry deadline statuses evaluated on ``status_as_of``."""
        return self.model_copy(update={"lines": self._classified_lines()})

    @model_validator(mode="after")
    def classify_deadlines(self) -> Self:
        """Evaluate each quote on the current dataset clock."""
        self.lines = self._classified_lines()
        return self

    @model_validator(mode="before")
    @classmethod
    def legacy_diagnostics(cls, value: object, info: ValidationInfo) -> object:
        """Restore older saved plans with only the recorded method and request mode."""
        if not isinstance(value, dict):
            return value
        value = {"constraints": [], "excluded": [], "as_of": None, **value}
        if "status_as_of" not in value and isinstance(info.context, dict):
            value["status_as_of"] = info.context.get("status_as_of")
        if "solver" in value:
            return value
        request, metrics = value.get("request"), value.get("metrics")
        if not isinstance(request, dict) or not isinstance(metrics, dict):
            return value
        mode = PlanMode(request.get("mode", "fast"))
        # Request bounds may have tightened since this immutable plan was saved.
        original = dict(request)
        original["mode"] = mode
        for name in ("horizon_start", "horizon_end"):
            if isinstance(day := original.get(name), str):
                original[name] = date.fromisoformat(day)
        if isinstance(kinds := original.get("kinds"), list):
            original["kinds"] = [ProductKind(kind) for kind in kinds]
        actual = metrics.get("method", "greedy_lagrangian")
        fallback = mode == "exact" and actual == "greedy_lagrangian"
        status = "fallback" if fallback else "heuristic" if mode == "fast" else "feasible"
        return {
            **value,
            "request": PlanRequest.model_construct(**original),
            "solver": {
                "requested": mode,
                "actual": actual,
                "status": status,
                "gap": None,
                "time_limit_s": None,
                "fallback_reason": "The saved plan has no recorded fallback detail."
                if fallback
                else None,
            },
            "empty_reason": None if value.get("lines") else EmptyReason.LEGACY_EMPTY_PLAN,
        }
