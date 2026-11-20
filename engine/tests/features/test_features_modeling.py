"""Hand-checked observed features and destructive future-observation leakage tests."""

import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from optivoyage.data import DatasetStore, write_dataset
from optivoyage.domain.time import week_start
from optivoyage.features import build_modeling_table, write_features
from optivoyage.twin.simulator import EVENT_WEEKS, TwinOutput


def test_features_shape_and_export(tmp_path: Path, tiny_twin: TwinOutput) -> None:
    write_dataset(tiny_twin, tmp_path)
    store = DatasetStore.open(tmp_path, "tiny")
    table = build_modeling_table(store)
    frame = table.frame
    assert not frame.duplicated(["product_id", "stay_week", "decision_lead"]).any()
    assert (frame["decision_week"] <= week_start(store.config.as_of)).all()
    assert frame.loc[~frame["is_train"], list(table.target_columns)].isna().all().all()
    assert frame.loc[frame["is_train"], list(table.target_columns)].notna().all().all()
    assert (~frame["is_train"]).any()
    assert all(str(frame[c].dtype) == "category" for c in table.categorical_columns)
    assert all(
        not any(
            word in c
            for word in ("seasonality", "utilization", "conv_ref", "availability", "shock")
        )
        for c in table.feature_columns
    )
    assert set(table.feature_columns).isdisjoint(table.target_columns)
    train = build_modeling_table(store, include_future=False)
    assert train.frame["is_train"].all()
    assert len(train.frame) == int(frame["is_train"].sum())
    path = write_features(table, store.path)
    assert_frame_equal(pd.read_parquet(path), frame)
    assert json.loads((path.parent / "spec.json").read_text())["feature_columns"] == list(
        table.feature_columns
    )
    with pytest.raises(ValueError, match="distinct positive"):
        build_modeling_table(store, decision_leads=(4, 4))


def test_features_point_in_time(tmp_path: Path, tiny_twin: TwinOutput) -> None:
    write_dataset(tiny_twin, tmp_path)
    store = DatasetStore.open(tmp_path, "tiny")
    table = build_modeling_table(store)
    # Include first-year, later historical and prediction decisions, on multiple leads.
    decisions = [
        pd.Timestamp("2025-03-03"),
        pd.Timestamp("2026-06-01"),
        week_start(store.config.as_of),
    ]
    for number, decision in enumerate(decisions):
        observed = {
            name: frame.loc[frame[EVENT_WEEKS[name]] <= decision].copy()
            for name, frame in tiny_twin.observed.items()
        }
        altered = replace(tiny_twin, observed=observed)
        root = tmp_path / str(number)
        write_dataset(altered, root)
        rebuilt = build_modeling_table(DatasetStore.open(root, "tiny"))
        mask = table.frame["decision_week"] == decision
        columns = list(table.feature_columns)
        assert mask.any()
        assert_frame_equal(table.frame.loc[mask, columns], rebuilt.frame.loc[mask, columns])


def test_features_hand_checked(tmp_path: Path, tiny_twin: TwinOutput) -> None:
    product = tiny_twin.catalog.products.iloc[0]["product_id"]
    stay = pd.Timestamp("2026-09-07")
    decision = stay - pd.Timedelta(weeks=4)
    ly = stay - pd.Timedelta(weeks=52)
    # Sparse event rows: zeros for missing completed stay weeks, no hidden involvement.
    observed = {name: frame.iloc[:0].copy() for name, frame in tiny_twin.observed.items()}
    booking_rows = [
        (stay, decision - pd.Timedelta(weeks=3), 10),
        (stay, decision, 5),
        (stay, decision + pd.Timedelta(weeks=1), 99),
        (ly, ly - pd.Timedelta(weeks=4), 6),
        (ly, ly, 2),
    ]
    booking_rows += [
        (decision - pd.Timedelta(weeks=k), decision - pd.Timedelta(weeks=k), k * 2)
        for k in range(1, 13)
    ]
    observed["bookings"] = pd.DataFrame(
        [
            {
                "product_id": product,
                "stay_week": s,
                "booking_week": b,
                "units": n,
                "avg_price": 3000.0,
            }
            for s, b, n in booking_rows
        ]
    )
    observed["cancellations"] = pd.DataFrame(
        [
            {
                "product_id": product,
                "stay_week": stay,
                "cancel_week": decision,
                "units": 3,
            }
        ]
    )
    observed["searches"] = pd.DataFrame(
        [
            {
                "product_id": product,
                "stay_week": stay,
                "search_week": decision,
                "searches": 100,
                "sold_out_searches": 4,
            },
            {
                "product_id": product,
                "stay_week": stay,
                "search_week": stay,
                "searches": 900,
                "sold_out_searches": 0,
            },
        ]
    )
    write_dataset(replace(tiny_twin, observed=observed), tmp_path)
    table = build_modeling_table(DatasetStore.open(tmp_path, "tiny"))
    row = table.frame.loc[
        (table.frame["product_id"] == product)
        & (table.frame["stay_week"] == stay)
        & (table.frame["decision_lead"] == 4)
    ].iloc[0]
    assert row["pace_on_hand"] == 12
    assert row["pace_bookings_last_2w"] == 5
    assert row["intent_searches_to_date"] == 100
    assert row["intent_look_to_book"] == 0.15
    assert row["intent_sold_out_searches_to_date"] == 4
    assert row["hist_same_week_last_year"] == 8
    assert row["hist_same_lead_last_year"] == 6
    assert row["pace_on_hand_ratio_last_year"] == 2
    for window in (4, 8, 12):
        assert row[f"hist_trailing_{window}w_mean"] == np.mean(np.arange(1, window + 1) * 2)
    assert row["final_bookings"] == 114
    assert row["final_net_bookings"] == 111
    assert row["final_searches"] == 1000
    first_year = table.frame.loc[table.frame["stay_week"] < pd.Timestamp("2026-01-05")]
    assert first_year["hist_same_week_last_year"].isna().all()
