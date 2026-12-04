"""Demand exploration, opportunity ranking and model evaluation payloads."""

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from optivoyage.domain.time import DeadlineStatus, deadline_status, order_deadline
from optivoyage_api.schemas.models import (
    ORDER_DEADLINE_DESCRIPTION,
    Destination,
    Product,
    ProductKind,
    ReasonCode,
)


class HeatmapCell(BaseModel):
    """Destination-week demand units; tail sums approximate aggregate uncertainty."""

    destination_id: str
    week: date
    p10: float
    p50: float
    p90: float
    yoy_lift: float | None
    event: str | None


class DemandHeatmap(BaseModel):
    """Complete destination by horizon-week demand grid."""

    weeks: list[date]
    destinations: list[Destination]
    cells: list[HeatmapCell]


class HistoryPoint(BaseModel):
    """Completed weekly observed and reconstructed demand in units."""

    stay_week: date
    bookings: float
    unconstrained: float
    sold_out: bool


class DemandQuantiles(BaseModel):
    """Seven ordered demand quantiles in inventory units."""

    q05: float
    q10: float
    q25: float
    q50: float
    q75: float
    q90: float
    q95: float


class ForecastPoint(BaseModel):
    """Seven ordered total-demand quantiles for one future travel week."""

    stay_week: date
    q05: float
    q10: float
    q25: float
    q50: float
    q75: float
    q90: float
    q95: float


class CalendarMarker(BaseModel):
    """Applicable public calendar event with inclusive dates."""

    name: str
    kind: str
    start_date: date
    end_date: date
    intensity: float
    source: str


class Driver(BaseModel):
    """Local median tree contribution approximated in demand units."""

    feature: str
    label: str
    contribution: float


class ModelInfo(BaseModel):
    """Identity, artifact build time and decision-clock provenance of the forecast model."""

    name: str
    version: str
    trained_at: datetime = Field(description="Artifact build time.")
    training_data_end: date | None = Field(description="Last observed stay week used for training.")
    forecast_origin: date = Field(description="Decision Monday from which the forecast is made.")
    dataset_revision: str = Field(description="Dataset hash used in the model version.")


class DemandProvenancePoint(BaseModel):
    """Observed, reconstructed and remaining demand for one stay week in inventory units."""

    stay_week: date
    observed_net_bookings: int
    reconstructed_demand: float | None
    censoring_corrected: bool | None
    reconstruction_reason: str | None
    on_books: int = Field(ge=0)
    remaining_demand: DemandQuantiles


class DemandPickupPoint(BaseModel):
    """Cumulative net bookings at one revealed lead for the selected week and comparables."""

    weeks_before_travel: int = Field(ge=0)
    observed_net_bookings: int
    historical_average: float | None
    historical_sample_count: int = Field(ge=0)
    historical_reason: str | None


class DemandPickupCurve(BaseModel):
    """Pickup and cancellation history for the selected product."""

    points: list[DemandPickupPoint]
    cancellation_rate: float | None
    cancellation_rate_reason: str | None


class DriverAvailability(BaseModel):
    """Availability of local explanations and the reason for an empty driver list."""

    available: bool
    reason: str | None


class ItemForecast(BaseModel):
    """Product history, future uncertainty and drivers for a selected travel week."""

    product: Product
    history: list[HistoryPoint]
    forecast: list[ForecastPoint]
    events: list[CalendarMarker]
    driver_week: date
    drivers: list[Driver]
    model: ModelInfo
    as_of: date
    series: list[DemandProvenancePoint]
    pickup_curve: DemandPickupCurve
    driver_availability: DriverAvailability


class ScoreComponents(BaseModel):
    """Score equals demand_gap times unit_margin times sell_through_probability in that order."""

    model_config = ConfigDict(from_attributes=True)

    demand_gap: float
    unit_margin: float
    sell_through_probability: float


