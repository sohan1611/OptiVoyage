import pandas as pd
import pandera.pandas as pa
import pytest

from optivoyage.contracts import CONTRACTS, check_references, validate

WEEKLY_TABLES = (
    "allotment_offers",
    "searches",
    "bookings",
    "cancellations",
    "rate_quotes",
    "fx_rates",
    "trend_index",
    "ground_truth_demand",
)


@pytest.mark.parametrize("name", CONTRACTS)
def test_valid_frames(name: str, valid_tables: dict[str, pd.DataFrame]) -> None:
    result = validate(name, valid_tables[name])
    assert len(result) == len(valid_tables[name])


@pytest.mark.parametrize(
    ("name", "column", "value"),
    [
        ("products", "capacity", -1),
        ("products", "base_rate", 0),
        ("products", "star_band", None),
        ("products", "room_type", None),
        ("products", "origin", "DEL"),
        ("products", "lot_size", 0),
        ("suppliers", "refund_share", 1.1),
        ("destinations", "lat", 91),
        ("destinations", "seasonality_profile", "unknown"),
        ("destinations", "destination_id", "Goa"),
        ("calendar_events", "scope_value", None),
        ("calendar_events", "intensity", 3.1),
        ("calendar_events", "end_date", pd.Timestamp("2020-01-01")),
        ("allotment_offers", "unit_cost", 0.0),
        ("allotment_offers", "block_size", 0),
        ("allotment_offers", "available_units", -1),
        ("searches", "sold_out_searches", 11),
        ("bookings", "units", -1),
        ("cancellations", "units", -1),
        ("rate_quotes", "market_rate", 0),
        ("fx_rates", "inr_per_unit", 0),
        ("trend_index", "index", -0.01),
        ("ground_truth_demand", "true_demand", -0.01),
    ],
)
def test_targeted_failures(
    name: str,
    column: str,
    value: object,
    valid_tables: dict[str, pd.DataFrame],
) -> None:
    invalid = valid_tables[name].copy()
    invalid.loc[0, column] = value
    with pytest.raises(pa.errors.SchemaErrors):
        validate(name, invalid)


@pytest.mark.parametrize("name", CONTRACTS)
def test_duplicate_keys(name: str, valid_tables: dict[str, pd.DataFrame]) -> None:
    invalid = pd.concat([valid_tables[name], valid_tables[name].iloc[[0]]], ignore_index=True)
    # Allotment uniqueness is checked even with a distinct offer_id.
    if name == "allotment_offers":
        invalid.loc[invalid.index[-1], "offer_id"] = "offer-2"
    with pytest.raises(pa.errors.SchemaErrors):
        validate(name, invalid)


@pytest.mark.parametrize("name", WEEKLY_TABLES)
@pytest.mark.parametrize("offset", [pd.Timedelta(days=1), pd.Timedelta(hours=1)])
def test_week_values_are_midnight_mondays(
    name: str,
    offset: pd.Timedelta,
    valid_tables: dict[str, pd.DataFrame],
) -> None:
    original = valid_tables[name]
    week_columns = [c for c in original.columns if c == "week" or c.endswith("_week")]
    for column in week_columns:
        invalid = original.copy()
        invalid.loc[0, column] += offset
        with pytest.raises(pa.errors.SchemaErrors):
            validate(name, invalid)


@pytest.mark.parametrize(
    ("name", "column"),
    [
        ("allotment_offers", "offer_week"),
        ("searches", "search_week"),
        ("bookings", "booking_week"),
        ("cancellations", "cancel_week"),
        ("rate_quotes", "quote_week"),
    ],
)
def test_activity_must_precede_travel(
    name: str,
    column: str,
    valid_tables: dict[str, pd.DataFrame],
) -> None:
    invalid = valid_tables[name].copy()
    invalid.loc[0, column] = pd.Timestamp("2026-11-30")
    with pytest.raises(pa.errors.SchemaErrors):
        validate(name, invalid)


@pytest.mark.parametrize("name", CONTRACTS)
def test_strict_columns(name: str, valid_tables: dict[str, pd.DataFrame]) -> None:
    invalid = valid_tables[name].assign(unexpected=1)
    with pytest.raises(pa.errors.SchemaErrors):
        validate(name, invalid)


def test_flight_requires_origin_and_no_stars(valid_tables: dict[str, pd.DataFrame]) -> None:
    flights = valid_tables["products"].query("kind == 'flight_block'").reset_index(drop=True)
    for column, value in (("origin", None), ("star_band", 4), ("room_type", "standard")):
        invalid = flights.copy()
        invalid.loc[0, column] = value
        with pytest.raises(pa.errors.SchemaErrors):
            validate("products", invalid)


def test_lazy_failures_and_coercion(valid_tables: dict[str, pd.DataFrame]) -> None:
    invalid = valid_tables["products"].copy()
    invalid.loc[0, "capacity"] = -1
    invalid.loc[1, "base_rate"] = -1.0
    with pytest.raises(pa.errors.SchemaErrors) as exc:
        validate("products", invalid)
    assert {"capacity", "base_rate"} <= set(exc.value.failure_cases["column"])

    coercible = valid_tables["bookings"].astype(str)
    coerced = validate("bookings", coercible)
    assert str(coerced["units"].dtype) == "int64"
    assert str(coerced["avg_price"].dtype) == "float64"
    assert str(coerced["booking_week"].dtype) == "datetime64[ns]"


def test_references(valid_tables: dict[str, pd.DataFrame]) -> None:
    assert check_references(valid_tables) == []
    for table, column, bad_id in (
        ("products", "destination_id", "unknown-destination"),
        ("products", "supplier_id", "unknown-supplier"),
        ("trend_index", "destination_id", "unknown-destination"),
        ("allotment_offers", "product_id", "unknown-product"),
        ("searches", "product_id", "unknown-product"),
        ("bookings", "product_id", "unknown-product"),
        ("cancellations", "product_id", "unknown-product"),
        ("rate_quotes", "product_id", "unknown-product"),
        ("ground_truth_demand", "product_id", "unknown-product"),
    ):
        invalid = {name: frame.copy() for name, frame in valid_tables.items()}
        invalid[table].loc[0, column] = bad_id
        errors = check_references(invalid)
        assert any(f"{table}.{column}" in error and bad_id in error for error in errors)


def test_missing_reference_tables_and_unknown_contract(
    valid_tables: dict[str, pd.DataFrame],
) -> None:
    errors = check_references({"bookings": valid_tables["bookings"]})
    assert any("products.product_id" in error for error in errors)
    assert check_references({}) == []
    with pytest.raises(ValueError, match="Unknown contract"):
        validate("missing", pd.DataFrame())
