"""Observed-only pickup calibration, point-in-time windows and unit accounting."""

from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from optivoyage.config import load_preset
from optivoyage.data.store import DatasetStore
from optivoyage.demand.remaining import (
    PickupProfile,
    _past_mean,
    estimate_remaining,
    fit_pickup_profiles,
    net_on_books,
    pickup_estimate,
)
from optivoyage.domain.time import week_start


def test_pickup_blend_weights_and_zero_cases() -> None:
    np.testing.assert_allclose(
        pickup_estimate([100, 100, 100], [50, 0, 100], [0.5, 0.5, 1]), [50, 50, 0]
    )
    assert pickup_estimate(100, 0, 0) == 100
    # At a late lead with substantial on-books, pickup dominates total-forecast error.
    assert abs(float(pickup_estimate(200, 90, 0.9)) - 10) < 2


@pytest.mark.parametrize(("total", "booked", "share"), [(-1, 1, 0.5), (1, -1, 0.5), (1, 1, np.nan)])
def test_invalid_pickup_inputs(total: float, booked: float, share: float) -> None:
    with pytest.raises(ValueError, match="finite and nonnegative"):
        pickup_estimate(total, booked, share)


class ObservedStore(DatasetStore):
    def table(self, name: str) -> pd.DataFrame:
        return self.manifest[name].copy()  # type: ignore[union-attr]

    def hidden(self, name: str) -> pd.DataFrame:
        raise AssertionError("Pickup calibration must use observed history only")


@pytest.fixture
def observed_store() -> ObservedStore:
    config = load_preset("tiny")
    stays = pd.date_range(
        end=pd.Timestamp(config.as_of) - pd.Timedelta(weeks=2), periods=100, freq="W-MON"
    )
    bookings = pd.DataFrame(
        {
            "product_id": ["p"] * 200,
            "stay_week": np.repeat(stays, 2),
            "booking_week": np.column_stack([stays - pd.Timedelta(weeks=1), stays]).ravel(),
            "units": [50] * 200,
        }
    )
    cancellations = pd.DataFrame(
        {
            "product_id": ["p"] * 100,
            "stay_week": stays,
            "cancel_week": stays,
            "units": [20] * 100,
        }
    )
    products = pd.DataFrame({"product_id": ["p"], "destination_id": ["d"], "kind": ["hotel_room"]})
    searches = bookings.rename(columns={"booking_week": "search_week"}).drop(columns="units")
    searches["searches"], searches["sold_out_searches"] = 1_000, 0
    return ObservedStore(
        Path("."),
        {
            "bookings": bookings,
            "cancellations": cancellations,
            "products": products,
            "searches": searches,
        },
        config,
    )


def test_empirical_calibration_recovers_net_arrivals(observed_store: ObservedStore) -> None:
    profile = fit_pickup_profiles(observed_store, max_lead=3)["p"]
    assert profile.fractions[1][1] == pytest.approx(50 / 80)
    assert profile.samples[1] > 32
    assert profile.sales_retention[1] == pytest.approx(0.8)
    assert profile.sales_retention[2] == pytest.approx(0.8)
    np.testing.assert_allclose(
        profile.quantiles([1, 2, 0], [100] * 3, [50, 0, 80]), [[30] * 7, [80] * 7, [0] * 7]
    )
    assert profile.forecast_total(1, 50, profile.remaining(1, 100, 50)) == pytest.approx(100)
    assert profile.remaining(1, 100, 50) == pytest.approx(profile.quantiles(1, 100, 50)[0, 3])
    assert PickupProfile.from_dict(profile.to_dict()) == profile


def test_only_completed_observed_stays_calibrate(observed_store: ObservedStore) -> None:
    original = fit_pickup_profiles(observed_store, max_lead=3)
    future = pd.Timestamp(observed_store.config.as_of) + pd.Timedelta(weeks=8)
    changed = dict(observed_store.manifest)
    changed["bookings"] = pd.concat(
        [
            observed_store.table("bookings"),
            pd.DataFrame(
                {
                    "product_id": ["p"],
                    "stay_week": [future],
                    "booking_week": [pd.Timestamp(observed_store.config.as_of)],
                    "units": [1_000_000],
                }
            ),
        ],
        ignore_index=True,
    )
    assert fit_pickup_profiles(replace(observed_store, manifest=changed), max_lead=3) == original


