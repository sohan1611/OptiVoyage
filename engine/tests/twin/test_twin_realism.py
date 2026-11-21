"""Fixed-seed small-preset realism checks and full-preset resource regression guard."""

import ctypes
import sys
from time import perf_counter

import numpy as np
import pandas as pd
import pytest

from optivoyage.config import load_preset
from optivoyage.twin import TwinOutput, simulate
from optivoyage.twin.simulator import EVENT_WEEKS


def test_small_funnel_and_last_minute_premium(small_twin: TwinOutput) -> None:
    summary = small_twin.summary()
    assert 0.015 <= summary["look_to_book"] <= 0.08
    assert 0.05 <= summary["sell_out_share"] <= 0.35
    assert 0.08 <= summary["cancellation_rate"] <= 0.25
    assert (
        abs(summary["cancellation_rate"] - small_twin.config.dynamics.cancellation_base_rate) < 0.07
    )
    assert 0 <= summary["mean_last_minute_premium"] <= 0.10
    assert 0.20 <= summary["final_rate_below_8_week_share"] <= 0.80


def test_tiny_mean_last_minute_premium(tiny_twin: TwinOutput) -> None:
    assert 0 <= tiny_twin.summary()["mean_last_minute_premium"] <= 0.10


def test_small_soft_and_peak_weeks_have_opposite_rate_paths(small_twin: TwinOutput) -> None:
    keys = ["product_id", "stay_week"]
    rates = pd.concat([small_twin.observed["rate_quotes"], small_twin.hidden["future_rate_quotes"]])
    leads = (rates["stay_week"] - rates["quote_week"]).dt.days // 7
    early = rates.loc[leads == 8].set_index(keys)["market_rate"]
    final = rates.loc[leads == 0].set_index(keys)["market_rate"]
    changes = final / early - 1
    demand = small_twin.hidden["ground_truth_demand"].set_index(keys)["expected_demand"]
    low = demand.groupby(level="product_id").transform("quantile", q=0.25)
    high = demand.groupby(level="product_id").transform("quantile", q=0.75)
    assert changes.loc[demand < low].mean() < -0.10
    assert changes.loc[demand > high].mean() > 0.05


def test_small_expected_demand_calibration(small_twin: TwinOutput) -> None:
    facts = small_twin.hidden["ground_truth_demand"].merge(
        small_twin.catalog.products[["product_id", "destination_id"]],
        on="product_id",
        validate="many_to_one",
    )
    ratio = facts["true_demand"].sum() / facts["expected_demand"].sum()
    assert 0.97 <= ratio <= 1.03
    totals = facts.groupby("destination_id")[["true_demand", "expected_demand"]].sum()
    destination_ratios = totals["true_demand"] / totals["expected_demand"]
    assert destination_ratios.between(0.9, 1.1).all(), destination_ratios


def test_small_beach_seasonality(small_twin: TwinOutput) -> None:
    facts = (
        small_twin.hidden["ground_truth_demand"]
        .merge(small_twin.catalog.products[["product_id", "destination_id"]], on="product_id")
        .merge(
            small_twin.catalog.destinations[["destination_id", "seasonality_profile"]],
            on="destination_id",
        )
    )
    beach = facts.loc[facts["seasonality_profile"] == "beach_india"]
    december = beach.loc[beach["stay_week"].dt.month == 12, "true_demand"].mean()
    july = beach.loc[beach["stay_week"].dt.month == 7, "true_demand"].mean()
    assert december >= 1.8 * july


def test_small_festivals_lift_leisure_demand(small_twin: TwinOutput) -> None:
    products = small_twin.catalog.products.merge(
        small_twin.catalog.destinations, on="destination_id"
    )
    leisure_ids = products.loc[products["dest_type"] != "city", "product_id"]
    facts = small_twin.hidden["ground_truth_demand"]
    weekly = (
        facts.loc[facts["product_id"].isin(leisure_ids)]
        .groupby("stay_week")["expected_demand"]
        .mean()
    )
    events = small_twin.catalog.calendar_events
    festival = events.loc[events["name"].isin(["Diwali", "Christmas"])]
    event_means: list[float] = []
    control_means: list[float] = []
    for event in festival.itertuples():
        # Inclusive overlap chooses the Monday with most festival days, including Sunday starts.
        overlap = np.maximum(
            0,
            (
                np.minimum(
                    weekly.index.to_numpy() + np.timedelta64(7, "D"),
                    np.datetime64(event.end_date) + np.timedelta64(1, "D"),
                )
                - np.maximum(weekly.index.to_numpy(), np.datetime64(event.start_date))
            )
            / np.timedelta64(1, "D"),
        )
        center = weekly.index[int(np.argmax(overlap))]
        surrounding = pd.DatetimeIndex(
            [center + pd.Timedelta(weeks=offset) for offset in (-2, -1, 1, 2)]
        )
        if surrounding.isin(weekly.index).all():
            event_means.append(float(weekly.loc[center]))
            control_means.append(float(weekly.loc[surrounding].mean()))
    assert event_means
    assert np.mean(event_means) > np.mean(control_means)


