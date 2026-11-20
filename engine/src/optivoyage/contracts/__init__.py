"""Strict, coercing pandas contracts for dimensions, offers and weekly facts."""

from collections.abc import Mapping
from typing import ClassVar, cast

import pandas as pd
import pandera.pandas as pa
from pandera.typing import Series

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
from optivoyage.twin.seasonality import SEASONALITY

SLUG = r"^[a-z0-9]+(?:[-_][a-z0-9]+)*$"


class TableModel(pa.DataFrameModel):
    """Common strict schema and timezone-naive, normalized ISO-week checks."""

    class Config:
        strict = True
        coerce = True

    @pa.dataframe_check
    @classmethod
    def monday_weeks(cls, df: pd.DataFrame) -> bool:
        """Require every week-valued column to be a timezone-naive midnight Monday."""
        for column in df.columns:
            if column == "week" or column.endswith("_week"):
                values = df[column]
                if not pd.api.types.is_datetime64_ns_dtype(values.dtype):
                    return False
                if not bool(
                    ((values.dt.day_of_week == 0) & (values == values.dt.normalize())).all()
                ):
                    return False
        return True


class Destinations(TableModel):
    destination_id: Series[str] = pa.Field(unique=True, str_matches=SLUG)
    name: Series[str]
    country: Series[str]
    region: Series[str] = pa.Field(isin=list(Region))
    dest_type: Series[str] = pa.Field(isin=list(DestinationType))
    airport: Series[str]
    lat: Series[float] = pa.Field(ge=-90, le=90)
    lon: Series[float] = pa.Field(ge=-180, le=180)
    currency: Series[str]
    seasonality_profile: Series[str] = pa.Field(isin=list(SEASONALITY))
    demand_index: Series[float] = pa.Field(gt=0)
    growth_rate: Series[float]
    price_level: Series[float] = pa.Field(gt=0)
    is_international: Series[bool]


class Suppliers(TableModel):
    supplier_id: Series[str] = pa.Field(unique=True, str_matches=SLUG)
    name: Series[str]
    kind: Series[str] = pa.Field(isin=list(SupplierKind))
    release_days: Series[int] = pa.Field(ge=0)
    refund_share: Series[float] = pa.Field(ge=0, le=1)
    payment_terms: Series[str] = pa.Field(isin=list(PaymentTerms))
    currency: Series[str]


class Products(TableModel):
    product_id: Series[str] = pa.Field(unique=True, str_matches=SLUG)
    kind: Series[str] = pa.Field(isin=list(ProductKind))
    destination_id: Series[str] = pa.Field(str_matches=SLUG)
    supplier_id: Series[str] = pa.Field(str_matches=SLUG)
    name: Series[str]
    star_band: Series[pd.Int64Dtype] = pa.Field(nullable=True, ge=3, le=5)
    room_type: Series[str] = pa.Field(nullable=True, isin=list(RoomType))
    origin: Series[str] = pa.Field(nullable=True)
    capacity: Series[int] = pa.Field(gt=0)
    base_rate: Series[float] = pa.Field(gt=0)
    lot_size: Series[int] = pa.Field(ge=1)
    min_units: Series[int] = pa.Field(ge=0)

    @pa.dataframe_check
    @classmethod
    def product_shape(cls, df: pd.DataFrame) -> Series[bool]:
        """Require hotel room metadata and flight origins on their respective product rows."""
        hotels = df["kind"] == ProductKind.HOTEL_ROOM
        flights = df["kind"] == ProductKind.FLIGHT_BLOCK
        return cast(
            Series[bool],
            (hotels & df["star_band"].notna() & df["room_type"].notna() & df["origin"].isna())
            | (
                flights
                & df["origin"].notna()
                & df["origin"].ne("")
                & df["star_band"].isna()
                & df["room_type"].isna()
            ),
        )


class CalendarEvents(TableModel):
    event_id: Series[str] = pa.Field(unique=True, str_matches=SLUG)
    name: Series[str]
    kind: Series[str] = pa.Field(isin=list(EventKind))
    start_date: Series[pa.DateTime]
    end_date: Series[pa.DateTime]
    scope: Series[str] = pa.Field(isin=list(EventScope))
    scope_value: Series[str] = pa.Field(nullable=True)
    intensity: Series[float] = pa.Field(ge=-1, le=3)

    @pa.dataframe_check
    @classmethod
    def ordered_dates(cls, df: pd.DataFrame) -> Series[bool]:
        """Require inclusive event windows to start no later than they end."""
        return cast(Series[bool], df["start_date"] <= df["end_date"])

    @pa.dataframe_check
    @classmethod
    def scoped_values(cls, df: pd.DataFrame) -> Series[bool]:
        """Require an explicit destination or region on scoped events."""
        return cast(
            Series[bool],
            (df["scope"] == EventScope.ALL)
            | (df["scope_value"].notna() & df["scope_value"].ne("")),
        )


