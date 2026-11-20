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

    @model_validator(mode="after")
    def validate_discount(self) -> Self:
        """Require ordered fractional discount bounds."""
        low, high = self.allotment_discount_range
        if not 0 <= low <= high <= 1:
            raise ValueError("allotment_discount_range must satisfy 0 <= low <= high <= 1")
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
