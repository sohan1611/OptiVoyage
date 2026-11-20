"""Public request and response models for the inventory planning API."""

from datetime import date, datetime
from enum import StrEnum
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Problem(BaseModel):
    """Problem payload with INR monetary values and ISO dates."""

    type: str
    title: str
    status: int
    detail: str | None = Field(None)
    instance: str | None = Field(None)
    errors: list[dict[str, object]] | None = Field(None)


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


class CatalogCounts(BaseModel):
    """CatalogCounts payload with INR monetary values and ISO dates."""

    destinations: int
    suppliers: int
    hotel_products: int
    flight_products: int
    open_offers: int


class MetaResponse(BaseModel):
    """MetaResponse payload with INR monetary values and ISO dates."""

    dataset: DatasetInfo
    counts: CatalogCounts
    currency: Literal["INR"]
    engine_version: str
    default_budget: float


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


class PlanRequest(BaseModel):
    """PlanRequest payload with INR monetary values and ISO dates."""

    model_config = ConfigDict(allow_inf_nan=False)

    budget: float = Field(gt=0, le=10000000000)
    mode: PlanMode = Field(PlanMode.FAST)
    risk_aversion: float = Field(0.5, ge=0)
    alpha: float = Field(0.95, ge=0.5, le=0.995)
    max_destination_share: float = Field(0.25, gt=0, le=1)
    max_supplier_share: float = Field(0.2, gt=0, le=1)
    destination_ids: list[str] | None = Field(None)
    kinds: list[ProductKind] | None = Field(None)
    horizon_start: date | None = Field(None)
    horizon_end: date | None = Field(None)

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

    model_config = ConfigDict(from_attributes=True)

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


class PlanMetrics(BaseModel):
    """PlanMetrics payload with INR monetary values and ISO dates."""

    model_config = ConfigDict(from_attributes=True)

    budget: float
    spend: float
    budget_utilization: float = Field(ge=0, le=1)
    expected_revenue: float
    expected_profit: float
    expected_roi: float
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


class PlanResponse(BaseModel):
    """PlanResponse payload with INR monetary values and ISO dates."""

    model_config = ConfigDict(from_attributes=True)

    plan_id: str
    created_at: datetime
    request: PlanRequest
    metrics: PlanMetrics
    allocation: PlanAllocation
    lines: list[PlanLine]
