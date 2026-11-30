"""Opportunity economics, strict diversity screening and cached planning integration."""

from collections import Counter
from dataclasses import replace
from math import ceil

import numpy as np
import pandas as pd
import pytest
from numpy.typing import ArrayLike

from optivoyage.data.store import DatasetStore, write_dataset
from optivoyage.demand.baseline import QUANTILE_COLUMNS
from optivoyage.domain.time import week_start
from optivoyage.opportunity import score_items, screen
from optivoyage.pipeline.planning import PlanningContext
from optivoyage.twin.simulator import TwinOutput


@pytest.fixture
def items() -> pd.DataFrame:
    frame = pd.DataFrame(
        {
            "item_id": ["a", "b"],
            "product_id": ["p1", "p2"],
            "product_name": ["Room 1", "Room 2"],
            "kind": ["hotel_room"] * 2,
            "destination_id": ["goa"] * 2,
            "destination_name": ["Goa"] * 2,
            "travel_week": pd.to_datetime(["2026-12-07"] * 2),
            "unit_cost": [100.0] * 2,
            "selling_price": [150.0] * 2,
            "salvage_value": [50.0] * 2,
            "market_rate": [140.0] * 2,
            "lot_size": [10] * 2,
            "min_units": [20] * 2,
            "available_units": [100] * 2,
            "hist_same_week_last_year": [30.0] * 2,
            "sold_out_last_year": [False] * 2,
            "cal_event_intensity": [0.5] * 2,
            "refund_share": [0.5] * 2,
        }
    )
    frame[QUANTILE_COLUMNS] = np.array([[10, 20, 30, 40, 50, 60, 70]] * 2)
    return frame


def test_margin_and_score_formula(items: pd.DataFrame) -> None:
    # Both economic fractiles floor to the same lot, isolating margin.
    items.loc[1, "selling_price"] = 155.0
    low, high = score_items(items)
    assert high.sell_through_probability == low.sell_through_probability
    assert high.score > low.score
    for item in (low, high):
        assert item.demand_gap == 40
        assert item.rate_discount == pytest.approx(1 - 100 / 140)
        assert item.score == pytest.approx(
            item.demand_gap * item.margin * item.sell_through_probability
        )
        factors = item.score_components
        assert (
            item.score
            == factors.demand_gap * factors.unit_margin * factors.sell_through_probability
        )
        assert (item.demand_p10, item.demand_p90, item.available_units) == (20, 60, 100)
        assert (
            item.supplier_id
            is item.supplier_name
            is item.offer_id
            is item.buy_by
            is item.lead_weeks
            is None
        )


def test_sellthrough_and_zero_gap(items: pd.DataFrame) -> None:
    # Both optima fall below the minimum; only the lower-tail probability changes.
    items.loc[:, "min_units"] = 50
    items.loc[1, "q75"] = 60
    low, high = score_items(items)
    assert high.demand_gap == low.demand_gap
    assert high.margin == low.margin
    assert high.sell_through_probability > low.sell_through_probability
    assert high.score > low.score
    assert low.sell_through_probability == pytest.approx(0.25)
    assert high.sell_through_probability == pytest.approx(0.375)
    assert all(item.score == 0 for item in score_items(items, secured_units=40))
    assert [item.demand_gap for item in score_items(items, secured_units=[10, 100])] == [30, 0]
    items.loc[:, "available_units"] = 0
    assert all(item.score == 0 for item in score_items(items))


def test_lot_rounding_and_point_mass(items: pd.DataFrame) -> None:
    items.loc[:, "min_units"] = 21
    items.loc[:, "selling_price"] = 110
    records = score_items(items)
    # Zero reference uses the first feasible order (30 units), not zero or 21.
    assert records[0].sell_through_probability == pytest.approx(0.75)
    items.loc[:, QUANTILE_COLUMNS] = 30
    assert all(item.sell_through_probability == 1 for item in score_items(items))
    assert score_items(items.iloc[:0]) == ()


def test_gap_caps_after_secured_units(items: pd.DataFrame) -> None:
    items.loc[:, "available_units"] = 25
    assert score_items(items, secured_units=10)[0].demand_gap == 25
    items.loc[:, QUANTILE_COLUMNS] = 0
    assert all(item.score == 0 for item in score_items(items))


@pytest.mark.parametrize("secured", [-1, np.nan, [0], [[0, 0]]])
def test_invalid_secured_units(items: pd.DataFrame, secured: ArrayLike) -> None:
    with pytest.raises(ValueError, match="secured_units"):
        score_items(items, secured_units=secured)


