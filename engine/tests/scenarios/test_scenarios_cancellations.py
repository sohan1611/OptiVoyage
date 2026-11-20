"""Observed pooling, completed-stay cutoffs and beta-binomial cancellation moments."""

import numpy as np
import pandas as pd
import pytest

from optivoyage.scenarios import (
    FactorLoadings,
    QuantileMarginals,
    draw_cancellations,
    estimate_cancellation_rates,
    generate,
    lead_buckets,
)
from optivoyage.twin.simulator import TwinOutput


def test_pooled_observed_rates_shrink_and_ignore_future_facts() -> None:
    cutoff = pd.Timestamp("2026-10-26")
    products = pd.DataFrame({"product_id": ["a", "b", "c"], "dest_type": ["city", "beach", "city"]})
    bookings = pd.DataFrame(
        {
            "product_id": ["a", "b", "c", "a", "a"],
            "stay_week": pd.to_datetime(["2026-10-19"] * 3 + ["2027-01-04", "2027-01-04"]),
            "booking_week": pd.to_datetime(
                ["2026-10-12", "2026-09-21", "2026-08-10", "2026-10-12", "2026-12-28"]
            ),
            "units": [100, 1000, 10, 9000, 9000],
        }
    )
    cancellations = bookings.rename(columns={"booking_week": "cancel_week"}).copy()
    cancellations["units"] = [30, 100, 0, 8000, 8000]
    rates = estimate_cancellation_rates(
        bookings, cancellations, products, as_of=cutoff, shrinkage=100
    )
    assert rates.global_rate == pytest.approx(130 / 1110)
    assert rates.concentration == 20
    by_type = rates.table.set_index(["dest_type", "lead_bucket"])
    assert by_type.loc[("city", "0-2"), "rate"] == pytest.approx(
        (30 + 100 * rates.global_rate) / 200
    )
    assert by_type.loc[("city", "9+"), "rate"] == pytest.approx(100 * rates.global_rate / 110)
    assert rates.global_rate < by_type.loc[("city", "0-2"), "rate"] < 0.3
    items = pd.DataFrame({"dest_type": ["city", "beach", "unseen"], "decision_lead": [1, 4, 4]})
    np.testing.assert_allclose(
        rates.for_items(items),
        [
            by_type.loc[("city", "0-2"), "rate"],
            by_type.loc[("beach", "3-4"), "rate"],
            rates.global_rate,
        ],
    )
    np.testing.assert_allclose(rates.for_items(pd.DataFrame(index=range(3))), rates.global_rate)
    np.testing.assert_array_equal(
        lead_buckets([0, 2, 3, 4, 5, 8, 9, 20]),
        ["0-2", "0-2", "3-4", "3-4", "5-8", "5-8", "9+", "9+"],
    )


def test_beta_binomial_mean_variance_and_endpoints() -> None:
    demand = np.full((30000, 4), 100, dtype=np.float32)
    rates = np.array([0, 0.2, 0.6, 1])
    cancelled = draw_cancellations(demand, rates, np.random.default_rng(44))
    assert cancelled.dtype == np.float32
    assert (cancelled >= 0).all()
    assert (cancelled <= demand).all()
    np.testing.assert_allclose(cancelled.mean(axis=0) / 100, rates, atol=0.01)
    np.testing.assert_array_equal(cancelled[:, 0], 0)
    np.testing.assert_array_equal(cancelled[:, -1], 100)
    # Var(Beta-Binomial) = n*p*(1-p)*(n+k)/(1+k), much larger than binomial.
    expected = 100 * rates[1:3] * (1 - rates[1:3]) * 120 / 21
    np.testing.assert_allclose(cancelled[:, 1:3].var(axis=0), expected, rtol=0.04)
    concentrated = draw_cancellations(demand, rates, np.random.default_rng(44), concentration=2000)
    assert (concentrated[:, 1:3].var(axis=0) < cancelled[:, 1:3].var(axis=0)).all()
    np.testing.assert_array_equal(
        cancelled, draw_cancellations(demand, rates, np.random.default_rng(44))
    )
    np.testing.assert_array_equal(
        draw_cancellations(np.zeros_like(demand), 0.2, np.random.default_rng(1)), 0
    )


def test_observed_catalog_rates_feed_joint_scenarios(tiny_twin: TwinOutput) -> None:
    catalog = tiny_twin.catalog
    cutoff = pd.Timestamp(tiny_twin.config.as_of)
    items = catalog.products.merge(
        catalog.destinations[["destination_id", "region", "dest_type"]],
        on="destination_id",
        validate="many_to_one",
    ).merge(
        catalog.suppliers[["supplier_id", "currency", "payment_terms"]],
        on="supplier_id",
        validate="many_to_one",
    )
    items["item_id"] = (
        items["product_id"] + "-" + (cutoff + pd.Timedelta(weeks=4)).strftime("%Y%m%d")
    )
    items["decision_week"] = cutoff
    items["travel_week"] = cutoff + pd.Timedelta(weeks=4)
    rates = estimate_cancellation_rates(
        tiny_twin.observed["bookings"],
        tiny_twin.observed["cancellations"],
        items,
        as_of=cutoff,
        concentration=12,
    )
    marginals = QuantileMarginals.from_quantiles(
        tuple(items["item_id"]), values=np.full((len(items), 7), 100)
    )
    result = generate(
        marginals,
        items,
        FactorLoadings.default(),
        n_scenarios=2000,
        seed=921,
        cancellation_rates=rates,
        retain_gross_demand=True,
        fx=tiny_twin.observed["fx_rates"],
    )
    assert result.meta["cancellation_concentration"] == 12
    assert result.gross_demand is not None
    np.testing.assert_array_equal(result.gross_demand, 100)
    expected = rates.for_items(items).mean()
    assert 1 - result.demand.mean() / 100 == pytest.approx(expected, abs=0.01)


def test_empty_cancellations_pool_to_zero() -> None:
    bookings = pd.DataFrame(
        {
            "product_id": ["a"],
            "stay_week": pd.to_datetime(["2026-01-12"]),
            "booking_week": pd.to_datetime(["2026-01-05"]),
            "units": [10],
        }
    )
    cancellations = bookings.rename(columns={"booking_week": "cancel_week"}).iloc[:0]
    items = pd.DataFrame({"product_id": ["a"], "dest_type": ["beach"]})
    rates = estimate_cancellation_rates(
        bookings, cancellations, items, as_of=pd.Timestamp("2026-01-19")
    )
    assert rates.global_rate == 0
    np.testing.assert_array_equal(rates.table["rate"], 0)


@pytest.mark.parametrize("rates", [-0.1, 1.1, np.nan, [0.1, 0.2], [[0.2]]])
def test_invalid_cancellation_rates(rates: np.ndarray) -> None:
    with pytest.raises(ValueError, match="rates"):
        draw_cancellations(np.ones((3, 1), dtype=np.float32), rates, np.random.default_rng(1))


@pytest.mark.parametrize("units", [-1.0, 0.5, np.inf, np.nan])
def test_invalid_gross_counts(units: float) -> None:
    with pytest.raises(ValueError, match="Gross demand"):
        draw_cancellations(np.full((3, 1), units, dtype=np.float32), 0.1, np.random.default_rng(1))
