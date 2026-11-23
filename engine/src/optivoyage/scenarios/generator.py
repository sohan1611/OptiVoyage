"""Bounded-memory joint demand, selling-price and deferred-currency scenarios."""

from dataclasses import dataclass, field
from math import isfinite, sqrt

import numpy as np
import pandas as pd
from numpy.typing import ArrayLike, NDArray
from scipy.special import ndtr

from optivoyage.scenarios.cancellations import CancellationRates, draw_cancellations
from optivoyage.scenarios.dependence import FactorLoadings
from optivoyage.scenarios.marginals import QuantileMarginals

type FloatArray = NDArray[np.float32]
_BLOCK = 512
_PRICE_CORRELATION = 0.3


@dataclass(frozen=True, slots=True)
class ScenarioSet:
    """Aligned S x N float32 unit demands and dimensionless price/cost multipliers.

    Demand is rounded gross demand less integer beta-binomial cancellations.
    Gross demand is retained only on request. Arrays follow item_ids, while
    metadata records factor estimates, stream order and simulation assumptions.
    """

    item_ids: tuple[str, ...]
    demand: FloatArray
    price_multiplier: FloatArray
    cost_multiplier: FloatArray
    seed: int
    loadings: FactorLoadings
    gross_demand: FloatArray | None = None
    meta: dict[str, object] = field(default_factory=dict)
    sales_retention: FloatArray | None = None


def _aligned(items: pd.DataFrame, item_ids: tuple[str, ...]) -> pd.DataFrame:
    required = {"item_id", "destination_id", "region"}
    if not required.issubset(items.columns):
        raise ValueError("Scenario items require item_id, destination_id and region")
    if items[list(required)].isna().any().any() or items["item_id"].duplicated().any():
        raise ValueError("Scenario item IDs must be unique with nonmissing destination and region")
    if set(items["item_id"]) != set(item_ids):
        raise ValueError("Scenario items must match marginal item_ids exactly")
    if (items.groupby("destination_id", observed=True)["region"].nunique() > 1).any():
        raise ValueError("Each scenario destination must belong to one region")
    return items.set_index("item_id").loc[list(item_ids)].reset_index()


def _fx_exposure(
    items: pd.DataFrame,
    fx: pd.DataFrame | None,
    as_of: pd.Timestamp | None,
) -> tuple[FloatArray, NDArray[np.int64], int]:
    sigmas = np.zeros(len(items), dtype=np.float32)
    codes = np.zeros(len(items), dtype=np.int64)
    currency = items.get("currency", pd.Series("INR", index=items.index))
    terms = items.get("payment_terms", pd.Series("prepaid", index=items.index))
    if currency.isna().any() or terms.isna().any() or not terms.isin(["prepaid", "deferred"]).all():
        raise ValueError(
            "Currency must be nonmissing and payment_terms must be prepaid or deferred"
        )
    active = (currency != "INR") & (terms == "deferred")
    if not active.any():
        return sigmas, codes, 0
    if fx is None or not {"currency", "week", "inr_per_unit"}.issubset(fx.columns):
        raise ValueError("Deferred foreign costs require currency/week/inr_per_unit FX history")
    if as_of is not None:
        dates = pd.Series(pd.Timestamp(as_of), index=items.index)
    elif "decision_week" in items:
        dates = pd.to_datetime(items["decision_week"])
    elif "offer_week" in items:
        dates = pd.to_datetime(items["offer_week"])
    else:
        raise ValueError("Deferred FX exposure requires as_of, decision_week or offer_week")
    if "travel_week" in items:
        leads = (pd.to_datetime(items["travel_week"]) - dates) / pd.Timedelta(weeks=1)
    elif "decision_lead" in items:
        leads = items["decision_lead"]
    elif "lead_weeks" in items:
        leads = items["lead_weeks"]
    else:
        raise ValueError("Deferred FX exposure requires travel_week or a lead in weeks")
    if (
        dates[active].isna().any()
        or not np.isfinite(leads[active]).all()
        or (leads[active] < 0).any()
    ):
        raise ValueError("Deferred FX exposure requires valid dates and nonnegative travel leads")
    history = fx.copy()
    history["week"] = pd.to_datetime(history["week"])
    if history.duplicated(["currency", "week"]).any():
        raise ValueError("FX history must have unique currency/week quotes")
    names = sorted(currency[active].unique())
    for code, name in enumerate(names):
        selected = active & (currency == name)
        codes[selected] = code
        for cutoff in dates[selected].unique():
            group = selected & (dates == cutoff)
            quotes = history.loc[(history["currency"] == name) & (history["week"] <= cutoff)]
            quotes = quotes.sort_values("week")
            rates = quotes["inr_per_unit"].to_numpy(float)
            if len(rates) < 3 or not np.isfinite(rates).all() or (rates <= 0).any():
                raise ValueError(
                    f"FX currency {name} requires at least three positive historical quotes"
                )
            elapsed = np.asarray(
                quotes["week"].diff().iloc[1:] / pd.Timedelta(weeks=1), dtype=float
            )
            if not np.isfinite(elapsed).all() or (elapsed <= 0).any():
                raise ValueError("FX quote dates must be valid and strictly increasing")
            returns = np.diff(np.log(rates)) / np.sqrt(elapsed)
            weekly_sigma = float(np.std(returns, ddof=1))
            sigmas[group] = weekly_sigma * np.sqrt(leads[group].to_numpy(float))
    return sigmas, codes, len(names)


