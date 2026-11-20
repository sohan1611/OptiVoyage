"""Direct checks on gamma profiles, calendar scopes, conversion, pegs and cancellation order."""

from dataclasses import replace

import numpy as np
import pandas as pd
import pandera.pandas as pa
import pytest
from pydantic import ValidationError

from optivoyage.config import DynamicsConfig
from optivoyage.contracts import validate
from optivoyage.domain.time import weeks_between
from optivoyage.twin.booking import booking_step
from optivoyage.twin.catalog import Catalog
from optivoyage.twin.demand import (
    build_demand,
    event_pressure,
    generate_shocks,
    lead_probability,
    product_parameters,
)
from optivoyage.twin.fx import generate_fx
from optivoyage.twin.rates import selling_prices
from optivoyage.twin.signals import trend_index
from optivoyage.utils.rng import make_rng


def test_lead_profile_parameters_and_gamma_mixture(tiny_catalog: Catalog) -> None:
    weeks = weeks_between("2025-01-06", "2026-12-28")
    parameters = product_parameters(tiny_catalog, make_rng(11))
    shocks = generate_shocks(tiny_catalog.config, tiny_catalog.destinations, weeks, make_rng(12))
    surface = build_demand(tiny_catalog, weeks, parameters, shocks, make_rng(13))
    dynamics = tiny_catalog.config.dynamics
    probabilities = np.stack(
        [lead_probability(surface, lead, dynamics) for lead in range(dynamics.max_lead_weeks + 1)]
    )
    assert np.all(probabilities >= 0)
    np.testing.assert_allclose(probabilities.sum(axis=0), 1.0, atol=1e-14)
    means = (np.arange(len(probabilities))[:, None, None] * probabilities).sum(axis=0)
    peak = surface.seasonality * surface.events >= 1.3
    for product in range(len(parameters)):
        if peak[product].any() and (~peak[product]).any():
            assert means[product, peak[product]].mean() > means[product, ~peak[product]].mean()
    assert not np.array_equal(surface.expected, surface.intensity)
    ratio = surface.intensity / surface.expected
    assert ratio.mean() == pytest.approx(1.0, abs=0.04)
    assert ratio.var() == pytest.approx(1 / dynamics.overdispersion_k, abs=0.025)
    attributes = tiny_catalog.products.merge(tiny_catalog.destinations, on="destination_id")
    international = attributes["is_international"].to_numpy()
    assert (
        parameters.loc[international, "lead_mean_weeks"] == dynamics.lead_mean_weeks_international
    ).all()


def test_scoped_inclusive_event_overlaps(tiny_catalog: Catalog) -> None:
    records = [
        {
            "event_id": "all",
            "scope": "all",
            "scope_value": None,
            "intensity": 0.7,
            "start_date": "2025-01-08",
            "end_date": "2025-01-14",
        },
        {
            "event_id": "region",
            "scope": "region",
            "scope_value": "north_india",
            "intensity": 0.35,
            "start_date": "2025-01-06",
            "end_date": "2025-01-12",
        },
        {
            "event_id": "local",
            "scope": "destination",
            "scope_value": "goa",
            "intensity": -0.7,
            "start_date": "2025-01-06",
            "end_date": "2025-01-12",
        },
    ]
    events = pd.DataFrame(records).assign(name="Test event", kind="festival")
    catalog = replace(tiny_catalog, calendar_events=events)
    pressure = event_pressure(catalog, weeks_between("2025-01-06", "2025-01-13"))
    ids = list(catalog.destinations["destination_id"])
    assert pressure[ids.index("goa"), 0] == pytest.approx(1 + 0.7 * 5 / 7 - 0.7)
    assert pressure[ids.index("jaipur"), 0] == pytest.approx(1 + 0.7 * 5 / 7 + 0.35)
    assert pressure[ids.index("bangkok"), 0] == pytest.approx(1 + 0.7 * 5 / 7)
    np.testing.assert_allclose(pressure[:, 1], 1 + 0.7 * 2 / 7)
    negative = pd.concat([events.iloc[[2]].assign(event_id=f"bad-{i}") for i in range(3)])
    clipped = event_pressure(
        replace(catalog, calendar_events=negative), weeks_between("2025-01-06", "2025-01-06")
    )
    assert clipped[ids.index("goa"), 0] == 0.05


def test_shocks_multiply_only_in_scope(tiny_catalog: Catalog) -> None:
    weeks = weeks_between("2025-01-06", "2025-01-27")
    parameters = product_parameters(tiny_catalog, make_rng(1))
    shocks = pd.DataFrame(
        {
            "shock_id": ["one", "two"],
            "destination_id": ["goa", "goa"],
            "start_week": [weeks[0], weeks[1]],
            "end_week": [weeks[2], weeks[3]],
            "kind": ["negative", "positive"],
            "multiplier": [0.5, 1.5],
        }
    )
    baseline = build_demand(tiny_catalog, weeks, parameters, shocks.iloc[:0], make_rng(2))
    shifted = build_demand(tiny_catalog, weeks, parameters, shocks, make_rng(2))
    ratios = shifted.expected / baseline.expected
    goa = tiny_catalog.products["destination_id"] == "goa"
    np.testing.assert_allclose(ratios[goa], np.tile([0.5, 0.75, 0.75, 1.5], (goa.sum(), 1)))
    np.testing.assert_allclose(ratios[~goa], 1.0)
    config = tiny_catalog.config.model_copy(
        update={
            "dynamics": tiny_catalog.config.dynamics.model_copy(update={"shock_rate_per_year": 0.0})
        }
    )
    assert validate(
        "shocks", generate_shocks(config, tiny_catalog.destinations, weeks, make_rng(3))
    ).empty


