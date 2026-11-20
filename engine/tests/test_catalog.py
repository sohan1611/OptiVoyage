import re
from dataclasses import FrozenInstanceError

import numpy as np
import pandera.pandas as pa
import pytest

from optivoyage.config import SimulationConfig, load_preset
from optivoyage.contracts import check_references, validate
from optivoyage.domain.enums import ProductKind
from optivoyage.twin.catalog import (
    DESTINATIONS,
    HUB_COORDINATES,
    Catalog,
    build_catalog,
    haversine_km,
)

DIMENSIONS = ("destinations", "suppliers", "products", "calendar_events")


def test_deterministic(tiny_catalog: Catalog) -> None:
    rebuilt = build_catalog(load_preset("tiny"))
    for name in DIMENSIONS:
        assert getattr(tiny_catalog, name).equals(getattr(rebuilt, name))


def test_seed_changes_inventory_only(tiny_catalog: Catalog) -> None:
    config = SimulationConfig.model_validate(tiny_catalog.config.model_dump() | {"seed": 8})
    other = build_catalog(config)
    assert tiny_catalog.destinations.equals(other.destinations)
    assert tiny_catalog.calendar_events.equals(other.calendar_events)
    assert not tiny_catalog.products.equals(other.products)


def test_independent_streams(tiny_catalog: Catalog) -> None:
    data = tiny_catalog.config.model_dump()
    more_hotels = build_catalog(
        SimulationConfig.model_validate(data | {"hotels_per_destination": 3})
    )
    more_flights = build_catalog(
        SimulationConfig.model_validate(data | {"max_routes_per_destination": 2})
    )
    for left, right, kind in (
        (tiny_catalog, more_hotels, ProductKind.FLIGHT_BLOCK),
        (tiny_catalog, more_flights, ProductKind.HOTEL_ROOM),
    ):
        assert left.suppliers.equals(right.suppliers)
        a = left.products.loc[left.products["kind"] == kind].reset_index(drop=True)
        b = right.products.loc[right.products["kind"] == kind].reset_index(drop=True)
        assert a.equals(b)


def test_sizes(tiny_catalog: Catalog, full_catalog: Catalog) -> None:
    assert tiny_catalog.summary()["destinations"] == 5
    assert tiny_catalog.summary()["hotel_products"] == 10
    assert 1 <= tiny_catalog.summary()["flight_products"] <= 5
    assert full_catalog.summary()["destinations"] == 36
    assert full_catalog.summary()["hotel_products"] == 432
    assert 80 <= full_catalog.summary()["flight_products"] <= 120
    assert len(full_catalog.suppliers.query("kind == 'hotel_group'")) == 10
    assert len(full_catalog.suppliers.query("kind == 'airline'")) == 5


def test_all_dimensions_validate_and_reference(full_catalog: Catalog) -> None:
    tables = {name: getattr(full_catalog, name) for name in DIMENSIONS}
    for name, table in tables.items():
        assert validate(name, table).equals(table)
        assert table.iloc[:, 0].is_unique
    assert check_references(tables) == []
    assert len(DESTINATIONS) == 36
    assert full_catalog.destinations["is_international"].equals(
        full_catalog.destinations["country"].ne("India").rename("is_international")
    )


def test_inventory_units_and_terms(full_catalog: Catalog) -> None:
    products = full_catalog.products
    hotels = products.loc[products["kind"] == "hotel_room"]
    flights = products.loc[products["kind"] == "flight_block"]
    assert str(products["star_band"].dtype) == "Int64"
    for column in ("product_id", "destination_id", "supplier_id", "name"):
        assert str(products[column].dtype) == "str"
    for column in ("capacity", "lot_size", "min_units"):
        assert str(products[column].dtype) == "int64"
    assert str(products["base_rate"].dtype) == "float64"
    assert (products["base_rate"] % 50 == 0).all()
    assert (hotels["capacity"] % 7 == 0).all()
    for star, lo, hi in ((3, 20, 60), (4, 15, 45), (5, 10, 30)):
        assert hotels.loc[hotels["star_band"] == star, "capacity"].between(lo * 7, hi * 7).all()
    assert (hotels["lot_size"] == 5).all()
    assert set(hotels["min_units"]) <= {0, 10, 20}
    assert (flights["lot_size"] == 10).all()
    assert set(flights["min_units"]) <= {0, 20}
    assert set(full_catalog.suppliers["release_days"]) <= {7, 14, 21, 30}
    assert set(full_catalog.suppliers["refund_share"]) <= {0.0, 0.25, 0.5, 0.75}
    assert (full_catalog.suppliers["currency"] == "INR").all()


