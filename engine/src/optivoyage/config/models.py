"""Validated, explicit simulation inputs independent of the wall clock."""

from datetime import date
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from optivoyage.domain.enums import RoomType


class DynamicsConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    cancellation_base_rate: float = Field(default=0.15, ge=0, le=1)
    allotment_discount_range: tuple[float, float] = (0.10, 0.30)
    shock_rate_per_year: float = Field(default=1.5, ge=0)
    max_lead_weeks: int = Field(default=26, ge=0)
    utilization_mean: float = Field(default=0.62, gt=0, le=1)
    utilization_sd: float = Field(default=0.08, ge=0)
    overdispersion_k: float = Field(default=8.0, gt=0)
    lead_mean_weeks_international: float = Field(default=8.0, gt=0)
    lead_mean_weeks_leisure: float = Field(default=5.0, gt=0)
    lead_mean_weeks_city: float = Field(default=2.5, gt=0)
    lead_shape: float = Field(default=2.0, gt=0)
    peak_lead_stretch: float = Field(default=1.4, gt=0)
    conv_ref_range: tuple[float, float] = (0.02, 0.06)
    price_elasticity: float = Field(default=-4.0, lt=0)
    markup_range: tuple[float, float] = (1.04, 1.15)
    cancel_weekly_hazard: float = Field(default=0.0105, ge=0, le=0.5)
    season_price_exponent: float = Field(default=0.45, ge=0)
    event_price_exponent: float = Field(default=0.5, ge=0)
    last_minute_premium: float = Field(default=0.18, ge=0)
    last_minute_tau_weeks: float = Field(default=4.0, gt=0)
    early_bird_discount: float = Field(default=0.03, ge=0, lt=1)
    rate_noise_sigma: float = Field(default=0.04, ge=0)
    offer_leads: tuple[int, ...] = (20, 16, 12, 8)
    offer_probability_peak: float = Field(default=0.7, ge=0, le=1)
    offer_probability_offpeak: float = Field(default=0.45, ge=0, le=1)
    peak_discount_cut: float = Field(default=0.05, ge=0)
    first_offer_share_range: tuple[float, float] = (0.3, 0.6)
    offer_share_decay: float = Field(default=0.8, gt=0, le=1)
    negative_shock_share: float = Field(default=0.7, ge=0, le=1)
    shock_duration_weeks: tuple[int, int] = (2, 8)
    negative_shock_multiplier: tuple[float, float] = (0.4, 0.8)
    positive_shock_multiplier: tuple[float, float] = (1.2, 1.6)
    trend_lead_weeks: tuple[int, int] = (2, 6)
    trend_noise_sigma: float = Field(default=0.08, ge=0)
    availability_noise: float = Field(default=0.08, ge=0)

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
