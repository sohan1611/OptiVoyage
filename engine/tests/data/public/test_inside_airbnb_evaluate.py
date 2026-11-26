import itertools
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from optivoyage.data.public.inside_airbnb import HORIZON, Calendar, Snapshot
from optivoyage.data.public.inside_airbnb_evaluate import (
    METHODS,
    _hotels_curve,
    forecast_snapshots,
    matched_pace,
    summarize_forecasts,
    summarize_pace,
)


def test_hotel_curve_counts_each_night_once_and_excludes_cancelled(tmp_path: Path) -> None:
    source = tmp_path / "hotels.csv"
    pd.DataFrame(
        {
            "arrival_date_year": [2026, 2026, 2026],
            "arrival_date_month": ["March", "March", "April"],
            "arrival_date_day_of_month": [31, 31, 5],
            "lead_time": [7, 90, 0],
            "stays_in_weekend_nights": [0, 5, 0],
            "stays_in_week_nights": [2, 0, 2],
            "is_canceled": [0, 1, 0],
        }
    ).to_csv(source, index=False)

    curve, info = _hotels_curve(source)

    assert info["realized_room_nights"] == 4
    assert curve[:, 0].tolist() == [1, 3, 0, 0]
    assert curve[0, 7:9].tolist() == [1, 0]
    assert curve[1, 7:10].tolist() == [1, 1, 0]


def test_pace_matches_same_listing_nights_and_preserves_reopenings() -> None:
    earlier = np.zeros((3, HORIZON), dtype=np.uint8)
    later = np.zeros((3, HORIZON), dtype=np.uint8)
    earlier[:, 91] = [2, 2, 1]
    later[:, 0] = [1, 2, 2]
    earlier[:, 92] = [2, 2, 1]
    later[1, 1] = 2
    calendars = [
        Calendar(Snapshot("Bangkok", date(2026, 3, 1)), np.array([1, 2, 3]), earlier, {}),
        Calendar(Snapshot("Bangkok", date(2026, 5, 31)), np.array([2, 3, 4]), later, {}),
    ]
    pairs = matched_pace(calendars)
    assert pairs[
        ["matched_listings", "earlier", "final", "became_unavailable", "reopened"]
    ].values.tolist() == [[2, 1, 1, 1, 1]]
    baseline = np.ones((4, HORIZON))
    baseline[1, 91] = 0.25
    result = summarize_pace(pairs, baseline, None)[0]
    assert result["quarter"] == 2
    assert result["inside_airbnb"] == 1.0
    assert result["still_unavailable_share"] == 0.0
    assert result["small_twin"] == 0.25


def _three_transitions() -> pd.DataFrame:
    snapshots = pd.date_range("2025-12-01", periods=4, freq="91D")
    rows = []
    for index, (earlier, later) in enumerate(itertools.pairwise(snapshots)):
        for offset in (2, 14, 35):
            for snapshot, unavailable in [(earlier, 20 + index), (later, 30 + index)]:
                rows.append(
                    {
                        "city": "Bangkok",
                        "snapshot_date": snapshot,
                        "stay_date": later + pd.Timedelta(days=offset),
                        "listings": 100,
                        "eligible_listings": 100,
                        "unavailable": unavailable,
                        "occupancy_proxy": unavailable / 100,
                    }
                )
    return pd.DataFrame(rows)


def test_forecasts_are_chronological_and_never_use_target_supply_or_outcomes() -> None:
    aggregates = _three_transitions()
    predictions = forecast_snapshots(aggregates)
    assert len(predictions) == 6
    assert predictions["snapshot_date_first"].nunique() == 2
    assert predictions["additive"].to_numpy() == pytest.approx([0.31] * 3 + [0.32] * 3)
    assert predictions["multiplicative"].iloc[0] == pytest.approx(0.315)

    target = aggregates["snapshot_date"].eq(aggregates["snapshot_date"].max())
    aggregates.loc[target, ["listings", "unavailable", "occupancy_proxy"]] = [200, 10, 0.05]
    modified = forecast_snapshots(aggregates)
    for method in METHODS:
        np.testing.assert_allclose(predictions[method], modified[method])
    assert summarize_forecasts(predictions)[0]["wape"] < summarize_forecasts(modified)[0]["wape"]


def test_metrics_use_absolute_net_change_and_preserve_signed_bias() -> None:
    rows = pd.DataFrame(
        {
            "city": ["Bangkok", "Bangkok"],
            "lead_bucket": ["84-111", "84-111"],
            "occupancy_proxy_first": [0.4, 0.2],
            "occupancy_proxy_last": [0.3, 0.3],
            **{key: [0.5, 0.2] for key in METHODS},
        }
    )
    result = summarize_forecasts(rows)[0]
    assert result["wape"] == pytest.approx(0.5)
    assert result["bias"] == pytest.approx(1 / 6)
    assert result["remaining_wape"] == pytest.approx(1.5)
    assert result["remaining_bias"] == pytest.approx(0.5)