def test_small_offers_match_quotes_and_supplier_terms(small_twin: TwinOutput) -> None:
    offers = pd.concat(
        [small_twin.observed["allotment_offers"], small_twin.hidden["future_allotment_offers"]]
    )
    quotes = pd.concat(
        [small_twin.observed["rate_quotes"], small_twin.hidden["future_rate_quotes"]]
    )
    offers = offers.rename(columns={"travel_week": "stay_week"})
    joined = offers.merge(
        quotes,
        left_on=["product_id", "stay_week", "offer_week"],
        right_on=["product_id", "stay_week", "quote_week"],
        validate="one_to_one",
    )
    assert len(joined) == len(offers) > 0
    assert (joined["unit_cost"] < joined["market_rate"]).all()
    discount = 1 - joined["unit_cost"] / joined["market_rate"]
    assert (discount <= small_twin.config.dynamics.allotment_discount_cap + 1e-12).all()
    products = small_twin.catalog.products.merge(
        small_twin.catalog.suppliers, on="supplier_id", suffixes=("", "_supplier")
    )
    terms = offers.merge(products, on="product_id", suffixes=("", "_product"))
    assert (terms["block_size"] == 2 * terms["lot_size"]).all()
    assert (terms["min_units"] == terms["min_units_product"]).all()
    assert (terms["available_units"] >= terms["lot_size"]).all()
    assert (terms["available_units"] % terms["lot_size"] == 0).all()
    assert (terms["release_days"] == terms["release_days_product"]).all()
    assert (terms["refund_share"] == terms["refund_share_product"]).all()
    leads = (offers["stay_week"] - offers["offer_week"]).dt.days // 7
    assert set(leads) == set(small_twin.config.dynamics.offer_leads)
    early = offers.loc[leads > small_twin.config.dynamics.late_offer_max_lead]
    early_leads = {
        lead for lead in set(leads) if lead > small_twin.config.dynamics.late_offer_max_lead
    }
    assert early.groupby(["product_id", "stay_week"]).size().eq(len(early_leads)).all()
    # Late inventory is offered independently, including newly distressed weeks.
    counts = offers.groupby(["product_id", "stay_week"]).size()
    assert counts.le(len(set(leads))).all()
    assert counts.lt(len(set(leads))).any()
    exposures = len(small_twin.hidden["availability"])
    early_frequency = len(early) / (exposures * len(early_leads))
    late_frequency = (leads <= small_twin.config.dynamics.late_offer_max_lead).sum() / (
        exposures * (len(set(leads)) - len(early_leads))
    )
    assert 0 < late_frequency < early_frequency
    ordered = offers.sort_values("offer_week")
    delta = ordered.groupby(["product_id", "stay_week"])["available_units"].diff().dropna()
    assert (delta <= 0).all()


def _peak_process_bytes() -> int:
    if sys.platform == "win32":
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("page_faults", wintypes.DWORD),
                ("peak_working_set", ctypes.c_size_t),
                ("working_set", ctypes.c_size_t),
                ("quota_peak_paged", ctypes.c_size_t),
                ("quota_paged", ctypes.c_size_t),
                ("quota_peak_nonpaged", ctypes.c_size_t),
                ("quota_nonpaged", ctypes.c_size_t),
                ("pagefile", ctypes.c_size_t),
                ("peak_pagefile", ctypes.c_size_t),
            ]

        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        psapi.GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(Counters),
            wintypes.DWORD,
        ]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        if not psapi.GetProcessMemoryInfo(
            kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        return int(max(counters.peak_working_set, counters.peak_pagefile))
    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(peak if sys.platform == "darwin" else peak * 1024)


@pytest.mark.slow
def test_twin_full_performance() -> None:
    started = perf_counter()
    output = simulate(load_preset("full"))
    elapsed = perf_counter() - started
    peak = _peak_process_bytes()
    print(f"Full twin: {elapsed:.3f} s; peak process memory {peak / 1024**3:.3f} GiB")
    assert elapsed < 120
    assert peak < 6_000_000_000
    assert len(output.catalog.products) > 500
    assert set(output.observed) == set(EVENT_WEEKS)
    assert output.hidden["future_searches"].shape[0] > 0
    assert 0 <= output.summary()["mean_last_minute_premium"] <= 0.10
