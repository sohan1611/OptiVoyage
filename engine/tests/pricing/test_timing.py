"""Weekly buying thresholds, rate direction and observed-history lead curves."""

from datetime import date
from math import log
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

from optivoyage.data.store import DatasetStore
from optivoyage.pricing.curve import PricingInputs
from optivoyage.pricing.timing import LeadTimeCurve, fit_timing_curves, timing_analysis


def test_rising_costs_falling_availability_buy_now(inputs: PricingInputs) -> None:
    curves = LeadTimeCurve(
        tuple((lead, log(1.06)) for lead in range(1, 10)),
        tuple((lead, 0.85) for lead in range(1, 10)),
    )
    result = timing_analysis(
        inputs, curves, as_of=date(2026, 11, 16), decision_deadline=date(2026, 12, 14)
    )
    assert result.recommendation == "buy_now"
    assert result.buy_by == date(2026, 11, 16)
    assert result.expected_rate_change == 0
    assert all(
        left.expected_value > right.expected_value
        for left, right in zip(result.points, result.points[1:], strict=False)
    )


def test_falling_costs_stable_availability_wait(inputs: PricingInputs) -> None:
    curves = LeadTimeCurve(
        tuple((lead, log(0.94)) for lead in range(1, 10)),
        tuple((lead, 1.0) for lead in range(1, 10)),
    )
    result = timing_analysis(
        inputs, curves, as_of=date(2026, 11, 16), decision_deadline=date(2026, 12, 14)
    )
    assert result.recommendation == "wait"
    assert result.buy_by == date(2026, 12, 14)
    assert result.expected_rate_change == pytest.approx(650 * (0.94**4 - 1))
    assert result.availability_probability == 1
    assert result.points[-1].expected_value > result.points[0].expected_value


def test_tolerance_uses_last_near_best_week(inputs: PricingInputs) -> None:
    curves = LeadTimeCurve(offer_probabilities=tuple((lead, 1.0) for lead in range(1, 10)))
    result = timing_analysis(
        inputs, curves, as_of=date(2026, 11, 16), decision_deadline=date(2026, 12, 14)
    )
    assert result.recommendation == "buy_now"
    assert result.buy_by == date(2026, 12, 14)
    assert result.expected_rate_change == 0
    expired = timing_analysis(
        inputs, curves, as_of=date(2026, 11, 16), decision_deadline=date(2026, 11, 9)
    )
    assert len(expired.points) == 1
    assert expired.buy_by == date(2026, 11, 16)


def test_observed_curves_finite_deterministic_and_no_future_leak(
    pricing_store: DatasetStore,
) -> None:
    expected = fit_timing_curves(pricing_store)
    assert expected == fit_timing_curves(pricing_store)
    assert expected
    for curve in expected.values():
        assert all(np.isfinite(value) for _, value in curve.log_cost_changes)
        assert all(0 <= value <= 1 for _, value in curve.offer_probabilities)
        assert curve.minimum_purchase_lead == 2
    tables = {
        name: pricing_store.table(name) for name in ("products", "rate_quotes", "allotment_offers")
    }
    for name, column in (("rate_quotes", "stay_week"), ("allotment_offers", "travel_week")):
        future = tables[name].iloc[[0]].copy()
        future[column] = pd.Timestamp("2030-01-07")
        future["market_rate" if name == "rate_quotes" else "unit_cost"] = 1e10
        tables[name] = pd.concat([tables[name], future], ignore_index=True)
    with patch.object(DatasetStore, "table", side_effect=tables.__getitem__):
        assert fit_timing_curves(pricing_store) == expected


def test_synthetic_observed_supplier_drift_and_offer_frequency(pricing_store: DatasetStore) -> None:
    product = pricing_store.table("products").iloc[[0]]
    product_id = product.iloc[0]["product_id"]
    travel = pd.Timestamp("2026-10-05")
    offers = pd.DataFrame(
        {
            "product_id": [product_id] * 3,
            "travel_week": [travel] * 3,
            "offer_week": [travel - pd.Timedelta(weeks=lead) for lead in (12, 8, 4)],
            "unit_cost": [1_000, 1_100, 1_210],
        }
    )
    quotes = offers.rename(
        columns={"travel_week": "stay_week", "offer_week": "quote_week", "unit_cost": "market_rate"}
    )
    tables = {"products": product, "rate_quotes": quotes, "allotment_offers": offers}
    with patch.object(DatasetStore, "table", side_effect=tables.__getitem__):
        model = next(iter(fit_timing_curves(pricing_store).values()))
    assert dict(model.log_cost_changes)[12] == pytest.approx(log(1.1) / 4)
    assert dict(model.offer_probabilities)[12] == 1.0
    assert model.minimum_purchase_lead == 4


