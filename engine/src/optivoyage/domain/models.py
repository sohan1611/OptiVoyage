"""Frozen construction records; validated DataFrames are the interchange format."""

from dataclasses import dataclass
from datetime import date

from optivoyage.domain.enums import (
    DestinationType,
    EventKind,
    EventScope,
    PaymentTerms,
    ProductKind,
    Region,
    RoomType,
    SupplierKind,
)


@dataclass(frozen=True, slots=True)
class Destination:
    destination_id: str
    name: str
    country: str
    region: Region
    dest_type: DestinationType
    airport: str
    lat: float
    lon: float
    currency: str
    seasonality_profile: str
    demand_index: float
    growth_rate: float
    price_level: float
    is_international: bool


@dataclass(frozen=True, slots=True)
class Supplier:
    supplier_id: str
    name: str
    kind: SupplierKind
    release_days: int
    refund_share: float
    payment_terms: PaymentTerms
    currency: str


@dataclass(frozen=True, slots=True)
class Product:
    product_id: str
    kind: ProductKind
    destination_id: str
    supplier_id: str
    name: str
    star_band: int | None
    room_type: RoomType | None
    origin: str | None
    capacity: int
    base_rate: float
    lot_size: int
    min_units: int


@dataclass(frozen=True, slots=True)
class CalendarEvent:
    event_id: str
    name: str
    kind: EventKind
    start_date: date
    end_date: date
    scope: EventScope
    scope_value: str | None
    intensity: float
