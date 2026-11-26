"""Hidden demand surfaces, scoped calendar pressure and destination shocks."""

from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
import pandas as pd
from scipy.special import gammainc

from optivoyage.config import DynamicsConfig, SimulationConfig
from optivoyage.domain.enums import ProductKind
from optivoyage.domain.time import week_start
from optivoyage.twin.catalog import Catalog
from optivoyage.twin.seasonality import calibrate_flight_demand, weekly_seasonality

type FloatArray = npt.NDArray[np.float64]


@dataclass(frozen=True, slots=True)
class DemandSurface:
    """Dimensionless pressures and unit demand arrays, all shaped [product, stay week]."""

    seasonality: FloatArray
    events: FloatArray
    expected: FloatArray
    intensity: FloatArray
    lead_scale: FloatArray
    lead_normalizer: FloatArray

    def select_products(self, selected: npt.NDArray[np.bool_]) -> "DemandSurface":
        """Select product rows across every stay week."""
        return DemandSurface(
            self.seasonality[selected],
            self.events[selected],
            self.expected[selected],
            self.intensity[selected],
            self.lead_scale[selected],
            self.lead_normalizer[selected],
        )


def product_parameters(catalog: Catalog, rng: np.random.Generator) -> pd.DataFrame:
    """Draw one hidden parameter row per product; lead means are in weeks, rates fractional."""
    dynamics = catalog.config.dynamics
    destinations = catalog.destinations.set_index("destination_id")
    attributes = destinations.loc[catalog.products["destination_id"]].reset_index()
    count = len(attributes)
    relative = attributes["demand_index"].to_numpy(dtype=np.float64) / float(
        destinations["demand_index"].mean()
    )
    utilization = np.clip(
        rng.normal(dynamics.utilization_mean * relative**0.3, dynamics.utilization_sd), 0.35, 0.95
    )
    lead_mean = np.where(
        attributes["is_international"].to_numpy(dtype=bool),
        dynamics.lead_mean_weeks_international,
        np.where(
            attributes["dest_type"].to_numpy() == "city",
            dynamics.lead_mean_weeks_city,
            dynamics.lead_mean_weeks_leisure,
        ),
    )
    return pd.DataFrame(
        {
            "product_id": catalog.products["product_id"].to_numpy(),
            "utilization": utilization,
            "conv_ref": rng.uniform(*dynamics.conv_ref_range, size=count),
            "markup": rng.uniform(*dynamics.markup_range, size=count),
            "lead_mean_weeks": lead_mean,
            "price_elasticity": np.full(count, dynamics.price_elasticity),
        }
    )


def generate_shocks(
    config: SimulationConfig,
    destinations: pd.DataFrame,
    weeks: pd.DatetimeIndex,
    rng: np.random.Generator,
) -> pd.DataFrame:
    """Draw catalog-wide Poisson shocks with inclusive Monday windows and positive multipliers."""
    dynamics = config.dynamics
    years = len(weeks) * 7 / 365.25
    count = int(rng.poisson(dynamics.shock_rate_per_year * years))
    starts = rng.integers(len(weeks), size=count)
    durations = rng.integers(*_inclusive(dynamics.shock_duration_weeks), size=count)
    negative = rng.random(count) < dynamics.negative_shock_share
    return pd.DataFrame(
        {
            "shock_id": pd.Series(np.arange(count)).astype(str).radd("shock-"),
            "destination_id": rng.choice(destinations["destination_id"].to_numpy(), size=count),
            "start_week": weeks.to_numpy()[starts],
            "end_week": weeks.to_numpy()[starts] + (durations - 1) * np.timedelta64(7, "D"),
            "kind": np.where(negative, "negative", "positive"),
            "multiplier": np.where(
                negative,
                rng.uniform(*dynamics.negative_shock_multiplier, size=count),
                rng.uniform(*dynamics.positive_shock_multiplier, size=count),
            ),
        }
    )


def _inclusive(bounds: tuple[int, int]) -> tuple[int, int]:
    return bounds[0], bounds[1] + 1


