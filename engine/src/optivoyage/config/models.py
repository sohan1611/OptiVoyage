"""Validated, explicit simulation inputs independent of the wall clock."""

from datetime import date
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from optivoyage.domain.enums import RoomType

NEUTRAL_FLIGHT_MONTHLY_MULTIPLIERS = (1.0,) * 12
EMPIRICAL_HOTEL_MAX_LEAD_WEEKS = 52
# DGCA India, Jan 2019-Oct 2026 excluding 2020-21. Divide complete-year monthly
# indices (2019, 2022-25) by the seed-7 small twin's 2024-26 monthly indices.
# See docs/data/mappings/dgca.md for the annual-mean method and source receipts.
DGCA_FLIGHT_MONTHLY_MULTIPLIERS = (
    0.723,
    0.922,
    0.993,
    1.154,
    1.083,
    1.137,
    1.560,
    1.415,
    1.255,
    0.948,
    0.871,
    0.693,
)


class DynamicsConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    cancellation_base_rate: float = Field(default=0.15, ge=0, le=1)
    allotment_discount_range: tuple[float, float] = (0.005, 0.02)
    allotment_discount_floor: float = Field(default=0.005, gt=0, lt=1)
    allotment_discount_cap: float = Field(default=0.08, gt=0, lt=1)
    shock_rate_per_year: float = Field(default=1.5, ge=0)
    max_lead_weeks: int = Field(default=26, ge=0)
    utilization_mean: float = Field(default=0.70, gt=0, le=1)
    utilization_sd: float = Field(default=0.08, ge=0)
    overdispersion_k: float = Field(default=8.0, gt=0)
    lead_mean_weeks_international: float = Field(default=8.0, gt=0)
    lead_mean_weeks_leisure: float = Field(default=5.0, gt=0)
    lead_mean_weeks_city: float = Field(default=2.5, gt=0)
    lead_shape: float = Field(default=2.0, gt=0)
    peak_lead_stretch: float = Field(default=1.4, gt=0)
    hotel_lead_profile: Literal["gamma", "empirical"] = "gamma"
    conv_ref_range: tuple[float, float] = (0.02, 0.06)
    price_elasticity: float = Field(default=-5.0, lt=0)
    markup_range: tuple[float, float] = (1.04, 1.15)
    cancel_weekly_hazard: float = Field(default=0.0105, ge=0, le=0.5)
    season_price_exponent: float = Field(default=0.45, ge=0)
    event_price_exponent: float = Field(default=0.5, ge=0)
    last_minute_premium: float = Field(default=0.22, ge=0)
    last_minute_tau_weeks: float = Field(default=4.0, gt=0)
    distressed_discount: float = Field(default=0.20, ge=0, lt=1)
    distressed_tau_weeks: float = Field(default=3.0, gt=0)
    booking_pressure_soft: float = Field(default=0.50, ge=0)
    booking_pressure_firm: float = Field(default=0.90, gt=0)
    booking_pressure_prior_units: float = Field(default=10.0, ge=0)
    early_bird_discount: float = Field(default=0.0, ge=0, lt=1)
    rate_noise_sigma: float = Field(default=0.04, ge=0)
    offer_leads: tuple[int, ...] = (20, 18, 16, 14, 12, 10, 8, 6, 4, 2)
    hotel_offer_leads: tuple[int, ...] | None = None
    offer_probability_peak: float = Field(default=0.7, ge=0, le=1)
    offer_probability_offpeak: float = Field(default=0.45, ge=0, le=1)
    peak_discount_cut: float = Field(default=0.005, ge=0)
    first_offer_share_range: tuple[float, float] = (0.99, 0.999)
    offer_share_decay: float = Field(default=1.0, gt=0, le=1)
    late_offer_max_lead: int = Field(default=6, ge=0)
    late_offer_probability_soft: float = Field(default=0.45, ge=0, le=1)
    late_offer_probability_firm: float = Field(default=0.10, ge=0, le=1)
    late_offer_share: float = Field(default=0.95, gt=0, le=1)
    offer_soft_discount_extra: float = Field(default=0.30, ge=0, lt=1)
    late_offer_discount_extra: float = Field(default=0.08, ge=0, lt=1)
    negative_shock_share: float = Field(default=0.7, ge=0, le=1)
    shock_duration_weeks: tuple[int, int] = (2, 8)
    negative_shock_multiplier: tuple[float, float] = (0.4, 0.8)
    positive_shock_multiplier: tuple[float, float] = (1.2, 1.6)
    trend_lead_weeks: tuple[int, int] = (2, 6)
    trend_noise_sigma: float = Field(default=0.08, ge=0)
    availability_noise: float = Field(default=0.08, ge=0)
    domestic_flight_monthly_multipliers: tuple[
        Annotated[float, Field(gt=0, allow_inf_nan=False)], ...
    ] = Field(
        default=NEUTRAL_FLIGHT_MONTHLY_MULTIPLIERS,
        min_length=12,
        max_length=12,
        description=(
            "January-December domestic-flight demand factors applied after destination "
            "seasonality and events, with per-product annual volume normalization. "
            "Packaged presets use the DGCA factors in docs/data/mappings/dgca.md."
        ),
    )

    @property
    def hotel_max_lead_weeks(self) -> int:
        """Last modeled hotel lead, in weeks."""
        if self.hotel_lead_profile == "empirical":
            return EMPIRICAL_HOTEL_MAX_LEAD_WEEKS
        return self.max_lead_weeks

    @property
    def effective_hotel_offer_leads(self) -> tuple[int, ...]:
        """Use the shared offer schedule when there is no hotel override."""
        return self.offer_leads if self.hotel_offer_leads is None else self.hotel_offer_leads

    @model_validator(mode="after")
    def validate_discount(self) -> Self:
        """Require ordered ranges and valid offer leads for the weekly dynamics."""
        low, high = self.allotment_discount_range
        if not 0 <= low <= high <= 1:
            raise ValueError("allotment_discount_range must satisfy 0 <= low <= high <= 1")
        for name in ("conv_ref_range", "first_offer_share_range"):
            low, high = getattr(self, name)
            if not 0 < low <= high < 1:
                raise ValueError(f"{name} must satisfy 0 < low <= high < 1")
        low, high = self.markup_range
        if not 1 < low <= high:
            raise ValueError("markup_range must satisfy 1 < low <= high")
        for name in ("negative_shock_multiplier", "positive_shock_multiplier"):
            low, high = getattr(self, name)
            if not 0 < low <= high:
                raise ValueError(f"{name} must satisfy 0 < low <= high")
        for name in ("shock_duration_weeks", "trend_lead_weeks"):
            low, high = getattr(self, name)
            if not 0 <= low <= high or (name == "shock_duration_weeks" and low == 0):
                raise ValueError(f"{name} requires ordered non-negative bounds (duration >= 1)")
        if len(set(self.offer_leads)) != len(self.offer_leads) or any(
            lead < 0 or lead > self.max_lead_weeks for lead in self.offer_leads
        ):
            raise ValueError("offer_leads must be distinct leads in 0..max_lead_weeks")
        hotel_leads = self.effective_hotel_offer_leads
        if len(set(hotel_leads)) != len(hotel_leads) or any(
            not 0 <= lead <= self.hotel_max_lead_weeks for lead in hotel_leads
        ):
            raise ValueError("hotel_offer_leads must be distinct leads in 0..hotel_max_lead_weeks")
        if self.booking_pressure_soft >= self.booking_pressure_firm:
            raise ValueError("booking_pressure_soft must be below booking_pressure_firm")
        if self.late_offer_probability_soft < self.late_offer_probability_firm:
            raise ValueError("late_offer_probability_soft must be at least the firm probability")
        if self.allotment_discount_floor > self.allotment_discount_cap:
            raise ValueError("allotment_discount_floor must not exceed allotment_discount_cap")
        if (
            max(self.allotment_discount_floor, self.allotment_discount_range[1])
            + self.offer_soft_discount_extra
            + self.late_offer_discount_extra
            >= 1
        ):
            raise ValueError("Maximum allotment and soft/late discounts must sum to less than 1")
        return self


class SimulationConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    seed: int = Field(ge=0)
    as_of: date
    history_start: date
    horizon_end: date
    destinations: list[str] | Literal["all"]
    hotels_per_destination: int = Field(ge=1, le=12)
    room_types: list[RoomType] = Field(min_length=1)
    max_routes_per_destination: int = Field(ge=0, le=6)
    hubs: list[str] = Field(default_factory=lambda: ["DEL", "BOM", "BLR", "MAA", "HYD", "CCU"])
    demand_scale: float = Field(default=1.0, gt=0)
    dynamics: DynamicsConfig = Field(default_factory=DynamicsConfig)

    @model_validator(mode="after")
    def validate_inputs(self) -> Self:
        """Check chronology and catalog membership before constructing simulation tables."""
        from optivoyage.twin.catalog import DESTINATIONS, HUB_COORDINATES

        if not self.history_start < self.as_of < self.horizon_end:
            raise ValueError("Dates must satisfy history_start < as_of < horizon_end")
        if self.destinations != "all":
            unknown = set(self.destinations) - {d.destination_id for d in DESTINATIONS}
            if unknown:
                raise ValueError(f"Unknown destinations: {sorted(unknown)}")
            if len(set(self.destinations)) != len(self.destinations):
                raise ValueError("destinations must not contain duplicates")
        if len(set(self.room_types)) != len(self.room_types):
            raise ValueError("room_types must not contain duplicates")
        if set(self.hubs) - HUB_COORDINATES.keys():
            raise ValueError("hubs must use supported Indian hub airport codes")
        if len(set(self.hubs)) != len(self.hubs):
            raise ValueError("hubs must not contain duplicates")
        return self
