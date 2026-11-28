"""Price-response determinism, censoring boundaries, pooling and synthetic recovery."""

from dataclasses import replace
from datetime import date
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest
from scipy.special import expit

from optivoyage.data.store import DatasetStore
from optivoyage.domain.time import week_start
from optivoyage.pricing.response import PriceResponse, fit_price_responses


def test_tiny_response_is_deterministic_finite_and_negative(pricing_store: DatasetStore) -> None:
    first = fit_price_responses(pricing_store)
    assert first == fit_price_responses(pricing_store)
    assert first
    assert all(np.isfinite([model.a, model.b]).all() and model.b < 0 for model in first.values())
    response = replace(next(iter(first.values())), market_rate=1_000)
    assert response.conversion(700) > response.conversion(1_400)
    assert response.elasticity(1_000) == pytest.approx(
        response.b * (1 - response.conversion(1_000))
    )


def test_completed_stays_only(pricing_store: DatasetStore) -> None:
    expected = fit_price_responses(pricing_store)
    tables = {
        name: pricing_store.table(name)
        for name in ("products", "searches", "bookings", "rate_quotes")
    }
    for name in ("searches", "bookings", "rate_quotes"):
        future = tables[name].iloc[[0]].copy()
        future["stay_week"] = pd.Timestamp("2030-01-07")
        if name == "bookings":
            future["units"] = 1_000_000
            future["avg_price"] = 1
        tables[name] = pd.concat([tables[name], future], ignore_index=True)
    with patch.object(DatasetStore, "table", side_effect=tables.__getitem__):
        assert fit_price_responses(pricing_store) == expected


def test_conservative_support_uses_only_visible_completed_funnels(
    pricing_store: DatasetStore,
) -> None:
    cutoff = week_start(pricing_store.config.as_of)
    tables = {
        name: pricing_store.table(name)
        for name in ("products", "searches", "bookings", "rate_quotes")
    }
    keys = ["product_id", "stay_week", "search_week"]
    joined = (
        tables["searches"]
        .merge(tables["bookings"].rename(columns={"booking_week": "search_week"}), on=keys)
        .merge(tables["rate_quotes"].rename(columns={"quote_week": "search_week"}), on=keys)
        .merge(tables["products"][["product_id", "kind"]], on="product_id")
    )
    trials = joined["searches"] - joined["sold_out_searches"]
    eligible = joined.loc[
        joined["stay_week"].lt(cutoff)
        & joined["search_week"].le(cutoff)
        & trials.gt(0)
        & joined["units"].le(trials)
        & joined["avg_price"].gt(0)
        & joined["market_rate"].gt(0)
    ].copy()
    eligible["log_markup"] = np.log(eligible["avg_price"] / eligible["market_rate"])
    edges = np.exp(eligible.groupby("kind")["log_markup"].quantile(0.99)).clip(0.70, 1.40)
    with patch.object(DatasetStore, "hidden", side_effect=AssertionError("hidden fit input")):
        models = fit_price_responses(
            pricing_store, as_of=cutoff.date(), extrapolation="conservative_tail"
        )
        for (_, kind), fitted in models.items():
            assert fitted.support_edge == pytest.approx(float(edges[kind]))
            assert fitted.tail_slope is not None
        for name, event_week in (
            ("searches", "search_week"),
            ("bookings", "booking_week"),
            ("rate_quotes", "quote_week"),
        ):
            message = tables[name].iloc[[0]]
            # One incomplete stay seen today and one late event on an earlier stay.
            additions = [
                message.assign(stay_week=stay, **{event_week: event})
                for stay, event in (
                    (cutoff + pd.Timedelta(weeks=100), cutoff),
                    (cutoff - pd.Timedelta(weeks=100), cutoff + pd.Timedelta(weeks=1)),
                )
            ]
            tables[name] = pd.concat([tables[name], *additions], ignore_index=True)
        with patch.object(DatasetStore, "table", side_effect=tables.__getitem__):
            assert (
                fit_price_responses(
                    pricing_store, as_of=cutoff.date(), extrapolation="conservative_tail"
                )
                == models
            )


def test_conservative_tail_preserves_conversion_through_support() -> None:
    body = PriceResponse(market_rate=1_000)
    tail = replace(body, support_edge=1.20, tail_slope=-4)
    for price in (700, 1_060, 1_200):
        assert tail.conversion(price) == body.conversion(price)
        assert tail.elasticity(price) == body.elasticity(price)
    assert tail.conversion(1_200 + 1e-6) == pytest.approx(body.conversion(1_200))
    assert tail.conversion(1_400) < body.conversion(1_400)
    assert tail.elasticity(1_400) < body.elasticity(1_400)


def test_synthetic_logit_recovery_and_thin_prior(pricing_store: DatasetStore) -> None:
    rng = np.random.default_rng(17)
    count = 200
    x = rng.uniform(-0.2, 0.3, count)
    product_ids = np.repeat(["one", "two"], count // 2)
    intercepts = np.where(product_ids == "one", -2.5, -3.5)
    searches = np.full(count, 100_000)
    units = rng.binomial(searches, expit(intercepts - 4 * x))
    base = pd.DataFrame(
        {
            "product_id": product_ids,
            "stay_week": pd.date_range("2020-01-06", periods=count, freq="W-MON"),
        }
    )
    event = base["stay_week"] - pd.Timedelta(weeks=3)
    tables = {
        "products": pd.DataFrame(
            {
                "product_id": ["one", "two", "thin", "missing"],
                "destination_id": ["same", "same", "other", "none"],
                "kind": ["hotel_room"] * 4,
            }
        ),
        "searches": base.assign(search_week=event, searches=searches, sold_out_searches=0),
        "bookings": base.assign(booking_week=event, units=units, avg_price=1_000 * np.exp(x)),
        "rate_quotes": base.assign(quote_week=event, market_rate=1_000.0),
    }
    # One observed search is too thin to estimate a destination-specific slope.
    for name in ("searches", "bookings", "rate_quotes"):
        thin = tables[name].iloc[[0]].copy()
        thin["product_id"] = "thin"
        if name == "searches":
            thin["searches"] = 1
        elif name == "bookings":
            thin["units"] = 0
        tables[name] = pd.concat([tables[name], thin], ignore_index=True)
    with patch.object(DatasetStore, "table", side_effect=tables.__getitem__):
        models = fit_price_responses(pricing_store)
    assert models[("same", "hotel_room")].b == pytest.approx(-4, abs=0.05)
    assert models[("other", "hotel_room")].sample_size == 1
    assert models[("other", "hotel_room")].b == pytest.approx(
        models[("same", "hotel_room")].b, abs=0.01
    )
    assert models[("none", "hotel_room")].b < 0


def test_empty_history_uses_finite_prior(pricing_store: DatasetStore) -> None:
    models = fit_price_responses(pricing_store, as_of=date(2000, 1, 3))
    assert models
    assert all(model == PriceResponse() for model in models.values())


@pytest.mark.parametrize("price", [0.0, -1.0, float("inf"), float("nan")])
def test_invalid_price(price: float) -> None:
    with pytest.raises(ValueError, match="price"):
        PriceResponse().conversion(price)