class Opportunity(BaseModel):
    """Ranked open offer with INR economics, demand gap and deterministic reasons."""

    model_config = ConfigDict(
        from_attributes=True, json_schema_serialization_defaults_required=True
    )

    item_id: str
    product_id: str
    product_name: str
    kind: ProductKind
    destination_id: str
    destination_name: str
    travel_week: date
    score: float
    demand_p50: float
    demand_gap: float
    unit_cost: float
    market_rate: float
    rate_discount: float
    margin: float
    sell_through_probability: float = Field(ge=0, le=1)
    reasons: list[ReasonCode]
    score_components: ScoreComponents
    demand_p10: float
    demand_p90: float
    supplier_id: str | None
    supplier_name: str | None
    offer_id: str | None
    available_units: int
    buy_by: date | None
    order_deadline: date | None = Field(None, description=ORDER_DEADLINE_DESCRIPTION)
    deadline_status: DeadlineStatus | None = None
    lead_weeks: int | None = Field(description="Whole weeks from the offer week to travel.")

    @classmethod
    def at(cls, value: object, as_of: date) -> "Opportunity":
        """Map an engine opportunity and classify its quote on the decision date."""
        item = cls.model_validate(value)
        if item.buy_by is not None:
            item.order_deadline = order_deadline(item.buy_by)
            item.deadline_status = deadline_status(item.order_deadline, as_of)
        return item


class OpportunityPage(BaseModel):
    """Filtered opportunities with total count before pagination."""

    model_config = ConfigDict(from_attributes=True)

    items: list[Opportunity]
    total: int
    limit: int
    offset: int


class IntegerRange(BaseModel):
    """Inclusive range in units or days, as specified by its enclosing field."""

    min: int
    max: int


class FractionRange(BaseModel):
    """Inclusive range of dimensionless fractions."""

    min: float
    max: float


class WeekRange(BaseModel):
    """Inclusive range of ISO Mondays."""

    min: date
    max: date


class SupplierPlanExposure(BaseModel):
    """Supplier concentration across the full saved plan."""

    plan_id: str
    spend_share: float | None
    spend_share_reason: str | None
    line_count: int


class SupplierScorecard(BaseModel):
    """Point-in-time catalog, open allotments and optional saved-plan exposure."""

    supplier_id: str
    name: str
    as_of: date
    destination_ids: list[str]
    kinds: list[ProductKind]
    product_count: int
    open_offer_count: int
    median_discount: float | None = Field(
        description="Median of 1 minus unit cost divided by market rate."
    )
    discount_reason: str | None
    lot_size_range: IntegerRange | None
    minimum_order_range: IntegerRange | None
    typical_offer_lead_weeks: float | None = Field(description="Median weeks from quote to travel.")
    offer_expiry_range: WeekRange | None
    available_units: dict[ProductKind, int] = Field(
        description="Room-nights or seats, keyed by product kind."
    )
    offer_statistics_reason: str | None
    observed_fill_rate: float | None
    observed_reliability: float | None
    reliability_reason: str | None
    payment_terms: str
    release_days_range: IntegerRange | None
    refund_share_range: FractionRange | None
    not_modeled: list[str]
    plan_exposure: SupplierPlanExposure | None
    plan_exposure_reason: str | None


class SegmentMetric(BaseModel):
    """Backtest error and coverage for one lead or destination type."""

    segment: str
    wape: float
    coverage_p10_p90: float
    rows: int
    baseline_wape_seasonal_naive: float | None = Field(
        None, description="Seasonal-naive WAPE on the same rows when available."
    )
    bias: float | None = None
    low_support: bool = Field(False, description="True when the segment has fewer than 200 rows.")


class CalibrationPoint(BaseModel):
    """Nominal quantile probability and observed cumulative frequency."""

    nominal: float
    empirical: float


class RemainingDemandMetrics(BaseModel):
    """Calibration against net bookings still to come after the decision week."""

    wape: float
    bias: float
    coverage_p10_p90: float
    rows: int
    calibration: list[CalibrationPoint]
    by_lead: list[SegmentMetric]
    method: str


class ModelMetrics(BaseModel):
    """Persisted rolling-origin forecast accuracy and optional demand recovery scores."""

    model: ModelInfo
    wape: float
    pinball: float
    coverage_p10_p90: float
    bias: float
    baseline_wape_seasonal_naive: float
    baseline_wape_moving_average: float
    by_lead: list[SegmentMetric]
    by_dest_type: list[SegmentMetric]
    calibration: list[CalibrationPoint]
    unconstraining_recovery: float | None
    unconstraining_wape: float | None
    raw_bookings_wape: float | None
    remaining_demand: RemainingDemandMetrics | None = None
    remaining_demand_unavailable_reason: str | None = None