def test_screening(items: pd.DataFrame) -> None:
    base = score_items(items)[0]
    candidates = [
        replace(base, item_id=f"{d}-{i}", destination_id=str(d), score=float(100 - 10 * d - i))
        for d in range(10)
        for i in range(5)
    ]
    selected = screen(candidates, k=20, max_destination_share=0.15)
    by_id = {item.item_id: item for item in candidates}
    assert len(selected) == 20
    assert max(Counter(by_id[key].destination_id for key in selected).values()) <= ceil(0.15 * 20)
    assert selected == screen(reversed(candidates), k=20)
    assert selected[:3] == ["0-0", "0-1", "0-2"]
    assert "0-3" not in selected
    assert [by_id[key].score for key in selected] == sorted(
        [by_id[key].score for key in selected], reverse=True
    )
    assert len(screen(candidates, k=100)) == len(candidates)
    tied = [replace(base, item_id=key) for key in ["c", "a", "b"]]
    assert screen(tied, k=3, max_destination_share=1) == ["a", "b", "c"]
    assert len(screen(tied, k=3)) == 1  # Insufficient diversity cannot fill a strict cap.
    assert screen(candidates, k=0) == screen([], k=10) == []
    with pytest.raises(ValueError, match="k"):
        screen(candidates, k=-1)
    with pytest.raises(ValueError, match="share"):
        screen(candidates, max_destination_share=0)


@pytest.fixture(scope="module")
def context(tmp_path_factory: pytest.TempPathFactory, tiny_twin: TwinOutput) -> PlanningContext:
    root = tmp_path_factory.mktemp("opportunities")
    write_dataset(tiny_twin, root)
    return PlanningContext.build(DatasetStore.open(root, "tiny"), forecaster="baseline")


def test_filters_and_pagination(context: PlanningContext) -> None:
    full = context.opportunities(limit=len(context.items))
    assert full.total == len(full.items) == len(context.items) > 0
    assert full.items == tuple(sorted(full.items, key=lambda item: (-item.score, item.item_id)))
    sample = full.items[0]
    for destination, kind in (
        (sample.destination_id, None),
        (None, sample.kind),
        (sample.destination_id, sample.kind),
    ):
        expected = tuple(
            item
            for item in full.items
            if (destination is None or item.destination_id == destination)
            and (kind is None or item.kind == kind)
        )
        page = context.opportunities(destination, kind, limit=3, offset=2)
        assert page.items == expected[2:5]
        assert page.total == len(expected)
        assert page.limit == 3
        assert page.offset == 2
    assert context.opportunities(destination_id="missing").total == 0
    assert context.opportunities(kind="missing").items == ()
    assert context.opportunities(offset=full.total).items == ()
    assert context.opportunities(limit=0).total == full.total
    assert context.opportunities(limit=0).items == ()
    with pytest.raises(ValueError, match="nonnegative"):
        context.opportunities(offset=-1)
    with pytest.raises(ValueError, match="nonnegative"):
        context.opportunities(limit=-1)


def test_real_candidates_and_reasons(context: PlanningContext) -> None:
    page = context.opportunities(limit=len(context.items))
    offers = context.store.table("allotment_offers").set_index("offer_id")
    products = context.products.set_index("product_id")
    as_of = week_start(context.store.config.as_of)
    valid = {
        "DEMAND_SURGE",
        "SELLOUT_HISTORY",
        "RATE_BELOW_CURVE",
        "EVENT",
        "SAFE_SALVAGE",
        "HIGH_MARGIN",
    }
    candidates = context.items.set_index("item_id")
    for item in page.items:
        candidate = candidates.loc[item.item_id]
        offer = offers.loc[candidate["offer_id"]]
        assert item.product_id in products.index
        assert offer["product_id"] == item.product_id
        assert offer["offer_week"] <= as_of < offer["travel_week"]
        assert offer["travel_week"].date() == item.travel_week
        assert item.offer_id == offer.name
        assert item.supplier_id == candidate["supplier_id"]
        assert item.supplier_name == candidate["supplier_name"]
        assert item.available_units == offer["available_units"]
        assert item.buy_by == candidate["buy_by"].date()
        assert item.lead_weeks == (offer["travel_week"] - offer["offer_week"]).days // 7
        assert 0 <= item.sell_through_probability <= 1
        assert all(reason.code in valid for reason in item.reasons)
    assert tuple(item.reasons for item in score_items(context.items)) == context.reasons
