"""Capacity-constrained sequential bookings with cancellations returning units each lead."""

from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
import pandas as pd

from optivoyage.config import DynamicsConfig
from optivoyage.twin.catalog import Catalog
from optivoyage.twin.demand import DemandSurface, FloatArray, lead_probability
from optivoyage.twin.rates import market_rates, selling_prices

type IntArray = npt.NDArray[np.int64]


@dataclass(frozen=True, slots=True)
class BookingStreams:
    """Independent search, conversion, cancellation, market quote and selling-price streams."""

    searches: np.random.Generator
    bookings: np.random.Generator
    cancellations: np.random.Generator
    rates: np.random.Generator
    selling: np.random.Generator


@dataclass(frozen=True, slots=True)
class BookingResult:
    """Lead facts, unconstrained units, and offer-lead quotes with opening booking pressure."""

    tables: dict[str, pd.DataFrame]
    true_demand: IntArray
    expected_demand: FloatArray
    offer_quotes: dict[int, FloatArray]
    offer_pressure: dict[int, FloatArray]


def booking_step(
    searches: IntArray,
    conversion: FloatArray,
    availability: IntArray,
    net_on_books: IntArray,
    lead: int,
    dynamics: DynamicsConfig,
    booking_rng: np.random.Generator,
    cancellation_rng: np.random.Generator,
) -> tuple[IntArray, IntArray, IntArray, IntArray, IntArray]:
    """Advance one lead over [product, week] arrays; cancellations follow accepted bookings.

    Returns accepted units, cancelled units, sold-out searches, potential units and
    closing net units. A partially filled step attributes only rejected searches
    to sell-out; a step already full attributes every search to sell-out.
    """
    potential = np.asarray(booking_rng.binomial(searches, conversion), dtype=np.int64)
    available = np.maximum(availability - net_on_books, 0)
    accepted = np.minimum(potential, available)
    rejected_share = np.divide(
        potential - accepted,
        potential,
        out=np.zeros(potential.shape, dtype=np.float64),
        where=potential > 0,
    )
    sold_out = np.where(available <= 0, searches, np.rint(searches * rejected_share)).astype(
        np.int64
    )
    before_cancels = net_on_books + accepted
    hazard = dynamics.cancel_weekly_hazard * (2 if lead <= 1 else 1)
    cancelled = np.asarray(cancellation_rng.binomial(before_cancels, hazard), dtype=np.int64)
    return accepted, cancelled, sold_out, potential, before_cancels - cancelled


def simulate_bookings(
    catalog: Catalog,
    weeks: pd.DatetimeIndex,
    surface: DemandSurface,
    parameters: pd.DataFrame,
    availability: IntArray,
    quote_fx: FloatArray,
    streams: BookingStreams,
    *,
    lead_weights: FloatArray | None = None,
    offer_leads: tuple[int, ...] | None = None,
    record_products: npt.NDArray[np.bool_] | None = None,
) -> BookingResult:
    """Simulate descending leads while optionally materializing only selected product rows."""
    dynamics, products = catalog.config.dynamics, catalog.products
    shape = surface.expected.shape
    net = np.zeros(shape, dtype=np.int64)
    true_demand = np.zeros(shape, dtype=np.int64)
    expected_demand = np.zeros(shape, dtype=np.float64)
    frames: dict[str, list[pd.DataFrame]] = {
        name: [] for name in ("searches", "bookings", "cancellations", "rate_quotes")
    }
    recorded = slice(None) if record_products is None else record_products
    ids = np.repeat(products["product_id"].to_numpy()[recorded], len(weeks))
    stays = np.tile(weeks.to_numpy(), len(ids) // len(weeks))
    base_rates = products["base_rate"].to_numpy(dtype=np.float64)
    conv_ref = parameters["conv_ref"].to_numpy(dtype=np.float64)[:, None]
    offer_quotes: dict[int, FloatArray] = {}
    offer_pressure: dict[int, FloatArray] = {}
    booked_share = np.zeros(shape, dtype=np.float64)
    max_lead = dynamics.max_lead_weeks if lead_weights is None else len(lead_weights) - 1
    schedule = dynamics.offer_leads if offer_leads is None else offer_leads
    quote_offset = quote_fx.shape[1] - len(weeks)
    for lead in range(max_lead, -1, -1):
        # A full-occupancy prior prevents sparse early exposure from implying distress.
        # Only opening on-books and the elapsed booking profile inform this lead.
        expected_on_books = availability * booked_share + dynamics.booking_pressure_prior_units
        pressure = np.divide(
            net + dynamics.booking_pressure_prior_units,
            expected_on_books,
            out=np.ones(shape, dtype=np.float64),
            where=expected_on_books > 0.01,
        )
        start = quote_offset - lead
        fx = quote_fx[:, start : start + len(weeks)]
        rates = market_rates(base_rates, surface, lead, fx, dynamics, streams.rates, pressure)
        if lead in schedule:
            offer_quotes[lead] = rates
            offer_pressure[lead] = pressure
        prices, conversion = selling_prices(rates, parameters, streams.selling)
        probability = (
            lead_probability(surface, lead, dynamics)
            if lead_weights is None
            else lead_weights[lead]
        )
        mass = surface.intensity * probability
        searches = np.asarray(streams.searches.poisson(mass / conv_ref), dtype=np.int64)
        accepted, cancelled, sold_out, potential, net = booking_step(
            searches,
            conversion,
            availability,
            net,
            lead,
            dynamics,
            streams.bookings,
            streams.cancellations,
        )
        hazard = dynamics.cancel_weekly_hazard * (2 if lead <= 1 else 1)
        booked_share = (booked_share + probability) * (1 - hazard)
        true_demand += potential
        # E[true_demand] given the simulated prices, before capacity limits.
        expected_demand += mass * conversion / conv_ref
        event = stays - np.timedelta64(lead * 7, "D")
        frames["searches"].append(
            pd.DataFrame(
                {
                    "product_id": ids,
                    "search_week": event,
                    "stay_week": stays,
                    "searches": searches[recorded].ravel(),
                    "sold_out_searches": sold_out[recorded].ravel(),
                }
            )
        )
        frames["bookings"].append(
            pd.DataFrame(
                {
                    "product_id": ids,
                    "booking_week": event,
                    "stay_week": stays,
                    "units": accepted[recorded].ravel(),
                    "avg_price": prices[recorded].ravel(),
                }
            )
        )
        cancelled_units = cancelled[recorded].ravel()
        positive = cancelled_units > 0
        frames["cancellations"].append(
            pd.DataFrame(
                {
                    "product_id": ids[positive],
                    "cancel_week": event[positive],
                    "stay_week": stays[positive],
                    "units": cancelled_units[positive],
                }
            )
        )
        frames["rate_quotes"].append(
            pd.DataFrame(
                {
                    "product_id": ids,
                    "quote_week": event,
                    "stay_week": stays,
                    "market_rate": rates[recorded].ravel(),
                }
            )
        )
    return BookingResult(
        {name: pd.concat(parts, ignore_index=True) for name, parts in frames.items()},
        true_demand,
        expected_demand,
        offer_quotes,
        offer_pressure,
    )
