"""Observed offer selection, pricing and recovery arithmetic."""

from dataclasses import replace
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from optivoyage.data.store import DatasetStore, write_dataset
from optivoyage.optimize.economics import build_economics, open_offers
from optivoyage.twin.simulator import TwinOutput


def test_open_offers_includes_the_decision_monday() -> None:
    offers = pd.DataFrame({"buy_by": pd.to_datetime(["2026-11-22", "2026-11-23", "2026-11-30"])})

    pd.testing.assert_frame_equal(open_offers(offers, date(2026, 11, 25)), offers.iloc[1:])


def test_observed_economics(tmp_path: Path, tiny_twin: TwinOutput) -> None:
    product = tiny_twin.catalog.products.iloc[0]["product_id"]
    stay = pd.Timestamp("2026-12-07")
    observed = {name: frame.iloc[:0].copy() for name, frame in tiny_twin.observed.items()}
    observed["allotment_offers"] = pd.DataFrame(
        [
            {
                "offer_id": f"o{i}",
                "product_id": product,
                "travel_week": stay,
                "offer_week": pd.Timestamp(week),
                "unit_cost": cost,
                "block_size": 2,
                "min_units": 5,
                "available_units": 20,
                "release_days": 7,
                "refund_share": 0.75,
            }
            for i, (week, cost) in enumerate(
                [("2026-11-02", 80.0), ("2026-11-16", 100.0), ("2026-11-23", 1.0)]
            )
        ]
    )
    observed["rate_quotes"] = pd.DataFrame(
        [
            {
                "product_id": product,
                "stay_week": stay,
                "quote_week": pd.Timestamp(week),
                "market_rate": rate,
            }
            for week, rate in [("2026-11-02", 110.0), ("2026-11-16", 120.0), ("2026-11-23", 9999.0)]
        ]
    )
    write_dataset(replace(tiny_twin, observed=observed), tmp_path)
    row = build_economics(DatasetStore.open(tmp_path, "tiny")).iloc[0]
    assert row["offer_id"] == "o1"
    assert row["selling_price"] == pytest.approx(120 * 1.06)
    assert row["salvage_value"] == pytest.approx(0.85 * 75)
    assert row["min_units"] == 5
    assert row["buy_by"] == pd.Timestamp("2026-11-23")