def generate(
    marginals: QuantileMarginals,
    items: pd.DataFrame,
    loadings: FactorLoadings,
    *,
    n_scenarios: int,
    seed: int,
    cancellation_rates: CancellationRates | ArrayLike | None = None,
    price_sigma: float = 0.05,
    fx: pd.DataFrame | None = None,
    retain_gross_demand: bool = False,
    cancellation_concentration: float | None = None,
    as_of: pd.Timestamp | None = None,
) -> ScenarioSet:
    """Generate S x N scenarios with independent seeded factors, item, cancel, price and FX streams.

    Items must match marginal IDs and supply destination_id/region. Missing
    currency/payment_terms mean INR/prepaid. Deferred foreign items require
    historical FX quotes and an explicit decision date (as_of, decision_week or
    offer_week), plus travel_week or a week lead. FX uses only quotes observed
    by that date, shares shocks within currency, and scales volatility by sqrt
    weeks to travel. Price and FX lognormal multipliers have arithmetic mean one.
    Optional gross demand adds one S x N array. Work buffers are bounded in rows.
    """
    if isinstance(n_scenarios, bool) or not isinstance(n_scenarios, int) or n_scenarios <= 0:
        raise ValueError("n_scenarios must be a positive integer")
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
        raise ValueError("seed must be a nonnegative integer")
    if not isfinite(price_sigma) or price_sigma < 0:
        raise ValueError("price_sigma must be finite and nonnegative")
    ordered = _aligned(items, marginals.item_ids)
    regions, region_names = pd.factorize(ordered["region"], sort=True)
    destinations, destination_names = pd.factorize(ordered["destination_id"], sort=True)
    fx_sigmas, fx_codes, n_currencies = _fx_exposure(ordered, fx, as_of)
    concentration = 20.0
    if isinstance(cancellation_rates, CancellationRates):
        rates = cancellation_rates.for_items(ordered)
        concentration = cancellation_rates.concentration
    else:
        rates = np.asarray(
            0.0 if cancellation_rates is None else cancellation_rates, dtype=np.float32
        )
    if cancellation_concentration is not None:
        concentration = cancellation_concentration
    if not isfinite(concentration) or concentration <= 0:
        raise ValueError("Cancellation concentration must be finite and positive")
    n_items = len(marginals.item_ids)
    if rates.ndim > 1 or (rates.ndim == 1 and len(rates) != n_items):
        raise ValueError("Cancellation rates must be scalar or an N-vector in marginal item order")
    if not np.isfinite(rates).all() or ((rates < 0) | (rates > 1)).any():
        raise ValueError("Cancellation rates must lie within [0, 1]")
    cancel = bool(np.any(rates > 0))
    factors_rng, item_rng, cancel_rng, price_rng, fx_rng = [
        np.random.default_rng(child) for child in np.random.SeedSequence(seed).spawn(5)
    ]
    shape = (n_scenarios, n_items)
    demand = np.empty(shape, dtype=np.float32)
    prices = np.empty(shape, dtype=np.float32)
    costs = np.ones(shape, dtype=np.float32)
    gross = np.empty(shape, dtype=np.float32) if retain_gross_demand else None
    n_regions = len(region_names)
    n_factors = 1 + n_regions + len(destination_names)
    for start in range(0, n_scenarios, _BLOCK):
        stop = min(start + _BLOCK, n_scenarios)
        size = stop - start
        factors = factors_rng.standard_normal((size, n_factors), dtype=np.float32)
        scores = item_rng.standard_normal((size, n_items), dtype=np.float32)
        scores *= np.float32(loadings.residual)
        scores += np.float32(loadings.a_g) * factors[:, :1]
        scores += np.float32(loadings.a_r) * factors[:, 1 + regions]
        scores += np.float32(loadings.a_d) * factors[:, 1 + n_regions + destinations]
        units = demand[start:stop]
        ndtr(scores, out=units)
        # float32 normal CDF can round to one; keep sampled tails finite.
        np.clip(
            units, np.finfo(np.float32).tiny, np.nextafter(np.float32(1), np.float32(0)), out=units
        )
        marginals._ppf_block(units.copy(), units)
        if not np.isfinite(units).all() or (units >= 2**63).any():
            raise ValueError("Sampled gross demand exceeds finite int64-compatible unit counts")
        np.rint(units, out=units)
        if gross is not None:
            gross[start:stop] = units
        if cancel:
            units -= draw_cancellations(units, rates, cancel_rng, concentration=concentration)
        price = prices[start:stop]
        price_rng.standard_normal(price.shape, dtype=np.float32, out=price)
        price *= np.float32(sqrt(1 - _PRICE_CORRELATION**2))
        price += np.float32(_PRICE_CORRELATION) * scores
        price *= np.float32(price_sigma)
        price -= np.float32(price_sigma**2 / 2)
        np.exp(price, out=price)
        if n_currencies:
            shocks = fx_rng.standard_normal((size, n_currencies), dtype=np.float32)
            cost = costs[start:stop]
            np.take(shocks, fx_codes, axis=1, out=cost)
            cost *= fx_sigmas
            cost -= fx_sigmas**2 / 2
            np.exp(cost, out=cost)
    meta: dict[str, object] = {
        "n_scenarios": n_scenarios,
        "price_sigma": price_sigma,
        "price_demand_correlation": _PRICE_CORRELATION,
        "cancellation_concentration": concentration,
        "cancellations": cancel,
        "fx_currencies": n_currencies,
        "streams": ("factors", "idiosyncratic", "cancellations", "prices", "fx"),
        "pair_correlations": (loadings.rho_g, loadings.rho_r, loadings.rho_d),
        "pair_counts": (loadings.pairs_g, loadings.pairs_r, loadings.pairs_d),
        "default_loadings": loadings.used_default,
    }
    return ScenarioSet(marginals.item_ids, demand, prices, costs, seed, loadings, gross, meta)
