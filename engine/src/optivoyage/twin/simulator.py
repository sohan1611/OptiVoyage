"""Deterministic Market Twin orchestration and strict as-of information partitioning."""

from dataclasses import dataclass, replace

import numpy as np
import pandas as pd

from optivoyage.config import SimulationConfig
from optivoyage.contracts import validate
from optivoyage.domain.time import week_start, weeks_between
from optivoyage.twin.booking import BookingStreams, simulate_bookings
from optivoyage.twin.catalog import Catalog, build_catalog
from optivoyage.twin.demand import FloatArray, build_demand, generate_shocks, product_parameters
from optivoyage.twin.fx import generate_fx
from optivoyage.twin.rates import allotment_offers
from optivoyage.twin.signals import trend_index
from optivoyage.utils.rng import make_rng, spawn

EVENT_WEEKS = {
    "searches": "search_week",
    "bookings": "booking_week",
    "cancellations": "cancel_week",
    "rate_quotes": "quote_week",
    "allotment_offers": "offer_week",
    "fx_rates": "week",
    "trend_index": "week",
}


@dataclass(frozen=True, slots=True)
class TwinOutput:
    """Validated observed facts, future facts and hidden ground truth for one explicit config."""

    config: SimulationConfig
    catalog: Catalog
    observed: dict[str, pd.DataFrame]
    hidden: dict[str, pd.DataFrame]

    def summary(self) -> dict[str, float]:
        """Return row counts, observed funnel/rate diagnostics and hidden unit-capacity ratios."""
        counts = {name: float(len(frame)) for name, frame in (self.observed | self.hidden).items()}
        searches, bookings = self.observed["searches"], self.observed["bookings"]
        total_searches, total_bookings = (
            float(searches["searches"].sum()),
            float(bookings["units"].sum()),
        )
        sold_out = searches.groupby(["product_id", "stay_week"], sort=False)[
            "sold_out_searches"
        ].max()
        rates = self.observed["rate_quotes"]
        lead = (rates["stay_week"] - rates["quote_week"]).dt.days // 7
        keys = ["product_id", "stay_week"]
        late = rates.loc[lead <= 1].groupby(keys, sort=False)["market_rate"].mean()
        early = rates.loc[lead >= 12].groupby(keys, sort=False)["market_rate"].mean()
        premium = (late / early - 1).dropna()
        final = rates.loc[lead == 0].set_index(keys)["market_rate"]
        eight_week = rates.loc[lead == 8].set_index(keys)["market_rate"].reindex(final.index)
        matched = eight_week.notna()
        capacity = self.hidden["ground_truth_demand"].merge(
            self.hidden["availability"], on=keys, validate="one_to_one"
        )
        demand_ratio = capacity["expected_demand"] / capacity["available_units"].replace(0, np.nan)
        return counts | {
            "look_to_book": total_bookings / total_searches if total_searches else 0.0,
            "sell_out_share": float((sold_out > 0).mean()) if len(sold_out) else 0.0,
            "cancellation_rate": (
                float(self.observed["cancellations"]["units"].sum()) / total_bookings
                if total_bookings
                else 0.0
            ),
            "mean_last_minute_premium": float(premium.mean()) if len(premium) else 0.0,
            "final_rate_below_8_week_share": (
                float((final[matched] < eight_week[matched]).mean()) if matched.any() else 0.0
            ),
            "expected_demand_to_availability_median": float(demand_ratio.median()),
            "expected_demand_to_availability_p10": float(demand_ratio.quantile(0.1)),
            "expected_demand_to_availability_p90": float(demand_ratio.quantile(0.9)),
        }


