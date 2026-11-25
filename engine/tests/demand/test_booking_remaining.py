"""Net-arrival labels and strictly historical reservation-only decision features."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from optivoyage.data.store import DatasetStore, write_dataset
from optivoyage.demand.booking_remaining import (
    _DecisionHistory,
    apply_booking_remaining,
    arrival_scale,
    booking_remaining_forecast,
    net_arrival_targets,
)
from optivoyage.twin.simulator import EVENT_WEEKS, TwinOutput


def test_scale_is_positive_and_uses_visible_counts_only() -> None:
    rows = pd.DataFrame(
        {
            "pace_on_hand": [100.0, 0.0, -1.0],
            "hist_trailing_8w_mean": [50.0, np.nan, 0.0],
            "target_unconstrained": [999.0, 5.0, 12.0],
        }
    )
    np.testing.assert_array_equal(arrival_scale(rows), [150.0, 1.0, 1.0])
    np.testing.assert_array_equal(
        arrival_scale(rows.assign(target_unconstrained=0)), arrival_scale(rows)
    )


def test_net_labels_match_inclusive_post_decision_truth_and_cancel_old_reservations() -> None:
    stay = pd.Timestamp("2026-06-01")
    decision = stay - pd.Timedelta(weeks=8)
    bookings = pd.DataFrame(
        {
            "product_id": ["a", "a", "a", "b"],
            "stay_week": [stay] * 4,
            "booking_week": [
                decision - pd.Timedelta(weeks=1),
                decision,
                decision + pd.Timedelta(weeks=1),
                decision,
            ],
            "units": [100, 20, 30, 8],
        }
    )
    cancels = pd.DataFrame(
        {
            "product_id": ["a", "a", "b"],
            "stay_week": [stay] * 3,
            "cancel_week": [decision - pd.Timedelta(weeks=1), decision, decision],
            "units": [5, 35, 20],
        }
    )
    rows = pd.DataFrame(
        {
            "product_id": ["b", "a", "a", "absent"],
            "stay_week": [stay] * 4,
            "decision_week": [decision, decision, decision + pd.Timedelta(weeks=1), decision],
        },
        index=[4, 1, 8, 9],
    )
    np.testing.assert_array_equal(net_arrival_targets(rows, bookings, cancels), [0, 15, 30, 0])
    np.testing.assert_array_equal(
        net_arrival_targets(rows, bookings, cancels, inclusive=False), [0, 30, 0, 0]
    )
    np.testing.assert_array_equal(net_arrival_targets(rows, bookings.iloc[:0], cancels.iloc[:0]), 0)


@pytest.fixture
def transaction_store(tmp_path: Path, tiny_twin: TwinOutput) -> DatasetStore:
    write_dataset(tiny_twin, tmp_path)
    return DatasetStore.open(tmp_path, "tiny")


def test_weekly_feature_visibility_excludes_its_own_decision_bucket(
    transaction_store: DatasetStore,
) -> None:
    decision = pd.Timestamp("2026-03-09")
    view = _DecisionHistory(
        transaction_store.path,
        transaction_store.manifest,
        transaction_store.config.model_copy(update={"as_of": decision.date()}),
    )
    for name, event in EVENT_WEEKS.items():
        original = transaction_store.table(name)
        expected = original.loc[original[event] < decision].copy()
        expected[event] += pd.Timedelta(weeks=1)
        assert_frame_equal(view.table(name), expected)
        live = _DecisionHistory(
            transaction_store.path,
            transaction_store.manifest,
            transaction_store.config.model_copy(update={"as_of": decision.date()}),
            include_current_week=True,
        )
        assert_frame_equal(live.table(name), original.loc[original[event] <= decision])


def test_net_model_cannot_read_post_decision_outcomes(transaction_store: DatasetStore) -> None:
    decision = pd.Timestamp("2026-03-09")
    first = booking_remaining_forecast(
        transaction_store, decision=decision, leads=(4, 8, 12), seed=7
    )
    for name in ("bookings", "cancellations", "rate_quotes"):
        frame = transaction_store.table(name)
        late = frame[EVENT_WEEKS[name]] >= decision
        for column in ("units", "avg_price", "market_rate"):
            if column in frame:
                frame.loc[late, column] *= 10
        frame.to_parquet(transaction_store.path / "observed" / f"{name}.parquet", index=False)
    second = booking_remaining_forecast(
        transaction_store, decision=decision, leads=(4, 8, 12), seed=7
    )
    assert_frame_equal(first, second)
    assert first["sales_retention"].eq(1).all()
    assert first["remaining_method"].eq("direct_net_arrivals").all()


def test_search_supported_path_keeps_existing_reconstruction(
    transaction_store: DatasetStore,
) -> None:
    items = pd.DataFrame({"untouched": [1]})
    assert (
        apply_booking_remaining(
            transaction_store, items, decision=pd.Timestamp("2026-03-09"), seed=7
        )
        is items
    )