class AllotmentOffers(TableModel):
    offer_id: Series[str] = pa.Field(unique=True, str_matches=SLUG)
    product_id: Series[str] = pa.Field(str_matches=SLUG)
    travel_week: Series[pa.DateTime]
    offer_week: Series[pa.DateTime]
    unit_cost: Series[float] = pa.Field(gt=0)
    block_size: Series[int] = pa.Field(gt=0)
    min_units: Series[int] = pa.Field(ge=0)
    available_units: Series[int] = pa.Field(ge=0)
    release_days: Series[int] = pa.Field(ge=0)
    refund_share: Series[float] = pa.Field(ge=0, le=1)

    class Config:
        unique: ClassVar[list[str]] = ["product_id", "travel_week", "offer_week"]

    @pa.dataframe_check
    @classmethod
    def ordered_weeks(cls, df: pd.DataFrame) -> Series[bool]:
        """Require offers to precede travel."""
        return cast(Series[bool], df["offer_week"] <= df["travel_week"])


class Searches(TableModel):
    product_id: Series[str] = pa.Field(str_matches=SLUG)
    search_week: Series[pa.DateTime]
    stay_week: Series[pa.DateTime]
    searches: Series[int] = pa.Field(ge=0)
    sold_out_searches: Series[int] = pa.Field(ge=0)

    class Config:
        unique: ClassVar[list[str]] = ["product_id", "search_week", "stay_week"]

    @pa.dataframe_check
    @classmethod
    def ordered_weeks(cls, df: pd.DataFrame) -> Series[bool]:
        """Require search activity to precede stays."""
        return cast(Series[bool], df["search_week"] <= df["stay_week"])

    @pa.dataframe_check
    @classmethod
    def sold_out_subset(cls, df: pd.DataFrame) -> Series[bool]:
        """Require sold-out searches to be a subset of all searches."""
        return cast(Series[bool], df["sold_out_searches"] <= df["searches"])


class Bookings(TableModel):
    product_id: Series[str] = pa.Field(str_matches=SLUG)
    booking_week: Series[pa.DateTime]
    stay_week: Series[pa.DateTime]
    units: Series[int] = pa.Field(ge=0)
    avg_price: Series[float] = pa.Field(ge=0)

    class Config:
        unique: ClassVar[list[str]] = ["product_id", "booking_week", "stay_week"]

    @pa.dataframe_check
    @classmethod
    def ordered_weeks(cls, df: pd.DataFrame) -> Series[bool]:
        """Require bookings to precede stays."""
        return cast(Series[bool], df["booking_week"] <= df["stay_week"])


class Cancellations(TableModel):
    product_id: Series[str] = pa.Field(str_matches=SLUG)
    cancel_week: Series[pa.DateTime]
    stay_week: Series[pa.DateTime]
    units: Series[int] = pa.Field(ge=0)

    class Config:
        unique: ClassVar[list[str]] = ["product_id", "cancel_week", "stay_week"]

    @pa.dataframe_check
    @classmethod
    def ordered_weeks(cls, df: pd.DataFrame) -> Series[bool]:
        """Require cancellations to precede stays."""
        return cast(Series[bool], df["cancel_week"] <= df["stay_week"])


class RateQuotes(TableModel):
    product_id: Series[str] = pa.Field(str_matches=SLUG)
    quote_week: Series[pa.DateTime]
    stay_week: Series[pa.DateTime]
    market_rate: Series[float] = pa.Field(gt=0)

    class Config:
        unique: ClassVar[list[str]] = ["product_id", "quote_week", "stay_week"]

    @pa.dataframe_check
    @classmethod
    def ordered_weeks(cls, df: pd.DataFrame) -> Series[bool]:
        """Require quotes to precede stays."""
        return cast(Series[bool], df["quote_week"] <= df["stay_week"])


class FxRates(TableModel):
    currency: Series[str]
    week: Series[pa.DateTime]
    inr_per_unit: Series[float] = pa.Field(gt=0)

    class Config:
        unique: ClassVar[list[str]] = ["currency", "week"]


