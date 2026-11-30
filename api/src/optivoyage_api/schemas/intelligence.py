"""Demand exploration, opportunity ranking and model evaluation payloads."""

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from optivoyage_api.schemas.models import Destination, Product, ProductKind, ReasonCode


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


class ForecastPoint(BaseModel):
    """Seven ordered demand quantiles for one future travel week."""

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


class Driver(BaseModel):
    """Local median tree contribution approximated in demand units."""

    feature: str
    label: str
    contribution: float


class ModelInfo(BaseModel):
    """Identity and training timestamp of the active forecast model."""

    name: str
    version: str
    trained_at: datetime


class ItemForecast(BaseModel):
    """Product history, future uncertainty and drivers for a selected travel week."""

    product: Product
    history: list[HistoryPoint]
    forecast: list[ForecastPoint]
    events: list[CalendarMarker]
    driver_week: date
    drivers: list[Driver]
    model: ModelInfo


class ScoreComponents(BaseModel):
    """Score equals demand_gap times unit_margin times sell_through_probability in that order."""

    model_config = ConfigDict(from_attributes=True)

    demand_gap: float
    unit_margin: float
    sell_through_probability: float


class Opportunity(BaseModel):
    """Ranked open offer with INR economics, demand gap and deterministic reasons."""

    model_config = ConfigDict(from_attributes=True)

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
    lead_weeks: int | None = Field(description="Whole weeks from the offer week to travel.")


class OpportunityPage(BaseModel):
    """Filtered opportunities with total count before pagination."""

    model_config = ConfigDict(from_attributes=True)

    items: list[Opportunity]
    total: int
    limit: int
    offset: int


class SegmentMetric(BaseModel):
    """Backtest error and interval coverage for one lead or destination type."""

    segment: str
    wape: float
    coverage_p10_p90: float
    rows: int


class CalibrationPoint(BaseModel):
    """Nominal quantile probability and observed cumulative frequency."""

    nominal: float
    empirical: float


class ModelMetrics(BaseModel):
    """Persisted rolling-origin forecast accuracy and evaluated demand recovery ratios."""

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
    unconstraining_recovery: float
    unconstraining_wape: float
    raw_bookings_wape: float