def test_long_lead_blend_is_gated_and_uses_only_visible_history(
    observed_store: ObservedStore,
) -> None:
    as_of = week_start(observed_store.config.as_of)
    items = pd.DataFrame(
        {
            "product_id": "p",
            "destination_id": "d",
            "kind": "hotel_room",
            "travel_week": as_of + pd.to_timedelta([12, 13, 14, 15, 16, 17], unit="W"),
            "q50": 200.0,
            "on_books": 0,
        }
    )
    profiles = fit_pickup_profiles(observed_store, max_lead=17)
    baseline = estimate_remaining(items, profiles, as_of=as_of)
    enabled = estimate_remaining(items, profiles, as_of=as_of, long_lead_store=observed_store)
    np.testing.assert_array_equal(enabled[[0, 5]], baseline[[0, 5]])
    assert np.all(baseline[1:5, 3] > 80)
    np.testing.assert_allclose(enabled[1:5], np.full((4, 7), 80.0))

    changed = dict(observed_store.manifest)
    completed_stay = observed_store.table("bookings")["stay_week"].max()
    changed["bookings"] = pd.concat(
        [
            observed_store.table("bookings"),
            pd.DataFrame(
                {
                    "product_id": ["p", "p"],
                    "stay_week": [completed_stay, items["travel_week"].iloc[1]],
                    "booking_week": [as_of + pd.Timedelta(weeks=1), as_of],
                    "units": [1_000_000, 1_000_000],
                }
            ),
        ],
        ignore_index=True,
    )
    changed_store = replace(observed_store, manifest=changed)
    np.testing.assert_array_equal(
        estimate_remaining(items, profiles, as_of=as_of, long_lead_store=changed_store), enabled
    )

    with pytest.raises(ValueError, match="last visible week"):
        estimate_remaining(
            items, profiles, as_of=as_of - pd.Timedelta(weeks=1), long_lead_store=observed_store
        )


def test_ratio_reference_accounts_for_observed_unserved_searches(
    observed_store: ObservedStore,
) -> None:
    changed = dict(observed_store.manifest)
    searches = observed_store.table("searches")
    searches["sold_out_searches"] = 500
    changed["searches"] = searches
    profile = fit_pickup_profiles(replace(observed_store, manifest=changed), max_lead=3)["p"]
    # Half of searches were unserved: total demand is 200, accepted bookings 100,
    # final net bookings 80. Calibration must retain net arrivals of 80 units.
    np.testing.assert_allclose(profile.quantiles(2, 200, 0), [[80] * 7])


def test_unseen_product_kind_uses_observed_only_neutral_fallback(
    observed_store: ObservedStore, caplog: pytest.LogCaptureFixture
) -> None:
    changed = dict(observed_store.manifest)
    changed["products"] = pd.concat(
        [
            observed_store.table("products"),
            pd.DataFrame(
                {
                    "product_id": ["new-flight"],
                    "destination_id": ["d"],
                    "kind": ["flight_block"],
                }
            ),
        ],
        ignore_index=True,
    )
    profile = fit_pickup_profiles(replace(observed_store, manifest=changed), max_lead=3)[
        "new-flight"
    ]
    assert profile.strength == 1
    assert profile.samples == (0, 0, 0, 0)
    np.testing.assert_allclose(profile.quantiles(2, 25, 0), [[25] * 7])
    assert "No completed net pickup history" in caplog.text


def test_calibration_labels_do_not_fit_their_own_pickup_weight(
    observed_store: ObservedStore,
) -> None:
    original = fit_pickup_profiles(observed_store, max_lead=3)["p"]
    changed = dict(observed_store.manifest)
    cancellations = observed_store.table("cancellations")
    cutoff = cancellations["stay_week"].sort_values().iloc[-20]
    cancellations.loc[cancellations["stay_week"] >= cutoff, "units"] = 40
    changed["cancellations"] = cancellations
    other = fit_pickup_profiles(replace(observed_store, manifest=changed), max_lead=3)["p"]
    assert other.strength == original.strength
    assert other.ratios != original.ratios


