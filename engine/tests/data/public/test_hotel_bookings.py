"""Offline reservation-shaped inputs exercise units, prices, timing and import compatibility."""

import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from optivoyage.data.importing import import_dataset, validate_mapping
from optivoyage.data.public.hotel_bookings import HotelOptions, build_tables, prepare
from optivoyage.features.modeling import build_modeling_table


@pytest.fixture
def reservations() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "hotel": "City Hotel",
                "is_canceled": 0,
                "lead_time": 140,
                "arrival_date_year": 2016,
                "arrival_date_month": "January",
                "arrival_date_day_of_month": 31,
                "stays_in_weekend_nights": 1,
                "stays_in_week_nights": 2,
                "reserved_room_type": "A",
                "adr": 100.0,
                "reservation_status_date": "2016-02-03",
            },
            {
                "hotel": "City Hotel",
                "is_canceled": 0,
                "lead_time": 140,
                "arrival_date_year": 2016,
                "arrival_date_month": "January",
                "arrival_date_day_of_month": 31,
                "stays_in_weekend_nights": 1,
                "stays_in_week_nights": 0,
                "reserved_room_type": "A",
                "adr": 200.0,
                "reservation_status_date": "2016-02-01",
            },
            {
                "hotel": "Resort Hotel",
                "is_canceled": 1,
                "lead_time": 140,
                "arrival_date_year": 2016,
                "arrival_date_month": "January",
                "arrival_date_day_of_month": 31,
                "stays_in_weekend_nights": 1,
                "stays_in_week_nights": 1,
                "reserved_room_type": "D",
                "adr": 80.0,
                "reservation_status_date": "2016-01-10",
            },
        ]
    )


def test_room_nights_prices_and_cancellations(reservations: pd.DataFrame) -> None:
    bundle = build_tables(reservations, HotelOptions(min_room_bookings=1))
    bookings = bundle.tables["bookings"]
    assert bookings["units"].sum() == 6
    city = bookings.loc[bookings["product_id"].eq("lisbon-a")].sort_values("stay_week")
    assert city["units"].tolist() == [2, 2]
    assert city["stay_week"].tolist() == [pd.Timestamp("2016-01-25"), pd.Timestamp("2016-02-01")]
    assert city["avg_price"].tolist() == [13_500, 9_000]
    assert city["booking_week"].eq(pd.Timestamp("2015-09-07")).all()
    cancellations = bundle.tables["cancellations"]
    assert cancellations["units"].sum() == 2
    assert cancellations["cancel_week"].eq(pd.Timestamp("2016-01-04")).all()
    assert cancellations["product_id"].eq("algarve-d").all()
    assert float((bookings["units"] * bookings["avg_price"]).sum()) == 59_400
    assert bundle.tables["destinations"]["country"].eq("Portugal").all()
    for name in ("bookings", "cancellations", "rate_quotes", "allotment_offers"):
        for column in bundle.tables[name]:
            if column.endswith("_week"):
                assert str(bundle.tables[name][column].dtype) == "datetime64[ns]"
                assert bundle.tables[name][column].dt.day_of_week.eq(0).all()


def test_supply_parameters_and_price_visibility(reservations: pd.DataFrame) -> None:
    options = HotelOptions(min_room_bookings=1)
    bundle = build_tables(reservations, options)
    offers = bundle.tables["allotment_offers"]
    quotes = bundle.tables["rate_quotes"]
    visible = pd.merge_asof(
        offers.sort_values("offer_week"),
        quotes.sort_values("quote_week"),
        by="product_id",
        left_on="offer_week",
        right_on="quote_week",
        # This sample has the same price across stay weeks for the resort. The
        # exact product/stay match below also checks city prices across the boundary.
    )
    assert visible["quote_week"].le(visible["offer_week"]).all()
    matched = offers.merge(
        quotes.rename(columns={"stay_week": "travel_week"}),
        on=["product_id", "travel_week"],
        validate="many_to_one",
    )
    np.testing.assert_allclose(matched["unit_cost"], matched["market_rate"] * 0.75)
    assert offers["release_days"].eq(14).all()
    assert offers["refund_share"].eq(0.5).all()
    assert not offers.duplicated(["product_id", "travel_week", "offer_week"]).any()
    city = bundle.tables["products"].set_index("product_id").loc["lisbon-a"]
    assert city["capacity"] == 3  # ceil(peak 2 room-nights * 1.2)
    assert offers["available_units"].eq(1).all()
    late = reservations.iloc[[0]].copy()
    late["lead_time"] = 1
    late["adr"] = 999.0
    changed = build_tables(pd.concat([reservations, late]), options)
    original = offers.sort_values("offer_id").reset_index(drop=True)
    updated = changed.tables["allotment_offers"].sort_values("offer_id").reset_index(drop=True)
    assert_frame_equal(original[["offer_id", "unit_cost"]], updated[["offer_id", "unit_cost"]])