def _quote_fx(catalog: Catalog, fx: pd.DataFrame, quote_weeks: pd.DatetimeIndex) -> FloatArray:
    currencies = (
        catalog.destinations.set_index("destination_id")
        .loc[catalog.products["destination_id"], "currency"]
        .to_numpy()
    )
    pivot = fx.pivot(index="currency", columns="week", values="inr_per_unit").reindex(
        columns=quote_weeks
    )
    pivot.loc["INR", :] = 1.0
    values = pivot.loc[currencies].to_numpy(dtype=np.float64)
    baseline = values[:, quote_weeks.get_loc(week_start(catalog.config.history_start))]
    return np.asarray(values / baseline[:, None], dtype=np.float64)


def simulate(config: SimulationConfig, catalog: Catalog | None = None) -> TwinOutput:
    """Generate validated weekly facts and hidden unit demand with eleven isolated RNG streams.

    Stays span inclusive history/horizon Mondays; booking/quote weeks may precede
    history. Supplied catalog dimensions are reused with the given dynamics config.
    Every fact is partitioned by its event week, never by its stay/travel week.
    """
    inventory = build_catalog(config) if catalog is None else catalog
    if inventory.config != config:
        inventory = replace(inventory, config=config)
    products = inventory.products
    if products.empty:
        raise ValueError("Market Twin requires at least one catalog product")
    weeks = weeks_between(config.history_start, config.horizon_end)
    quote_weeks = weeks_between(
        weeks[0] - pd.Timedelta(weeks=config.dynamics.max_lead_weeks), weeks[-1]
    )
    (
        shock_rng,
        demand_rng,
        search_rng,
        booking_rng,
        cancel_rng,
        rate_rng,
        fx_rng,
        offer_rng,
        trend_rng,
        availability_rng,
        parameter_rng,
    ) = spawn(make_rng(config.seed), 11)
    quote_rng, selling_rng = spawn(rate_rng, 2)
    parameters = product_parameters(inventory, parameter_rng)
    shocks = generate_shocks(config, inventory.destinations, weeks, shock_rng)
    surface = build_demand(inventory, weeks, parameters, shocks, demand_rng)
    availability = np.rint(
        products["capacity"].to_numpy(dtype=np.float64)[:, None]
        * availability_rng.lognormal(
            sigma=config.dynamics.availability_noise, size=surface.expected.shape
        )
    ).astype(np.int64)
    fx = generate_fx(inventory.destinations["currency"].tolist(), quote_weeks, fx_rng)
    activity = simulate_bookings(
        inventory,
        weeks,
        surface,
        parameters,
        availability,
        _quote_fx(inventory, fx, quote_weeks),
        BookingStreams(search_rng, booking_rng, cancel_rng, quote_rng, selling_rng),
    )
    facts = activity.tables
    facts["fx_rates"] = fx
    facts["allotment_offers"] = allotment_offers(
        inventory, weeks, surface, activity.offer_quotes, offer_rng, activity.offer_pressure
    )
    facts["trend_index"] = trend_index(inventory, weeks, surface.expected, trend_rng)
    item_keys = {
        "product_id": np.repeat(products["product_id"].to_numpy(), len(weeks)),
        "stay_week": np.tile(weeks.to_numpy(), len(products)),
    }
    hidden = {
        "ground_truth_demand": pd.DataFrame(
            item_keys
            | {
                "true_demand": activity.true_demand.ravel().astype(np.float64),
                "expected_demand": activity.expected_demand.ravel(),
            }
        ),
        "shocks": shocks,
        "availability": pd.DataFrame(item_keys | {"available_units": availability.ravel()}),
        "product_params": parameters,
    }
    hidden = {name: validate(name, frame) for name, frame in hidden.items()}
    observed: dict[str, pd.DataFrame] = {}
    as_of = week_start(config.as_of)
    for name, event_column in EVENT_WEEKS.items():
        frame = facts.pop(name)
        # Validate once before partitioning: every resulting row retains the same schema.
        frame = validate(name, frame)
        visible = frame[event_column] <= as_of
        observed[name] = frame.loc[visible].reset_index(drop=True)
        hidden[f"future_{name}"] = frame.loc[~visible].reset_index(drop=True)
    return TwinOutput(config, inventory, observed, hidden)
