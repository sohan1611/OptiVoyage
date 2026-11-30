"""Supplier summaries select only quotes visible at the decision week."""

from pathlib import Path

import pandas as pd
import pytest

from optivoyage.data.store import DatasetStore
from optivoyage.domain.time import week_start
from optivoyage.opportunity.suppliers import supplier_scorecards
from optivoyage.twin.simulator import TwinOutput


def test_scorecard_open_offers_include_unpriced_supply(
    tiny_twin: TwinOutput,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = DatasetStore(tmp_path, {}, tiny_twin.config)
    product = tiny_twin.catalog.products.iloc[[0]]
    row = product.iloc[0]
    supplier = tiny_twin.catalog.suppliers.loc[
        tiny_twin.catalog.suppliers["supplier_id"] == row["supplier_id"]
    ]
    decision = week_start(store.config.as_of)
    week = pd.Timedelta(weeks=1)
    travel = decision + 4 * week
    offers = pd.DataFrame(
        [
            {
                "offer_id": "open-quoted",
                "offer_week": decision,
                "travel_week": travel,
                "unit_cost": 80.0,
                "available_units": 12,
            },
            {
                "offer_id": "open-unquoted",
                "offer_week": decision - week,
                "travel_week": travel + week,
                "unit_cost": 60.0,
                "available_units": 22,
            },
            {
                "offer_id": "expired",
                "offer_week": decision - 2 * week,
                "travel_week": travel + 2 * week,
                "unit_cost": 1.0,
                "available_units": 100,
            },
            {
                "offer_id": "future",
                "offer_week": decision + week,
                "travel_week": travel,
                "unit_cost": 1.0,
                "available_units": 100,
            },
        ]
    ).assign(
        product_id=row["product_id"], block_size=5, min_units=10, release_days=7, refund_share=0.5
    )
    quotes = pd.DataFrame(
        [
            {"quote_week": decision, "market_rate": 100.0},
            {"quote_week": decision + week, "market_rate": 1_000.0},
        ]
    ).assign(product_id=row["product_id"], stay_week=travel)
    tables = {"allotment_offers": offers, "rate_quotes": quotes}
    monkeypatch.setattr(DatasetStore, "table", lambda self, name: tables[name])
    (score,) = supplier_scorecards(store, supplier, product)
    assert score["open_offer_count"] == 2
    assert score["available_units"] == {row["kind"]: 34}
    assert score["median_discount"] == pytest.approx(0.2)
    assert score["typical_offer_lead_weeks"] == 5
    assert score["offer_expiry_range"] == {"min": decision.date(), "max": (decision + week).date()}
    assert score["lot_size_range"] == {"min": 5, "max": 5}
    assert score["minimum_order_range"] == {"min": 10, "max": 10}
    assert score["observed_fill_rate"] is None
    assert score["reliability_reason"]