def test_rare_types_and_invalid_prices_are_dropped(reservations: pd.DataFrame) -> None:
    bundle = build_tables(reservations, HotelOptions(min_room_bookings=2))
    assert bundle.tables["products"]["product_id"].tolist() == ["lisbon-a"]
    assert bundle.provenance["dropped_room_types"] == ["algarve-d"]
    invalid = pd.concat([reservations, reservations.iloc[[0]].assign(adr=-1.0)])
    result = build_tables(invalid, HotelOptions(min_room_bookings=1))
    assert result.provenance["excluded_reservations"]["nonpositive_or_missing_adr"] == 1
    assert result.tables["bookings"]["units"].sum() == 6


def test_late_cancellations_are_never_redated(reservations: pd.DataFrame) -> None:
    reservations.loc[2, "reservation_status_date"] = "2016-02-15"
    bundle = build_tables(reservations, HotelOptions(min_room_bookings=1))
    assert bundle.tables["cancellations"].empty
    assert bundle.provenance["late_cancellation_room_nights_omitted"] == 2
    reservations.loc[2, "reservation_status_date"] = "2017-09-10"
    bundle = build_tables(reservations, HotelOptions(min_room_bookings=1))
    assert bundle.tables["cancellations"].empty
    assert bundle.tables["bookings"]["units"].sum() == 6


def test_stay_and_observation_cutoffs(reservations: pd.DataFrame) -> None:
    options = replace(
        HotelOptions(min_room_bookings=1), history_start=pd.Timestamp("2016-02-01").date()
    )
    bundle = build_tables(reservations, options)
    assert bundle.tables["bookings"]["units"].sum() == 3
    assert bundle.provenance["outside_interval_room_nights"] == 3
    future = reservations.iloc[[0]].copy()
    future["arrival_date_year"] = 2018
    future["lead_time"] = 1
    result = build_tables(pd.concat([reservations, future]), HotelOptions(min_room_bookings=1))
    assert result.provenance["excluded_reservations"]["booked_after_as_of"] == 1


@pytest.mark.parametrize(
    ("column", "value", "message"),
    [
        ("lead_time", -1, "nonnegative"),
        ("lead_time", 1.5, "whole numbers"),
        ("is_canceled", 2, "only 0 or 1"),
        ("hotel", "Unknown", "Unknown"),
        ("arrival_date_month", "NotAMonth", "cannot|month"),
        ("reserved_room_type", "../room", "room code"),
    ],
)
def test_invalid_raw_values_fail(
    reservations: pd.DataFrame, column: str, value: object, message: str
) -> None:
    reservations[column] = reservations[column].astype(object)
    reservations.loc[0, column] = value
    with pytest.raises(ValueError, match=message):
        build_tables(reservations, HotelOptions(min_room_bookings=1))


def test_missing_columns_and_empty_selection(reservations: pd.DataFrame) -> None:
    with pytest.raises(ValueError, match="missing columns"):
        build_tables(reservations.drop(columns="adr"))
    with pytest.raises(ValueError, match="No reservations remain"):
        build_tables(reservations)


def test_prepare_validate_import_and_reproducibility(
    reservations: pd.DataFrame, tmp_path: Path
) -> None:
    future = reservations.iloc[[0]].copy()
    future["arrival_date_year"] = 2017
    future["arrival_date_month"] = "August"
    future["is_canceled"] = 1
    future["reservation_status_date"] = "2017-08-28"
    reservations = pd.concat([reservations, future], ignore_index=True)
    raw = tmp_path / "hotels.csv"
    reservations.to_csv(raw, index=False)
    options = HotelOptions(min_room_bookings=1)
    mapping = prepare(raw, tmp_path / "canonical", options)
    report = validate_mapping(mapping)
    assert report.valid, report.issues
    store = import_dataset(mapping, "sample-hotels", tmp_path / "store")
    assert store.manifest["dataset_type"] == "imported"
    assert store.table("bookings")["units"].sum() == 9
    assert store.table("cancellations")["units"].sum() == 2
    features = build_modeling_table(store).frame
    incomplete = features.loc[features["stay_week"].eq(pd.Timestamp("2017-08-28"))]
    assert not incomplete.empty
    assert not incomplete["is_train"].any()
    assert incomplete["target_unconstrained"].isna().all()
    assert store.table("searches").empty
    assert not (store.path / "hidden").exists()
    metadata = json.loads((mapping.parent / "provenance.json").read_text())
    assert metadata["parameters"]["eur_inr"] == 90.0
    assert metadata["raw_source"]["size_bytes"] == raw.stat().st_size
    assert set(metadata["synthetic_columns"]) == {
        "destinations",
        "suppliers",
        "products",
        "allotment_offers",
    }
    with pytest.raises(FileExistsError):
        prepare(raw, mapping.parent, options)
    other = prepare(raw, tmp_path / "second", options)
    for name in build_tables(reservations, options).tables:
        assert (mapping.parent / f"{name}.parquet").read_bytes() == (
            other.parent / f"{name}.parquet"
        ).read_bytes()


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("eur_inr", 0.0),
        ("min_room_bookings", 0),
        ("capacity_multiplier", 0.9),
        ("wholesale_margin", float("nan")),
        ("refund_share", 1.1),
    ],
)
def test_invalid_parameters(field: str, value: object) -> None:
    with pytest.raises(ValueError, match=r"positive finite|Require|finite|strictly"):
        HotelOptions(**{field: value})
