"""Joint marginal fidelity, dependence, stream isolation, currency risk and throughput."""

from time import perf_counter

import numpy as np
import pandas as pd
import pytest
from scipy.special import ndtri

from optivoyage.scenarios import FactorLoadings, QuantileMarginals, generate
from optivoyage.scenarios.marginals import DEFAULT_LEVELS


def _inputs(n: int) -> tuple[QuantileMarginals, pd.DataFrame]:
    indices = np.arange(n)
    items = pd.DataFrame(
        {
            "item_id": [f"item-{i}" for i in indices],
            "product_id": [f"product-{i}" for i in indices],
            "destination_id": (indices // 4).astype(str),
            "region": (indices // 12).astype(str),
            "currency": "INR",
            "payment_terms": "prepaid",
        }
    )
    values = np.expm1(np.log1p(50 + indices[:, None]) + 0.3 * ndtri(DEFAULT_LEVELS))
    return QuantileMarginals.from_quantiles(tuple(items["item_id"]), values=values), items


def test_marginal_fidelity_for_fifty_items() -> None:
    marginals, items = _inputs(50)
    scenarios = generate(marginals, items, FactorLoadings.default(), n_scenarios=20000, seed=809)
    empirical = np.quantile(scenarios.demand, [0.1, 0.5, 0.9], axis=0).T
    expected = marginals.values[:, [1, 3, 5]]
    assert (np.abs(empirical - expected) <= np.maximum(0.5, 0.03 * expected)).all()
    assert scenarios.demand.dtype == np.float32
    assert (scenarios.demand == np.rint(scenarios.demand)).all()
    assert scenarios.gross_demand is None


def test_empirical_normal_score_correlations_and_busy_prices() -> None:
    marginals, items = _inputs(48)
    loadings = FactorLoadings(rho_g=0.07, rho_r=0.21, rho_d=0.46)
    result = generate(marginals, items, loadings, n_scenarios=20000, seed=411)
    # These quantiles are exactly shifted lognormal, so log1p recovers scores.
    scores = (np.log1p(result.demand.astype(float)) - np.log1p(50 + np.arange(48))) / 0.3
    correlations = np.corrcoef(scores, rowvar=False)
    for a, b, expected in [(0, 1, 0.46), (0, 4, 0.21), (0, 12, 0.07)]:
        assert correlations[a, b] == pytest.approx(expected, abs=0.03)
    price_scores = np.log(result.price_multiplier) / 0.05
    assert np.corrcoef(scores.ravel(), price_scores.ravel())[0, 1] == pytest.approx(0.3, abs=0.01)
    np.testing.assert_allclose(result.price_multiplier.mean(axis=0), 1.0, atol=0.002)
    np.testing.assert_array_equal(result.cost_multiplier, 1)


def test_determinism_cancellations_and_independent_streams() -> None:
    marginals, items = _inputs(30)
    kwargs = {"n_scenarios": 1025, "seed": 42, "retain_gross_demand": True}
    loadings = FactorLoadings.default()
    first = generate(marginals, items, loadings, **kwargs)
    repeated = generate(marginals, items.iloc[::-1], loadings, **kwargs)
    assert first.item_ids == tuple(items["item_id"])
    for name in ("demand", "gross_demand", "price_multiplier", "cost_multiplier"):
        np.testing.assert_array_equal(getattr(first, name), getattr(repeated, name))
    cancelled = generate(marginals, items, loadings, cancellation_rates=0.25, **kwargs)
    assert cancelled.gross_demand is not None
    np.testing.assert_array_equal(first.demand, cancelled.gross_demand)
    np.testing.assert_array_equal(first.price_multiplier, cancelled.price_multiplier)
    assert (cancelled.demand >= 0).all()
    assert 1 - cancelled.demand.sum() / cancelled.gross_demand.sum() == pytest.approx(
        0.25, abs=0.01
    )
    repriced = generate(marginals, items, loadings, price_sigma=0, **kwargs)
    np.testing.assert_array_equal(first.demand, repriced.demand)
    np.testing.assert_array_equal(repriced.price_multiplier, 1)
    in_sample = generate(marginals, items, loadings, n_scenarios=256, seed=771)
    out_sample = generate(marginals, items, loadings, n_scenarios=10000, seed=772)
    assert not np.array_equal(in_sample.demand, out_sample.demand[:256])
    # Remove the common item-specific location before comparing independent draws.
    location = np.log1p(50 + np.arange(30))
    in_scores = np.log1p(in_sample.demand) - location
    out_scores = np.log1p(out_sample.demand[:256]) - location
    assert abs(np.corrcoef(in_scores.ravel(), out_scores.ravel())[0, 1]) < 0.1


def _fx_history() -> pd.DataFrame:
    rng = np.random.default_rng(76)
    weeks = pd.date_range("2024-01-01", periods=105, freq="7D")
    return pd.DataFrame(
        {
            "currency": np.repeat(["USD", "AED"], len(weeks)),
            "week": np.tile(weeks, 2),
            "inr_per_unit": np.r_[
                85 * np.exp(np.r_[0, rng.normal(0, 0.01, 104).cumsum()]),
                23 * np.exp(np.r_[0, rng.normal(0, 0.02, 104).cumsum()]),
            ],
        }
    )


def test_fx_volatility_horizon_currency_coherence_and_observation_cutoff() -> None:
    marginals, items = _inputs(6)
    cutoff = pd.Timestamp("2025-12-29")
    items["currency"] = ["INR", "USD", "USD", "USD", "USD", "AED"]
    items["payment_terms"] = ["deferred", "prepaid", "deferred", "deferred", "deferred", "deferred"]
    items["decision_week"] = cutoff
    leads = np.array([4, 4, 4, 16, 0, 4])
    items["travel_week"] = cutoff + pd.to_timedelta(leads * 7, unit="D")
    history = _fx_history()
    loadings = FactorLoadings.default()
    result = generate(marginals, items, loadings, n_scenarios=30000, seed=52, fx=history)
    assert result.cost_multiplier.dtype == np.float32
    np.testing.assert_array_equal(result.cost_multiplier[:, [0, 1, 4]], 1)
    np.testing.assert_allclose(result.cost_multiplier.mean(axis=0), 1, atol=0.002)
    log_costs = np.log(result.cost_multiplier)
    usd = history.loc[history["currency"] == "USD", "inr_per_unit"].to_numpy()
    weekly = np.diff(np.log(usd)).std(ddof=1)
    assert log_costs[:, 2].std() == pytest.approx(weekly * 2, rel=0.03)
    assert log_costs[:, 3].std() == pytest.approx(weekly * 4, rel=0.03)
    assert np.corrcoef(log_costs[:, 2], log_costs[:, 3])[0, 1] > 0.99999
    assert abs(np.corrcoef(log_costs[:, 2], log_costs[:, 5])[0, 1]) < 0.03
    future = pd.DataFrame(
        {
            "currency": ["USD", "AED"],
            "week": cutoff + pd.Timedelta(weeks=1),
            "inr_per_unit": [850000, 0.0001],
        }
    )
    extended = generate(
        marginals,
        items,
        loadings,
        n_scenarios=30000,
        seed=52,
        fx=pd.concat([history, future], ignore_index=True),
    )
    np.testing.assert_array_equal(result.cost_multiplier, extended.cost_multiplier)
    np.testing.assert_array_equal(result.demand, extended.demand)
    without_fx = items.assign(payment_terms="prepaid")
    base = generate(marginals, without_fx, loadings, n_scenarios=30000, seed=52)
    np.testing.assert_array_equal(base.demand, result.demand)
    np.testing.assert_array_equal(base.price_multiplier, result.price_multiplier)
    with pytest.raises(ValueError, match="FX history"):
        generate(marginals, items, loadings, n_scenarios=2, seed=52)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"n_scenarios": 0},
        {"n_scenarios": 1.5},
        {"seed": -1},
        {"price_sigma": -0.1},
        {"cancellation_rates": [0.1, 0.2]},
        {"cancellation_rates": np.nan},
        {"cancellation_concentration": 0},
    ],
)
def test_invalid_generation_options(kwargs: dict[str, object]) -> None:
    marginals, items = _inputs(3)
    options = {"n_scenarios": 3, "seed": 1, **kwargs}
    with pytest.raises(ValueError, match=r"n_scenarios|seed|price_sigma|Cancellation"):
        generate(marginals, items, FactorLoadings.default(), **options)


def test_mismatched_items_are_rejected() -> None:
    marginals, items = _inputs(3)
    items.loc[0, "item_id"] = "missing"
    with pytest.raises(ValueError, match="match marginal"):
        generate(marginals, items, FactorLoadings.default(), n_scenarios=2, seed=0)


@pytest.mark.slow
def test_scenario_performance_and_array_memory() -> None:
    marginals, items = _inputs(1000)
    started = perf_counter()
    result = generate(
        marginals,
        items,
        FactorLoadings.default(),
        n_scenarios=10000,
        seed=62,
        retain_gross_demand=True,
    )
    seconds = perf_counter() - started
    assert result.gross_demand is not None
    arrays = (result.demand, result.gross_demand, result.price_multiplier, result.cost_multiplier)
    assert all(array.shape == (10000, 1000) and array.dtype == np.float32 for array in arrays)
    assert sum(array.nbytes for array in arrays) < 200_000_000
    assert seconds < 2.0, f"Scenario generation took {seconds:.3f}s"
