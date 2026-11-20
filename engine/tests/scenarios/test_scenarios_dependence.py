"""Pairwise-complete PIT fitting, lead isolation and nested variance constraints."""

import numpy as np
import pandas as pd
import pytest
from scipy.special import ndtr

from optivoyage.scenarios import FactorLoadings, fit_loadings


def test_recover_loadings_from_pit_with_missing_observations_and_repeated_origins() -> None:
    rng = np.random.default_rng(751)
    weeks, products = 3000, 90
    region = np.repeat(np.arange(6), 15)
    destination = np.repeat(np.arange(18), 5)
    known = FactorLoadings(rho_g=0.08, rho_r=0.22, rho_d=0.48)
    z = known.residual * rng.standard_normal((weeks, products))
    z += known.a_g * rng.standard_normal((weeks, 1))
    z += known.a_r * rng.standard_normal((weeks, 6))[:, region]
    z += known.a_d * rng.standard_normal((weeks, 18))[:, destination]
    scores = ndtr(z)
    scores[rng.random(scores.shape) < 0.15] = np.nan
    items = pd.DataFrame(
        {
            "product_id": [f"p{i}" for i in range(products)],
            "destination_id": destination.astype(str),
            "region": region.astype(str),
        }
    )
    pit = pd.DataFrame(
        {
            "product_id": np.tile(items["product_id"], weeks),
            "stay_week": np.repeat(pd.date_range("2020-01-06", periods=weeks, freq="7D"), products),
            "decision_lead": 4,
            "pit": scores.ravel(),
            "origin": pd.Timestamp("2019-12-02"),
        }
    )
    # Fewer observations at a different lead must not become additional paired weeks.
    other_lead = pit.iloc[:10000].assign(decision_lead=8, pit=rng.random(10000))
    stale = pit.assign(origin=pd.Timestamp("2019-11-25"), pit=0.5)
    fitted = fit_loadings(pd.concat([pit, other_lead, stale], ignore_index=True), items)
    np.testing.assert_allclose(
        [fitted.rho_g, fitted.rho_r, fitted.rho_d],
        [known.rho_g, known.rho_r, known.rho_d],
        atol=0.05,
    )
    assert fitted.decision_lead == 4
    assert not fitted.used_default
    assert fitted.pairs_d == 18 * 10
    assert fitted.pairs_r == 6 * 75
    assert fitted.pairs_g == 15 * 225
    clean = fit_loadings(pit, items)
    assert fitted == clean


def test_pairwise_complete_correlations_and_endpoint_pits() -> None:
    rng = np.random.default_rng(94)
    products = 72
    observations = rng.uniform(0.01, 0.99, (30, products))
    observations[:5, :10] = np.nan
    observations[0, -2:] = [0, 1]
    items = pd.DataFrame(
        {
            "product_id": [f"p{i}" for i in range(products)],
            "destination_id": np.repeat(np.arange(12), 6),
            "region": np.repeat(np.arange(4), 18),
        }
    )
    pit = pd.DataFrame(
        {
            "product_id": np.tile(items["product_id"], 30),
            "stay_week": np.repeat(np.arange(30), products),
            "decision_lead": 1,
            "pit": observations.ravel(),
        }
    )
    fitted = fit_loadings(pit, items)
    assert not fitted.used_default
    assert fitted.pairs_g + fitted.pairs_r + fitted.pairs_d == products * (products - 1) // 2
    # A constant product contributes no valid correlations despite having observations.
    pit.loc[pit["product_id"] == "p0", "pit"] = 0.5
    reduced = fit_loadings(pit, items)
    assert (
        reduced.pairs_g + reduced.pairs_r + reduced.pairs_d == (products - 1) * (products - 2) // 2
    )


def test_sparse_data_falls_back_with_pair_counts_and_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    items = pd.DataFrame(
        {"product_id": ["a", "b"], "destination_id": ["d", "d"], "region": ["r", "r"]}
    )
    pit = pd.DataFrame(
        {
            "product_id": ["a", "b"] * 4,
            "stay_week": np.repeat(np.arange(4), 2),
            "decision_lead": 4,
            "pit": [0.1, 0.2, 0.3, 0.25, 0.4, 0.5, 0.8, 0.7],
        }
    )
    fitted = fit_loadings(pit, items)
    assert fitted.used_default
    assert (fitted.rho_g, fitted.rho_r, fitted.rho_d) == (0.05, 0.15, 0.35)
    assert (fitted.pairs_g, fitted.pairs_r, fitted.pairs_d) == (0, 0, 1)
    assert "Insufficient PIT pairs" in caplog.text
    assert fit_loadings(pd.DataFrame(), items) == FactorLoadings.default()


def test_factor_projection_and_invalid_metadata() -> None:
    projected = FactorLoadings(rho_g=0.9, rho_r=-0.5, rho_d=0.99)
    variances = np.array([projected.a_g, projected.a_r, projected.a_d]) ** 2
    assert (variances >= 0).all()
    assert variances.sum() == pytest.approx(0.95)
    assert projected.residual**2 == pytest.approx(0.05)
    with pytest.raises(ValueError, match="correlations"):
        FactorLoadings(rho_d=np.nan)
    with pytest.raises(ValueError, match="PIT data"):
        fit_loadings(pd.DataFrame({"pit": [0.5]}), pd.DataFrame())
