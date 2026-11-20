"""Shared deterministic dimensions and one valid row for every weekly fact contract."""

import pandas as pd
import pytest

from optivoyage.config import load_preset
from optivoyage.twin.catalog import Catalog, build_catalog


@pytest.fixture(scope="session")
def tiny_catalog() -> Catalog:
    return build_catalog(load_preset("tiny"))


@pytest.fixture(scope="session")
def full_catalog() -> Catalog:
    return build_catalog(load_preset("full"))


@pytest.fixture
def valid_tables(tiny_catalog: Catalog) -> dict[str, pd.DataFrame]:
    product_id = tiny_catalog.products.loc[0, "product_id"]
    monday = pd.Timestamp("2026-11-16")
    later = pd.Timestamp("2026-11-23")
    return {
        "destinations": tiny_catalog.destinations.copy(),
        "suppliers": tiny_catalog.suppliers.copy(),
        "products": tiny_catalog.products.copy(),
        "calendar_events": tiny_catalog.calendar_events.copy(),
        "allotment_offers": pd.DataFrame(
            [
                {
                    "offer_id": "offer-1",
                    "product_id": product_id,
                    "travel_week": later,
                    "offer_week": monday,
                    "unit_cost": 2000.0,
                    "block_size": 5,
                    "min_units": 0,
                    "available_units": 50,
                    "release_days": 7,
                    "refund_share": 0.5,
                }
            ]
        ),
        "searches": pd.DataFrame(
            [
                {
                    "product_id": product_id,
                    "search_week": monday,
                    "stay_week": later,
                    "searches": 10,
                    "sold_out_searches": 3,
                }
            ]
        ),
        "bookings": pd.DataFrame(
            [
                {
                    "product_id": product_id,
                    "booking_week": monday,
                    "stay_week": later,
                    "units": 5,
                    "avg_price": 3000.0,
                }
            ]
        ),
        "cancellations": pd.DataFrame(
            [
                {
                    "product_id": product_id,
                    "cancel_week": monday,
                    "stay_week": later,
                    "units": 0,
                }
            ]
        ),
        "rate_quotes": pd.DataFrame(
            [
                {
                    "product_id": product_id,
                    "quote_week": monday,
                    "stay_week": later,
                    "market_rate": 3100.0,
                }
            ]
        ),
        "fx_rates": pd.DataFrame([{"currency": "INR", "week": monday, "inr_per_unit": 1.0}]),
        "trend_index": pd.DataFrame([{"destination_id": "goa", "week": monday, "index": 1.1}]),
        "ground_truth_demand": pd.DataFrame(
            [
                {
                    "product_id": product_id,
                    "stay_week": later,
                    "true_demand": 7.5,
                }
            ]
        ),
    }