def test_new_offer_probability_after_expiry_is_not_cumulative(inputs: PricingInputs) -> None:
    curves = LeadTimeCurve(
        log_cost_changes=tuple((lead, log(0.85)) for lead in range(1, 10)),
        offer_probabilities=((6, 0.0), (5, 0.8), (4, 0.0), (3, 0.9)),
        minimum_purchase_lead=3,
    )
    result = timing_analysis(
        inputs,
        curves,
        as_of=date(2026, 11, 16),
        current_offer_expiry=date(2026, 11, 16),
    )
    assert len(result.points) == 5
    assert [point.availability_probability for point in result.points] == [1.0, 0.0, 0.8, 0.0, 0.9]
    assert result.recommendation == "wait"
    assert result.buy_by == date(2026, 12, 14)


def test_current_offer_remains_available_through_expiry(inputs: PricingInputs) -> None:
    curves = LeadTimeCurve(offer_probabilities=((5, 0.4), (4, 0.5)), minimum_purchase_lead=4)
    result = timing_analysis(
        inputs,
        curves,
        as_of=date(2026, 11, 16),
        current_offer_expiry=date(2026, 11, 23),
    )
    assert [point.availability_probability for point in result.points] == [1.0, 1.0, 0.4, 0.5]


def test_expired_offer_cannot_be_bought_and_quote_age_is_independent(inputs: PricingInputs) -> None:
    as_of = date(2026, 11, 16)
    expiry = date(2026, 11, 9)
    result = timing_analysis(
        inputs,
        LeadTimeCurve(log_cost_changes=((7, log(1.1)),), offer_probabilities=((6, 0.4),)),
        as_of=as_of,
        current_offer_expiry=expiry,
        market_quote_week=date(2026, 11, 2),
    )
    assert result.recommendation == "wait"
    assert result.offer_expires == expiry
    assert result.weeks_until_expiry == -1
    assert result.points[0].availability_probability == 0.0
    assert result.buy_by > as_of
    assert result.expected_cost_of_waiting == pytest.approx(0.4 * 65)
    assert result.quote_age_weeks == 2
    assert result.stale_quote is True
    no_next_offer = timing_analysis(
        inputs,
        LeadTimeCurve(),
        as_of=as_of,
        current_offer_expiry=expiry,
        market_quote_week=expiry,
    )
    assert no_next_offer.recommendation == "wait"
    assert no_next_offer.availability_probability == 0.0
    assert no_next_offer.stale_quote is False


def test_offer_probability_counts_absences_and_shrinks_to_kind(pricing_store: DatasetStore) -> None:
    products = pd.DataFrame(
        {
            "product_id": ["one", "two"],
            "destination_id": ["local", "other"],
            "kind": ["hotel_room"] * 2,
        }
    )
    travel = pd.date_range("2026-01-05", periods=10, freq="W-MON")
    quotes = pd.DataFrame(
        {
            "product_id": np.repeat(["one", "two"], 10),
            "stay_week": np.tile(travel, 2),
            "market_rate": 1_000.0,
        }
    )
    quotes["quote_week"] = quotes["stay_week"] - pd.Timedelta(weeks=8)
    offers = quotes.loc[
        (quotes["product_id"] == "one") & (quotes["stay_week"] == travel[0])
    ].rename(
        columns={"stay_week": "travel_week", "quote_week": "offer_week", "market_rate": "unit_cost"}
    )
    tables = {"products": products, "rate_quotes": quotes, "allotment_offers": offers}
    with patch.object(DatasetStore, "table", side_effect=tables.__getitem__):
        models = fit_timing_curves(pricing_store)
    weight = 10 / (10 + 20)
    assert dict(models[("local", "hotel_room")].offer_probabilities)[8] == pytest.approx(
        weight * 0.1 + (1 - weight) * 0.05
    )
    assert dict(models[("other", "hotel_room")].offer_probabilities)[8] == pytest.approx(
        (1 - weight) * 0.05
    )
    assert models[("other", "hotel_room")].minimum_purchase_lead == 8