def test_more_pickup_reduces_dependence_on_total_forecast() -> None:
    sensitivity = [
        float(pickup_estimate(200, b, 0.5) - pickup_estimate(100, b, 0.5)) for b in (0, 1, 10, 100)
    ]
    assert sensitivity == sorted(sensitivity, reverse=True)
    assert sensitivity[-1] < sensitivity[0] / 10


def test_historical_share_uses_only_stays_completed_before_decision() -> None:
    history = pd.DataFrame(
        {
            "kind": ["hotel"] * 3,
            "stay_week": pd.to_datetime(["2026-01-05", "2026-01-12", "2026-01-19"]),
            "share": [0.2, 0.4, 1.0],
        }
    )
    decisions = pd.DataFrame(
        {
            "kind": ["hotel"] * 3,
            "decision_week": pd.to_datetime(["2026-01-05", "2026-01-12", "2026-01-19"]),
        }
    )
    means, counts = _past_mean(history, decisions, "share", ["kind"])
    np.testing.assert_allclose(means, [np.nan, 0.2, 0.3], equal_nan=True)
    np.testing.assert_array_equal(counts, [0, 1, 2])


def test_saved_zero_median_recovers_forecast_from_positive_upper_quantile() -> None:
    profile = PickupProfile(((0.5, 0.5, 0.5),) * 2, ((0, 0, 0, 0, 0.5, 1, 2),) * 2, (100, 100))
    quantiles = profile.quantiles(1, 100, 50)[0]
    assert quantiles[3] == 0
    assert profile.forecast_total(1, 50, quantiles[3], quantiles[5]) == pytest.approx(100)


def test_quantiles_are_nonnegative_monotone_and_item_aligned(observed_store: ObservedStore) -> None:
    profiles = fit_pickup_profiles(observed_store, max_lead=3)
    as_of = pd.Timestamp("2026-11-16")
    items = pd.DataFrame(
        {
            "product_id": ["p"] * 2,
            "destination_id": ["d"] * 2,
            "kind": ["hotel_room"] * 2,
            "travel_week": [as_of + pd.Timedelta(weeks=2), as_of + pd.Timedelta(weeks=1)],
            "on_books": [0, 50],
            "q50": [100, 100],
        },
        index=[7, 2],
    )
    result = estimate_remaining(items, profiles, as_of=as_of)
    np.testing.assert_allclose(result, [[80] * 7, [30] * 7])
    assert (result >= 0).all()
    assert (np.diff(result, axis=1) >= 0).all()
    assert estimate_remaining(items.iloc[:0], profiles, as_of=as_of).shape == (0, 7)


def test_net_on_books_uses_inclusive_event_cutoff_and_preserves_item_order() -> None:
    stay = pd.Timestamp("2026-12-14")
    cutoff = pd.Timestamp("2026-11-16")
    items = pd.DataFrame(
        {"product_id": ["b", "a", "missing", "cancel-only"], "travel_week": [stay] * 4},
        index=[9, 5, 7, 2],
    )
    bookings = pd.DataFrame(
        {
            "product_id": ["a", "a", "a", "b"],
            "stay_week": [stay] * 4,
            "booking_week": [
                cutoff - pd.Timedelta(weeks=1),
                cutoff,
                cutoff + pd.Timedelta(weeks=1),
                cutoff,
            ],
            "units": [10, 20, 1000, 15],
        }
    )
    cancellations = pd.DataFrame(
        {
            "product_id": ["a", "a", "cancel-only"],
            "stay_week": [stay] * 3,
            "cancel_week": [cutoff, cutoff + pd.Timedelta(weeks=1), cutoff],
            "units": [4, 500, 2],
        }
    )
    actual = net_on_books(items, bookings, cancellations, as_of=cutoff)
    assert actual.dtype == np.int64
    np.testing.assert_array_equal(actual, [15, 26, 0, 0])
    np.testing.assert_array_equal(
        net_on_books(items, bookings.iloc[:0], cancellations.iloc[:0], as_of=cutoff), 0
    )