def test_fictional_unique_hotel_names(full_catalog: Catalog) -> None:
    pattern = re.compile(r"taj|oberoi|itc|marriott|indigo|air india|emirates", re.IGNORECASE)
    for frame in (full_catalog.suppliers, full_catalog.products):
        assert not frame["name"].str.contains(pattern).any()
    hotels = full_catalog.products.query("kind == 'hotel_room'").copy()
    hotels["hotel_id"] = hotels["product_id"].str.rsplit("-", n=1).str[0]
    hotels["hotel_name"] = hotels["name"].str.split(" — ").str[0]
    properties = hotels.drop_duplicates("hotel_id")
    assert not properties.duplicated(["destination_id", "hotel_name"]).any()


def test_flight_routing_and_distance_pricing(full_catalog: Catalog) -> None:
    flights = full_catalog.products.query("kind == 'flight_block'")
    distances: list[float] = []
    rates: list[float] = []
    international_flags: list[bool] = []
    for destination in DESTINATIONS:
        selected = flights.loc[flights["destination_id"] == destination.destination_id]
        expected_distances = {
            hub: haversine_km(*coords, destination.lat, destination.lon)
            for hub, coords in HUB_COORDINATES.items()
            if hub != destination.airport
        }
        expected_hubs = (
            list(expected_distances)
            if destination.is_international
            else sorted(
                (hub for hub in expected_distances if expected_distances[hub] >= 250),
                key=lambda hub: (expected_distances[hub], hub),
            )
        )
        assert selected["origin"].tolist() == expected_hubs[:3]
        assert (
            selected["capacity"]
            .between(
                30 if destination.is_international else 40,
                110 if destination.is_international else 140,
            )
            .all()
        )
        for origin, rate in zip(selected["origin"], selected["base_rate"], strict=True):
            distances.append(expected_distances[origin])
            rates.append(rate)
            international_flags.append(destination.is_international)
    # Lognormal fare noise can invert nearby routes; the distance-price relationship
    # must remain strongly positive within each fare regime.
    for international in (False, True):
        mask = np.asarray(international_flags) == international
        assert np.corrcoef(np.asarray(distances)[mask], np.asarray(rates)[mask])[0, 1] > 0.90


def test_haversine_known_distance() -> None:
    assert haversine_km(0, 0, 0, 0) == 0
    assert haversine_km(*HUB_COORDINATES["DEL"], *HUB_COORDINATES["BOM"]) == pytest.approx(
        1137, abs=5
    )


def test_zero_routes_and_empty_selection() -> None:
    data = load_preset("tiny").model_dump()
    no_flights = build_catalog(
        SimulationConfig.model_validate(data | {"max_routes_per_destination": 0})
    )
    assert no_flights.summary()["flight_products"] == 0
    empty = build_catalog(SimulationConfig.model_validate(data | {"destinations": []}))
    assert empty.destinations.empty
    assert empty.products.empty
    assert check_references({name: getattr(empty, name) for name in DIMENSIONS}) == []


def test_catalog_validates_on_construction(tiny_catalog: Catalog) -> None:
    products = tiny_catalog.products.copy()
    products.loc[0, "capacity"] = -1
    with pytest.raises(pa.errors.SchemaErrors):
        Catalog(
            tiny_catalog.config,
            tiny_catalog.destinations,
            tiny_catalog.suppliers,
            products,
            tiny_catalog.calendar_events,
        )
    with pytest.raises(FrozenInstanceError):
        tiny_catalog.config = load_preset("full")