def test_conversion_reference_and_elasticity() -> None:
    params = pd.DataFrame({"markup": [1.10], "conv_ref": [0.04], "price_elasticity": [-4.0]})
    rates = np.full((1, 20_000), 100.0)
    prices, conversion = selling_prices(rates, params, make_rng(10))
    ratio = prices / rates
    expected = 0.04 * 2 / (1 + np.exp(4 * (ratio / 1.10 - 1)))
    np.testing.assert_allclose(conversion, expected)
    assert conversion.mean() == pytest.approx(0.04, abs=0.0002)
    order = np.argsort(ratio[0])
    assert np.all(np.diff(conversion[0, order]) <= 0)


def test_cancellations_return_inventory_after_sell_out() -> None:
    dynamics = DynamicsConfig(cancel_weekly_hazard=0.5)
    accepted, cancelled, sold_out, potential, closing = booking_step(
        np.array([[100, 50, 0]], dtype=np.int64),
        np.ones((1, 3)),
        np.array([[10, 10, 10]], dtype=np.int64),
        np.array([[0, 10, 4]], dtype=np.int64),
        0,
        dynamics,
        make_rng(1),
        make_rng(2),
    )
    np.testing.assert_array_equal(accepted, [[10, 0, 0]])
    np.testing.assert_array_equal(sold_out, [[90, 50, 0]])
    np.testing.assert_array_equal(cancelled, [[10, 10, 4]])
    np.testing.assert_array_equal(potential, [[100, 50, 0]])
    np.testing.assert_array_equal(closing, [[0, 0, 0]])


def test_fx_anchor_pegs_and_determinism() -> None:
    currencies = ["INR", "USD", "AED", "SGD", "THB", "IDR", "MYR", "LKR", "NPR", "VND", "AZN"]
    weeks = weeks_between("2022-07-04", "2027-03-29")
    fx = validate("fx_rates", generate_fx(currencies, weeks, make_rng(7)))
    assert fx.equals(generate_fx(currencies, weeks, make_rng(7)))
    assert "INR" not in set(fx["currency"])
    pivot = fx.pivot(index="week", columns="currency", values="inr_per_unit")
    np.testing.assert_array_equal(pivot["NPR"], 0.625)
    np.testing.assert_allclose(pivot["USD"] / pivot["AED"], 3.6725, rtol=1e-15)
    np.testing.assert_allclose(pivot["USD"] / pivot["AZN"], 1.70, rtol=1e-15)
    anchor = pivot.loc[pd.Timestamp("2023-01-02")]
    for name, value in {
        "USD": 82.7,
        "SGD": 61.7,
        "THB": 2.40,
        "IDR": 0.0053,
        "MYR": 18.8,
        "LKR": 0.225,
        "VND": 0.0035,
    }.items():
        assert anchor[name] == value


def test_trend_leads_lambda_and_clamps_last_week(tiny_catalog: Catalog) -> None:
    config = tiny_catalog.config.model_copy(
        update={
            "dynamics": tiny_catalog.config.dynamics.model_copy(
                update={"trend_lead_weeks": (2, 2), "trend_noise_sigma": 0.0}
            )
        }
    )
    catalog = replace(tiny_catalog, config=config)
    weeks = weeks_between("2025-01-06", "2025-02-03")
    expected = np.tile(np.arange(1, 6, dtype=np.float64), (len(catalog.products), 1))
    signals = trend_index(catalog, weeks, expected, make_rng(6))
    target = np.array([3, 4, 5, 5, 5]) * 100 / 3
    np.testing.assert_allclose(
        signals["index"].to_numpy().reshape(-1, 5), np.tile(target, (len(catalog.destinations), 1))
    )


@pytest.mark.parametrize(
    "change",
    [
        {"overdispersion_k": 0},
        {"cancel_weekly_hazard": 0.51},
        {"conv_ref_range": (0, 0.06)},
        {"markup_range": (1.0, 1.15)},
        {"shock_duration_weeks": (0, 8)},
        {"trend_lead_weeks": (6, 2)},
        {"offer_leads": (8, 8)},
        {"offer_leads": (27,)},
        {"negative_shock_multiplier": (0.8, 0.4)},
        {"price_elasticity": 0},
    ],
)
def test_invalid_dynamics(change: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        DynamicsConfig.model_validate(change)


@pytest.mark.parametrize(
    ("name", "column", "value"),
    [
        ("ground_truth_demand", "expected_demand", -1),
        ("availability", "available_units", -1),
        ("shocks", "kind", "unknown"),
        ("shocks", "multiplier", 0),
        ("shocks", "end_week", pd.Timestamp("2020-01-06")),
        ("product_params", "conv_ref", 0),
        ("product_params", "utilization", 0.96),
        ("product_params", "markup", 1),
        ("product_params", "lead_mean_weeks", 0),
        ("product_params", "price_elasticity", 1),
    ],
)
def test_new_contract_failures(
    name: str, column: str, value: object, valid_tables: dict[str, pd.DataFrame]
) -> None:
    invalid = valid_tables[name].copy()
    invalid.loc[0, column] = value
    with pytest.raises(pa.errors.SchemaErrors):
        validate(name, invalid)
