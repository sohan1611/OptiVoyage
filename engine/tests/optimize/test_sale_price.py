"""Historical retail calibration respects cohort completion and quote visibility."""

from pathlib import Path

import pandas as pd
import pytest

from optivoyage.config import load_preset
from optivoyage.data.store import DatasetStore
from optivoyage.optimize.sale_price import calibrate_sale_prices, fit_sale_price_calibration

DECISION = pd.Timestamp("2026-11-16")


@pytest.fixture
def history(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> tuple[DatasetStore, dict[str, pd.DataFrame]]:
    config = load_preset("tiny").model_copy(update={"as_of": DECISION.date()})
    tables = {
        "products": pd.DataFrame({"product_id": ["p"], "kind": ["hotel_room"]}),
        "bookings": pd.DataFrame(
            {
                "product_id": ["p"] * 5,
                "stay_week": pd.to_datetime(["2026-10-19"] * 4 + ["2026-11-30"]),
                "booking_week": pd.to_datetime(
                    ["2026-09-28", "2026-10-05", "2026-10-12", "2026-11-16", "2026-11-02"]
                ),
                "units": [7, 2, 8, 10_000, 10_000],
                "avg_price": [900.0, 180.0, 105.0, 10_000.0, 10_000.0],
            }
        ),
        "rate_quotes": pd.DataFrame(
            {
                "product_id": ["p"] * 5,
                "stay_week": pd.to_datetime(["2026-10-19"] * 4 + ["2026-11-30"]),
                "quote_week": pd.to_datetime(
                    ["2026-09-28", "2026-10-05", "2026-10-12", "2026-11-16", "2026-11-09"]
                ),
                "market_rate": [100.0, 200.0, 300.0, 10_000.0, 10_000.0],
            }
        ),
    }

    def table(self: DatasetStore, name: str) -> pd.DataFrame:
        return tables[name]

    monkeypatch.setattr(DatasetStore, "table", table)
    return DatasetStore(tmp_path, {}, config), tables


def test_paid_prices_use_units_and_the_correct_cutoff(
    history: tuple[DatasetStore, dict[str, pd.DataFrame]],
) -> None:
    store, _ = history
    strict = fit_sale_price_calibration(store, DECISION, (2,), markup_on_market=1.0)
    inclusive = fit_sale_price_calibration(
        store, DECISION, (2,), markup_on_market=1.0, include_decision_week=True
    )
    # Strict history uses the 100 quote and pays (2 * 180 + 8 * 105) / 10.
    pool = (24 + 1.2) / 25
    assert strict.factor("p", "hotel_room", 2) == pytest.approx((24 * pool + 1.2) / 25)
    assert strict.factor("unseen", "hotel_room", 2) == pytest.approx(pool)
    assert strict.factor("unseen", "flight_block", 2) == 1
    assert strict.factor("p", "hotel_room", 3) == 1
    # Live history admits the 200 quote, then measures only the bookings after that week.
    ratio = 105 / 200
    assert inclusive.factor("p", "hotel_room", 2) == pytest.approx(
        (24 * (24 + ratio) / 25 + ratio) / 25
    )


def test_later_pricing_and_incomplete_stays_cannot_change_calibration(
    history: tuple[DatasetStore, dict[str, pd.DataFrame]],
) -> None:
    store, tables = history
    expected = fit_sale_price_calibration(store, DECISION, (2,), markup_on_market=1.06)
    for name, event, price in (
        ("bookings", "booking_week", "avg_price"),
        ("rate_quotes", "quote_week", "market_rate"),
    ):
        records = tables[name]
        excluded = records[event].ge(DECISION) | records["stay_week"].ge(DECISION)
        records.loc[excluded, price] *= 1000
    assert fit_sale_price_calibration(store, DECISION, (2,), markup_on_market=1.06) == expected
    assert not store.allow_hidden


def test_application_preserves_costs_salvage_and_market_reference(
    history: tuple[DatasetStore, dict[str, pd.DataFrame]],
) -> None:
    store, _ = history
    items = pd.DataFrame(
        {
            "product_id": ["p"],
            "kind": ["hotel_room"],
            "travel_week": pd.to_datetime(["2026-11-30"]),
            "selling_price": [106.0],
            "market_rate": [100.0],
            "unit_cost": [93.0],
            "salvage_value": [40.0],
        }
    )
    changed = calibrate_sale_prices(store, items, markup_on_market=1.06)
    assert changed.loc[0, "selling_price"] > items.loc[0, "selling_price"]
    pd.testing.assert_frame_equal(
        changed.drop(columns="selling_price"), items.drop(columns="selling_price")
    )