class TrendIndex(TableModel):
    destination_id: Series[str] = pa.Field(str_matches=SLUG)
    week: Series[pa.DateTime]
    index: Series[float] = pa.Field(ge=0)

    class Config:
        unique: ClassVar[list[str]] = ["destination_id", "week"]


class GroundTruthDemand(TableModel):
    product_id: Series[str] = pa.Field(str_matches=SLUG)
    stay_week: Series[pa.DateTime]
    true_demand: Series[float] = pa.Field(ge=0)
    expected_demand: Series[float] = pa.Field(ge=0)

    class Config:
        unique: ClassVar[list[str]] = ["product_id", "stay_week"]


class Shocks(TableModel):
    shock_id: Series[str] = pa.Field(unique=True, str_matches=SLUG)
    destination_id: Series[str] = pa.Field(str_matches=SLUG)
    start_week: Series[pa.DateTime]
    end_week: Series[pa.DateTime]
    kind: Series[str] = pa.Field(isin=["negative", "positive"])
    multiplier: Series[float] = pa.Field(gt=0)

    @pa.dataframe_check
    @classmethod
    def ordered_weeks(cls, df: pd.DataFrame) -> Series[bool]:
        """Require inclusive shock windows with non-negative duration."""
        return cast(Series[bool], df["end_week"] >= df["start_week"])


class Availability(TableModel):
    product_id: Series[str] = pa.Field(str_matches=SLUG)
    stay_week: Series[pa.DateTime]
    available_units: Series[int] = pa.Field(ge=0)

    class Config:
        unique: ClassVar[list[str]] = ["product_id", "stay_week"]


class ProductParams(TableModel):
    product_id: Series[str] = pa.Field(unique=True, str_matches=SLUG)
    utilization: Series[float] = pa.Field(ge=0.35, le=0.95)
    conv_ref: Series[float] = pa.Field(gt=0, lt=1)
    markup: Series[float] = pa.Field(gt=1)
    lead_mean_weeks: Series[float] = pa.Field(gt=0)
    price_elasticity: Series[float] = pa.Field(lt=0)


CONTRACTS: dict[str, type[pa.DataFrameModel]] = {
    "destinations": Destinations,
    "suppliers": Suppliers,
    "products": Products,
    "calendar_events": CalendarEvents,
    "allotment_offers": AllotmentOffers,
    "searches": Searches,
    "bookings": Bookings,
    "cancellations": Cancellations,
    "rate_quotes": RateQuotes,
    "fx_rates": FxRates,
    "trend_index": TrendIndex,
    "ground_truth_demand": GroundTruthDemand,
    "shocks": Shocks,
    "availability": Availability,
    "product_params": ProductParams,
}


def validate(name: str, df: pd.DataFrame) -> pd.DataFrame:
    """Coerce a named table to its strict schema, collecting all failures in SchemaErrors."""
    if name.startswith("future_") and name[7:] in {
        "searches",
        "bookings",
        "cancellations",
        "rate_quotes",
        "allotment_offers",
        "fx_rates",
        "trend_index",
    }:
        name = name[7:]
    if name not in CONTRACTS:
        raise ValueError(f"Unknown contract {name!r}; choose from {sorted(CONTRACTS)}")
    return CONTRACTS[name].validate(df, lazy=True)


def check_references(tables: Mapping[str, pd.DataFrame]) -> list[str]:
    """Report orphan IDs and missing referenced tables for any supplied table subset."""
    links = [
        ("products", "destination_id", "destinations", "destination_id"),
        ("products", "supplier_id", "suppliers", "supplier_id"),
        ("trend_index", "destination_id", "destinations", "destination_id"),
    ]
    links.extend(
        (name, "product_id", "products", "product_id")
        for name in (
            "allotment_offers",
            "searches",
            "bookings",
            "cancellations",
            "rate_quotes",
            "ground_truth_demand",
        )
    )
    errors: list[str] = []
    for source, column, target, key in links:
        if source not in tables or tables[source].empty:
            continue
        if column not in tables[source]:
            errors.append(f"{source}: missing reference column {column}")
            continue
        if target not in tables or key not in tables[target]:
            errors.append(f"{source}.{column}: missing referenced table/column {target}.{key}")
            continue
        missing = set(tables[source][column].dropna()) - set(tables[target][key].dropna())
        if missing:
            errors.append(f"{source}.{column} references unknown {target}.{key}: {sorted(missing)}")
    return errors
