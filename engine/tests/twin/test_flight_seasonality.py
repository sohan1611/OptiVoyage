"""DGCA domestic flight shape, annual expected volume and unaffected demand streams."""

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from optivoyage.config import DynamicsConfig, SimulationConfig, config_hash, load_preset
from optivoyage.domain.time import weeks_between
from optivoyage.twin.catalog import Catalog, build_catalog
from optivoyage.twin.demand import build_demand, generate_shocks, product_parameters
from optivoyage.twin.seasonality import calibrate_flight_demand
from optivoyage.utils.rng import make_rng, spawn


@pytest.mark.parametrize(
    "values",
    [(1.0,) * 11, (1.0,) * 13, (0.0,) * 12, (-1.0,) * 12, (np.nan,) * 12, (np.inf,) * 12],
)
def test_monthly_factors_require_twelve_finite_positive_values(values: tuple[float, ...]) -> None:
    with pytest.raises(ValidationError):
        DynamicsConfig(domestic_flight_monthly_multipliers=values)


def test_calibration_fingerprint_separates_regenerated_and_legacy_presets() -> None:
    calibrated = load_preset("small")
    legacy_payload = calibrated.model_dump(mode="json")
    del legacy_payload["dynamics"]["domestic_flight_monthly_multipliers"]
    legacy = SimulationConfig.model_validate(legacy_payload)
    assert legacy.dynamics.domestic_flight_monthly_multipliers == (1.0,) * 12
    # Keep previously generated manifests readable by their original fingerprint.
    assert config_hash(legacy) == "77e915b8fd84"
    assert config_hash(calibrated) != config_hash(legacy)


def test_month_boundary_day_weights_and_partial_year_volume() -> None:
    weeks = pd.DatetimeIndex(["2023-12-25", "2024-01-22", "2024-01-29", "2025-07-07"])
    expected = np.array([[70.0, 140.0, 210.0, 280.0], [0.0, 0.0, 0.0, 0.0]])
    multipliers = (2.0, 4.0) + (1.0,) * 10
    adjusted = calibrate_flight_demand(expected, weeks, multipliers)
    # Jan 29-Feb 4 contains three January days and four February days.
    assert adjusted[0, 2] / adjusted[0, 1] == pytest.approx((210 / 140) * (3 * 2 + 4 * 4) / 7 / 2)
    for year in weeks.year.unique():
        mask = weeks.year == year
        np.testing.assert_allclose(adjusted[:, mask].sum(axis=1), expected[:, mask].sum(axis=1))
    np.testing.assert_array_equal(adjusted[1], 0.0)
    np.testing.assert_array_equal(calibrate_flight_demand(expected, weeks, (1.0,) * 12), expected)
    assert calibrate_flight_demand(np.empty((0, 4)), weeks, multipliers).shape == (0, 4)


def test_only_domestic_flight_expected_shape_changes(tiny_catalog: Catalog) -> None:
    weeks = weeks_between("2023-12-25", "2026-02-02")
    parameters = product_parameters(tiny_catalog, make_rng(11))
    shocks = generate_shocks(tiny_catalog.config, tiny_catalog.destinations, weeks, make_rng(12))
    uncalibrated_config = tiny_catalog.config.model_copy(
        update={
            "dynamics": tiny_catalog.config.dynamics.model_copy(
                update={"domestic_flight_monthly_multipliers": (1.0,) * 12}
            )
        }
    )
    original = build_demand(
        replace(tiny_catalog, config=uncalibrated_config), weeks, parameters, shocks, make_rng(13)
    )
    calibrated = build_demand(tiny_catalog, weeks, parameters, shocks, make_rng(13))
    attributes = tiny_catalog.products.merge(tiny_catalog.destinations, on="destination_id")
    flight = (attributes["kind"].eq("flight_block") & ~attributes["is_international"]).to_numpy()
    assert flight.any()
    assert (~flight).any()
    np.testing.assert_array_equal(calibrated.expected[~flight], original.expected[~flight])
    np.testing.assert_array_equal(calibrated.intensity[~flight], original.intensity[~flight])
    assert not np.array_equal(calibrated.expected[flight], original.expected[flight])
    for year in weeks.year.unique():
        mask = weeks.year == year
        np.testing.assert_allclose(
            calibrated.expected[:, mask].sum(axis=1),
            original.expected[:, mask].sum(axis=1),
            rtol=1e-14,
        )
    np.testing.assert_allclose(
        calibrated.intensity / calibrated.expected,
        original.intensity / original.expected,
        rtol=1e-14,
    )
    for field in ("seasonality", "events", "lead_scale", "lead_normalizer"):
        np.testing.assert_array_equal(getattr(calibrated, field), getattr(original, field))


def test_small_domestic_flights_fit_dgca_monthly_index() -> None:
    # DGCA complete non-COVID years 2019 and 2022-25; see data/mappings/dgca.md.
    real_index = np.array(
        [
            0.9376739161333933,
            0.9203307364450289,
            1.0110272329585641,
            0.9939647086115526,
            1.0419515050182537,
            0.9938906216187208,
            0.9523213848621298,
            0.9707062762259355,
            0.9620209143589517,
            1.0311912104935923,
            1.0748523406404988,
            1.1100691526333784,
        ]
    )
    config = load_preset("small")
    catalog = build_catalog(config)
    weeks = weeks_between(config.history_start, config.horizon_end)
    streams = spawn(make_rng(config.seed), 11)
    parameters = product_parameters(catalog, streams[10])
    shocks = generate_shocks(config, catalog.destinations, weeks, streams[0])
    surface = build_demand(catalog, weeks, parameters, shocks, streams[1])
    destinations = catalog.destinations.set_index("destination_id")
    flight = catalog.products["kind"].eq("flight_block") & ~catalog.products["destination_id"].map(
        destinations["is_international"]
    )
    days = pd.DatetimeIndex(np.repeat(weeks.to_numpy(), 7)) + pd.to_timedelta(
        np.tile(np.arange(7), len(weeks)), unit="D"
    )
    daily = pd.Series(np.repeat(surface.expected[flight].sum(axis=0) / 7, 7), index=days)
    monthly = daily.resample("MS").sum().loc["2024":"2026"]
    annual_indices = monthly / monthly.groupby(monthly.index.year).transform("mean")
    twin_index = annual_indices.groupby(annual_indices.index.month).mean().to_numpy()
    twin_index = twin_index / twin_index.mean()
    correlation = float(np.corrcoef(real_index, twin_index)[0, 1])
    mad = float(np.abs(real_index - twin_index).mean())
    assert correlation >= 0.9
    # Domestic-only DGCA calibration replaces the 0.6028 / 0.19234 seasonal fit.
    assert correlation == pytest.approx(0.9894161, abs=1e-6)
    assert mad == pytest.approx(0.00822883, abs=1e-6)