def event_pressure(catalog: Catalog, weeks: pd.DatetimeIndex) -> FloatArray:
    """Return [destination, week] factors using inclusive day overlaps and all/region/local scopes."""
    destinations, events = catalog.destinations, catalog.calendar_events
    first = weeks.to_numpy(dtype="datetime64[ns]")
    starts = events["start_date"].to_numpy(dtype="datetime64[ns]")
    ends = events["end_date"].to_numpy(dtype="datetime64[ns]") + np.timedelta64(1, "D")
    overlap = np.clip(
        (
            np.minimum(first[None, :] + np.timedelta64(7, "D"), ends[:, None])
            - np.maximum(first[None, :], starts[:, None])
        )
        / np.timedelta64(7, "D"),
        0.0,
        1.0,
    )
    scope = events["scope"].to_numpy()
    target = events["scope_value"].fillna("").to_numpy()
    applies = (
        (scope[None, :] == "all")
        | (
            (scope[None, :] == "region")
            & (destinations["region"].to_numpy()[:, None] == target[None, :])
        )
        | (
            (scope[None, :] == "destination")
            & (destinations["destination_id"].to_numpy()[:, None] == target[None, :])
        )
    )
    return np.asarray(
        np.maximum(0.05, 1.0 + applies @ (events["intensity"].to_numpy()[:, None] * overlap)),
        dtype=np.float64,
    )


def build_demand(
    catalog: Catalog,
    weeks: pd.DatetimeIndex,
    parameters: pd.DataFrame,
    shocks: pd.DataFrame,
    rng: np.random.Generator,
) -> DemandSurface:
    """Construct lambda and gamma-mixed unit intensities [product, week], before capacity limits."""
    config, dynamics = catalog.config, catalog.config.dynamics
    destinations = catalog.destinations
    destination_index = pd.Index(destinations["destination_id"])
    product_dest = destination_index.get_indexer(catalog.products["destination_id"])
    # Profile and destination loops are dimension-sized, never loops over fact rows.
    seasonal = np.stack(
        [weekly_seasonality(str(profile), weeks) for profile in destinations["seasonality_profile"]]
    )[product_dest]
    events = event_pressure(catalog, weeks)[product_dest]
    active = (weeks.to_numpy()[None, :] >= shocks["start_week"].to_numpy()[:, None]) & (
        weeks.to_numpy()[None, :] <= shocks["end_week"].to_numpy()[:, None]
    )
    shock_dest = (
        destinations["destination_id"].to_numpy()[:, None]
        == shocks["destination_id"].to_numpy()[None, :]
    )
    shock_factor = np.exp(shock_dest @ (np.log(shocks["multiplier"].to_numpy())[:, None] * active))
    years = np.asarray((weeks - week_start(config.history_start)).days, dtype=np.float64) / 365.25
    growth = destinations["growth_rate"].to_numpy(dtype=np.float64)[product_dest, None]
    expected = (
        catalog.products["capacity"].to_numpy(dtype=np.float64)[:, None]
        * parameters["utilization"].to_numpy()[:, None]
        * seasonal
        * events
        * (1.0 + growth) ** years[None, :]
        * shock_factor[product_dest]
        * config.demand_scale
    )
    domestic_flights = (
        catalog.products["kind"].eq(ProductKind.FLIGHT_BLOCK).to_numpy()
        & ~destinations["is_international"].to_numpy(dtype=bool)[product_dest]
    )
    expected[domestic_flights] = calibrate_flight_demand(
        expected[domestic_flights], weeks, dynamics.domestic_flight_monthly_multipliers
    )
    intensity = expected * rng.gamma(
        dynamics.overdispersion_k, 1 / dynamics.overdispersion_k, size=expected.shape
    )
    mean = parameters["lead_mean_weeks"].to_numpy()[:, None] * np.where(
        seasonal * events >= 1.3, dynamics.peak_lead_stretch, 1.0
    )
    scale = mean / dynamics.lead_shape
    normalizer = np.asarray(
        gammainc(dynamics.lead_shape, (dynamics.max_lead_weeks + 0.5) / scale), dtype=np.float64
    )
    return DemandSurface(seasonal, events, expected, intensity, scale, normalizer)


def lead_probability(surface: DemandSurface, lead: int, dynamics: DynamicsConfig) -> FloatArray:
    """Return normalized gamma mass [product, week] in the half-week bin centered at integer lead."""
    upper = gammainc(dynamics.lead_shape, (lead + 0.5) / surface.lead_scale)
    lower = gammainc(dynamics.lead_shape, max(0.0, lead - 0.5) / surface.lead_scale)
    return np.asarray((upper - lower) / surface.lead_normalizer, dtype=np.float64)
