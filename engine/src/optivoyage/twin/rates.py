"""Market quotes, TBO relative prices and supplier offer series."""

import numpy as np
import numpy.typing as npt
import pandas as pd
from scipy.special import expit

from optivoyage.config import DynamicsConfig
from optivoyage.twin.catalog import Catalog
from optivoyage.twin.demand import DemandSurface, FloatArray


def firm_inventory_weight(pressure: FloatArray, dynamics: DynamicsConfig) -> FloatArray:
    """Map observed on-books/profile occupancy [product, week] to weights in [0, 1]."""
    return np.asarray(
        np.clip(
            (pressure - dynamics.booking_pressure_soft)
            / (dynamics.booking_pressure_firm - dynamics.booking_pressure_soft),
            0.0,
            1.0,
        ),
        dtype=np.float64,
    )


def market_rates(
    base_rates: FloatArray,
    surface: DemandSurface,
    lead: int,
    fx_ratio: FloatArray,
    dynamics: DynamicsConfig,
    rng: np.random.Generator,
    booking_pressure: FloatArray,
) -> FloatArray:
    """Return INR quotes [product, week], using opening booking pressure, never future demand."""
    firm = firm_inventory_weight(booking_pressure, dynamics)
    premium = (
        1
        + firm * dynamics.last_minute_premium * np.exp(-lead / dynamics.last_minute_tau_weeks)
        - (1 - firm) * dynamics.distressed_discount * np.exp(-lead / dynamics.distressed_tau_weeks)
    )
    early = 1 - dynamics.early_bird_discount if lead > 12 else 1.0
    return np.asarray(
        np.maximum(
            1.0,
            np.rint(
                base_rates[:, None]
                * surface.seasonality**dynamics.season_price_exponent
                * surface.events**dynamics.event_price_exponent
                * premium
                * early
                * fx_ratio
                * rng.lognormal(sigma=dynamics.rate_noise_sigma, size=surface.expected.shape)
            ),
        ),
        dtype=np.float64,
    )


def selling_prices(
    rates: FloatArray, parameters: pd.DataFrame, rng: np.random.Generator
) -> tuple[FloatArray, FloatArray]:
    """Return INR selling prices and conversion probabilities [product, week] from relative markup."""
    relative = parameters["markup"].to_numpy()[:, None] * rng.lognormal(
        sigma=0.03, size=rates.shape
    )
    conversion = (
        parameters["conv_ref"].to_numpy()[:, None]
        * 2
        * expit(parameters["price_elasticity"].to_numpy()[:, None] * (relative / 1.10 - 1))
    )
    return (
        np.asarray(rates * relative, dtype=np.float64),
        np.asarray(np.clip(conversion, 0.0, 1.0), dtype=np.float64),
    )


def allotment_offers(
    catalog: Catalog,
    weeks: pd.DatetimeIndex,
    surface: DemandSurface,
    quotes: dict[int, FloatArray],
    rng: np.random.Generator,
    booking_pressure: dict[int, FloatArray],
    *,
    offer_leads: tuple[int, ...] | None = None,
    record_products: npt.NDArray[np.bool_] | None = None,
) -> pd.DataFrame:
    """Emit alternative lot-rounded offer snapshots, with sparser, deeper soft late inventory.

    Quotes and opening booking pressure share the same lead; future demand is
    never read. Supplier limits are alternative allocations, not additive units.
    """
    dynamics, products = catalog.config.dynamics, catalog.products
    leads = sorted(dynamics.offer_leads if offer_leads is None else offer_leads, reverse=True)
    peak = surface.seasonality * surface.events >= 1.2
    selected = rng.random(peak.shape) < np.where(
        peak, dynamics.offer_probability_peak, dynamics.offer_probability_offpeak
    )
    discount = rng.uniform(*dynamics.allotment_discount_range, size=peak.shape)
    discount -= np.where(peak, dynamics.peak_discount_cut, 0.0)
    share = rng.uniform(*dynamics.first_offer_share_range, size=peak.shape)
    terms = catalog.suppliers.set_index("supplier_id").loc[products["supplier_id"]]
    lots = products["lot_size"].to_numpy(dtype=np.int64)
    capacities = products["capacity"].to_numpy(dtype=np.int64)
    frames: list[pd.DataFrame] = []
    for number, lead in enumerate(leads):
        late = lead <= dynamics.late_offer_max_lead
        soft = 1 - firm_inventory_weight(booking_pressure[lead], dynamics)
        if late:
            probability = dynamics.late_offer_probability_firm + soft * (
                dynamics.late_offer_probability_soft - dynamics.late_offer_probability_firm
            )
            offered = rng.random(peak.shape) < probability
        else:
            offered = selected
        if record_products is not None:
            offered = offered & record_products[:, None]
        p, w = np.nonzero(offered)
        progress = (leads[0] - lead) / max(1, leads[0])
        effective = (
            np.maximum(dynamics.allotment_discount_floor, discount)
            + dynamics.offer_soft_discount_extra * soft * progress
        )
        if late:
            effective += dynamics.late_offer_discount_extra * soft
        np.minimum(effective, dynamics.allotment_discount_cap, out=effective)
        units = (
            np.maximum(
                1,
                np.rint(
                    capacities[:, None]
                    * share
                    * dynamics.offer_share_decay**number
                    * (dynamics.late_offer_share if late else 1.0)
                    / lots[:, None]
                ),
            ).astype(np.int64)
            * lots[:, None]
        )
        units = np.minimum(units, (capacities // lots * lots)[:, None])
        ids = pd.Series(products["product_id"].to_numpy()[p], dtype="str")
        frames.append(
            pd.DataFrame(
                {
                    "offer_id": ids + "-" + pd.Series(weeks[w].strftime("%Y%m%d")) + f"-l{lead}",
                    "product_id": ids,
                    "travel_week": weeks.to_numpy()[w],
                    "offer_week": weeks.to_numpy()[w] - np.timedelta64(7 * lead, "D"),
                    "unit_cost": (quotes[lead] * (1 - effective))[p, w],
                    "block_size": (lots * 2)[p],
                    "min_units": products["min_units"].to_numpy(dtype=np.int64)[p],
                    "available_units": units[p, w],
                    "release_days": terms["release_days"].to_numpy(dtype=np.int64)[p],
                    "refund_share": terms["refund_share"].to_numpy(dtype=np.float64)[p],
                }
            )
        )
    columns = [
        "offer_id",
        "product_id",
        "travel_week",
        "offer_week",
        "unit_cost",
        "block_size",
        "min_units",
        "available_units",
        "release_days",
        "refund_share",
    ]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=columns)
