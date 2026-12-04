"""Cached observed-data planning context and transport-independent plan records."""

import json
import logging
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import date
from enum import StrEnum
from time import perf_counter
from typing import TYPE_CHECKING, Any, Literal, Self, TypedDict, cast

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from optivoyage.data.store import DatasetStore
from optivoyage.demand.baseline import QUANTILE_COLUMNS, Forecaster, SeasonalNaiveForecaster
from optivoyage.demand.booking_remaining import has_visible_search_history
from optivoyage.demand.explain import explain_predictions, tree_explainer
from optivoyage.demand.provenance import (
    demand_series,
    pickup_curve,
    remaining_for_planning,
    visible_transactions,
)
from optivoyage.demand.remaining import (
    PickupProfile,
    estimate_sales_retention,
    fit_pickup_profiles,
    net_on_books,
)
from optivoyage.demand.scenarios import RemainingScenarioInputs
from optivoyage.domain.time import deadline_status, order_deadline, week_start, weeks_between
from optivoyage.features.modeling import FeatureTable, build_modeling_table
from optivoyage.opportunity.scorer import OpportunityPage, score_items, screen
from optivoyage.optimize.diagnostics import (
    ConstraintDiagnostic,
    ExcludedOffer,
    allocation_diagnostics,
)
from optivoyage.optimize.distributions import QuantileDistributions
from optivoyage.optimize.economics import build_economics, latest_market_quotes, open_offers
from optivoyage.optimize.evaluation import PortfolioEvaluation, evaluate_portfolio
from optivoyage.optimize.frontier import efficient_frontier
from optivoyage.optimize.greedy import allocate_greedy
from optivoyage.optimize.locks import locked_minimums, validate_locked_spend
from optivoyage.optimize.milp import SolverInfo, solve_portfolio
from optivoyage.optimize.newsvendor import critical_ratio, expected_profit
from optivoyage.optimize.purchase import purchase_distributions
from optivoyage.optimize.reasons import ReasonCode, reason_codes
from optivoyage.optimize.sale_price import DEFAULT_SALE_PRICE_CALIBRATION
from optivoyage.pricing.curve import PricingInputs, pricing_curve
from optivoyage.pricing.response import (
    DEFAULT_PRICE_EXTRAPOLATION,
    PriceExtrapolation,
    PriceResponse,
    fit_price_responses,
)
from optivoyage.pricing.timing import LeadTimeCurve, fit_timing_curves, timing_analysis
from optivoyage.risk.inputs import ScenarioInputs
from optivoyage.risk.models import StressTest
from optivoyage.risk.montecarlo import simulate_plan
from optivoyage.scenarios import (
    CancellationRates,
    FactorLoadings,
    QuantileMarginals,
    ScenarioSet,
    estimate_cancellation_rates,
)

if TYPE_CHECKING:
    from optivoyage.demand.lgbm import LightGBMQuantileForecaster


def load_latest(store: DatasetStore) -> "LightGBMQuantileForecaster | None":
    """Load registered trees only when model-backed forecasting is requested."""
    from optivoyage.demand.registry import load_latest as load

    return load(store)


def train_and_save(store: DatasetStore) -> "LightGBMQuantileForecaster":
    """Load model training dependencies only for an explicit training fallback."""
    from optivoyage.demand.registry import train_and_save as train

    return train(store)


logger = logging.getLogger(__name__)
FAST_SOLVER = SolverInfo("fast", "greedy_lagrangian", "heuristic")


def _no_progress(value: float, message: str) -> None:
    pass


@dataclass(frozen=True, slots=True)
class PlanParameters:
    """INR budget, absolute spending caps and optional inclusive travel-week filters."""

    budget: float
    mode: str = "fast"
    risk_aversion: float = 0.5
    alpha: float = 0.95
    max_destination_share: float = 0.25
    max_supplier_share: float = 0.2
    destination_ids: tuple[str, ...] | None = None
    kinds: tuple[str, ...] | None = None
    horizon_start: date | None = None
    horizon_end: date | None = None
    include_offer_ids: tuple[str, ...] | None = None
    exclude_offer_ids: tuple[str, ...] | None = None
    locked_quantities: dict[str, int] | None = None


@dataclass(frozen=True, slots=True)
class PlanLine:
    """One purchase with INR economics, remaining-demand quantiles and expected unit sales."""

    line_id: str
    product_id: str
    product_name: str
    kind: str
    destination_id: str
    destination_name: str
    supplier_id: str
    supplier_name: str
    travel_week: date
    offer_id: str
    buy_by: date
    quantity: int
    lot_size: int
    unit_cost: float
    selling_price: float
    salvage_value: float
    spend: float
    demand_p10: float
    demand_p50: float
    demand_p90: float
    expected_sales: float
    expected_profit: float
    sell_through_probability: float
    critical_ratio: float
    reasons: tuple[ReasonCode, ...]


@dataclass(frozen=True, slots=True)
class PlanMetrics:
    """Portfolio totals in INR and units. ROI is undefined for zero spend."""

    budget: float
    spend: float
    budget_utilization: float
    expected_revenue: float
    expected_profit: float
    expected_roi: float | None
    units_bought: int
    expected_units_sold: float
    expected_sell_through: float
    expected_unsold_units: float
    expected_unsold_cost: float
    expected_lost_sales_units: float
    candidates_considered: int
    lines: int
    method: str
    solve_ms: float
    var_95: float | None = None
    cvar_95: float | None = None
    prob_loss: float | None = None


@dataclass(frozen=True, slots=True)
class AllocationSlice:
    """Spend and profit in INR, and purchased units for one portfolio segment."""

    key: str
    label: str
    spend: float
    units: int
    expected_profit: float


@dataclass(frozen=True, slots=True)
class PlanAllocation:
    """Descending-spend slices by destination, product kind and travel week."""

    by_destination: tuple[AllocationSlice, ...]
    by_kind: tuple[AllocationSlice, ...]
    by_week: tuple[AllocationSlice, ...]


class EmptyReason(StrEnum):
    """Reasons a feasible portfolio contains no inventory purchases."""

    BUDGET_BELOW_CHEAPEST_LOT = "budget_below_cheapest_lot"
    NO_OPEN_OFFERS = "no_open_offers"
    CAPS_EXCLUDE_EVERYTHING = "caps_exclude_everything"
    NO_ALLOCATION_SELECTED = "no_allocation_selected"
    LEGACY_EMPTY_PLAN = "legacy_empty_plan"


@dataclass(frozen=True, slots=True)
class PlanResult:
    """Engine plan without transport identifiers or wall-clock timestamps."""

    metrics: PlanMetrics
    allocation: PlanAllocation
    lines: tuple[PlanLine, ...]
    solver: SolverInfo
    empty_reason: EmptyReason | None
    constraints: tuple[ConstraintDiagnostic, ...]
    excluded: tuple[ExcludedOffer, ...]


def _slices(lines: tuple[PlanLine, ...], dimension: str) -> tuple[AllocationSlice, ...]:
    groups: dict[str, AllocationSlice] = {}
    for line in lines:
        key = str(getattr(line, dimension))
        label = line.destination_name if dimension == "destination_id" else key
        prior = groups.get(key, AllocationSlice(key, label, 0, 0, 0))
        groups[key] = AllocationSlice(
            key,
            label,
            prior.spend + line.spend,
            prior.units + line.quantity,
            prior.expected_profit + line.expected_profit,
        )
    return tuple(sorted(groups.values(), key=lambda value: (-value.spend, value.key)))


class ModelMetadata(TypedDict):
    """Model identity, artifact time and ISO dates on the active dataset's weekly clock."""

    name: str
    version: str
    trained_at: str
    training_data_end: str | None
    forecast_origin: str
    dataset_revision: str


@dataclass(frozen=True, slots=True)
class PlanningContext:
    """Immutable references to cached features, catalog dimensions and candidate demand."""

    store: DatasetStore
    features: FeatureTable
    forecaster: Forecaster
    items: pd.DataFrame
    distributions: QuantileDistributions
    destinations: pd.DataFrame
    products: pd.DataFrame
    suppliers: pd.DataFrame
    reasons: tuple[tuple[ReasonCode, ...], ...]
    forecast_frame: pd.DataFrame
    horizon_features: pd.DataFrame
    history_frame: pd.DataFrame
    calendar: pd.DataFrame
    pickup_profiles: dict[str, PickupProfile]
    searches_available: bool
    price_extrapolation: PriceExtrapolation = DEFAULT_PRICE_EXTRAPOLATION
    _read_cache: dict[str, dict[str, object]] = field(default_factory=dict, compare=False)
    _explainers: dict[str, Any] = field(default_factory=dict, compare=False)
    _transaction_cache: dict[str, tuple[dict[str, pd.DataFrame], pd.DataFrame]] = field(
        default_factory=dict, compare=False
    )

    @classmethod
    def build(
        cls,
        store: DatasetStore,
        *,
        forecaster: Literal["auto", "baseline", "lightgbm"] = "auto",
        sale_price_calibration: bool = DEFAULT_SALE_PRICE_CALIBRATION,
        price_extrapolation: PriceExtrapolation = DEFAULT_PRICE_EXTRAPOLATION,
    ) -> Self:
        """Cache freshest weekly forecasts; baseline skips models, auto allows a training fallback.

        Explicit lightgbm selection propagates loading/training failures instead of
        silently substituting the baseline. Demand is in units and economics in INR.
        """
        if forecaster not in {"auto", "baseline", "lightgbm"}:
            raise ValueError("forecaster must be auto, baseline or lightgbm")
        horizon = weeks_between(store.config.as_of, store.config.horizon_end)
        leads = tuple(range(1, max(12, len(horizon) - 1) + 1))
        features = build_modeling_table(store, decision_leads=leads)
        active_forecaster: Forecaster
        if forecaster == "baseline":
            active_forecaster = SeasonalNaiveForecaster().fit(features)
        else:
            try:
                registered = load_latest(store)
                active_forecaster = registered if registered is not None else train_and_save(store)
            except Exception as exc:
                if forecaster == "lightgbm":
                    raise
                logger.warning(
                    "Probabilistic forecast training failed; using seasonal naive: %s", exc
                )
                active_forecaster = SeasonalNaiveForecaster().fit(features)
        frame = features.frame
        future = frame.loc[
            ~frame["is_train"] & (frame["decision_week"] <= week_start(store.config.as_of))
        ].sort_values("decision_week")
        future = future.drop_duplicates(["product_id", "stay_week"], keep="last")
        forecast = active_forecaster.predict(future)
        inputs = future[
            ["product_id", "stay_week", "hist_same_week_last_year", "cal_event_intensity"]
        ]
        forecast = forecast.merge(inputs, on=["product_id", "stay_week"], validate="one_to_one")
        history = frame.loc[frame["is_train"], ["product_id", "stay_week", "sold_out"]]
        history = history.drop_duplicates(["product_id", "stay_week"])
        history["stay_week"] += pd.Timedelta(weeks=52)
        forecast = forecast.merge(
            history.rename(columns={"sold_out": "sold_out_last_year"}),
            on=["product_id", "stay_week"],
            how="left",
        )
        items = (
            build_economics(store, sale_price_calibration=sale_price_calibration)
            .merge(
                forecast.rename(columns={"stay_week": "travel_week"}),
                on=["product_id", "travel_week"],
                validate="one_to_one",
            )
            .sort_values("item_id")
            .reset_index(drop=True)
        )
        items["sold_out_last_year"] = items["sold_out_last_year"].fillna(0).astype(bool)
        items["on_books"] = net_on_books(
            items,
            store.table("bookings"),
            store.table("cancellations"),
            as_of=pd.Timestamp(store.config.as_of),
        )
        profiles = fit_pickup_profiles(
            store, max_lead=max(store.config.dynamics.max_lead_weeks, len(horizon))
        )
        items["sales_retention"] = estimate_sales_retention(
            items, profiles, as_of=pd.Timestamp(store.config.as_of)
        )
        searches_available = has_visible_search_history(store)
        items = remaining_for_planning(
            store, items, profiles, searches_available=searches_available
        )
        reasons = tuple(
            reason_codes(
                p50=row.q50,
                last_year=row.hist_same_week_last_year,
                sold_out_last_year=row.sold_out_last_year,
                cost=row.unit_cost,
                market_rate=row.market_rate,
                price=row.selling_price,
                event_intensity=row.cal_event_intensity,
                refund_share=row.refund_share,
            )
            for row in items.itertuples(index=False)
        )
        return cls(
            store,
            features,
            active_forecaster,
            items,
            purchase_distributions(items),
            store.table("destinations"),
            store.table("products"),
            store.table("suppliers"),
            reasons,
            forecast,
            future,
            frame.loc[frame["is_train"]].drop_duplicates(["product_id", "stay_week"]),
            store.table("calendar_events"),
            profiles,
            searches_available,
            price_extrapolation=price_extrapolation,
        )

    def model_info(self) -> ModelMetadata:
        """Return the model build time, last observed training week and active forecast origin."""
        origin = week_start(self.store.config.as_of).date().isoformat()
        revision = self.store.path.name
        if not isinstance(self.forecaster, SeasonalNaiveForecaster):
            from optivoyage.demand.lgbm import LightGBMQuantileForecaster

            if isinstance(self.forecaster, LightGBMQuantileForecaster):
                cutoff = self.forecaster.training_cutoff
                return {
                    "name": "lightgbm_quantile_cqr",
                    "version": self.forecaster.version,
                    "trained_at": self.forecaster.trained_at,
                    "training_data_end": cutoff.date().isoformat() if cutoff is not None else None,
                    "forecast_origin": origin,
                    "dataset_revision": revision,
                }
        history_end = self.history_frame["stay_week"].max()
        return {
            "name": "seasonal_naive",
            "version": f"baseline-{revision}",
            "trained_at": str(self.store.manifest["generated_at"]),
            "training_data_end": (
                None if pd.isna(history_end) else pd.Timestamp(history_end).date().isoformat()
            ),
            "forecast_origin": origin,
            "dataset_revision": revision,
        }

    def _events(self, destination_id: str, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        region = self.destinations.set_index("destination_id").loc[destination_id, "region"]
        events = self.calendar
        return events.loc[
            (
                (events["scope"] == "all")
                | ((events["scope"] == "region") & (events["scope_value"] == region))
                | ((events["scope"] == "destination") & (events["scope_value"] == destination_id))
            )
            & (events["start_date"] <= end)
            & (events["end_date"] >= start)
        ].sort_values(["intensity", "event_id"], ascending=[False, True])

    def heatmap(self) -> dict[str, object]:
        """Sum all item demand by destination/week; summed P10/P90 approximate aggregate bounds.

        Year-on-year ratios use 52-week-lagged unconstrained completed demand;
        missing or zero denominators produce null. Event strength is absolute
        calendar intensity, with event identifiers breaking ties deterministically.
        """
        cache_key = f"heatmap:{self.model_info()['version']}"
        if cache_key in self._read_cache:
            return self._read_cache[cache_key]
        dimensions = self.products[["product_id", "destination_id"]]
        forecast = self.forecast_frame.merge(dimensions, on="product_id", validate="many_to_one")
        weeks = sorted(forecast["stay_week"].unique())
        index = pd.MultiIndex.from_product(
            [self.destinations["destination_id"], weeks], names=["destination_id", "stay_week"]
        )
        totals = (
            forecast.groupby(["destination_id", "stay_week"])[["q10", "q50", "q90"]]
            .sum()
            .reindex(index, fill_value=0)
        )
        history = self.history_frame.merge(dimensions, on="product_id", validate="many_to_one")
        history["stay_week"] += pd.Timedelta(weeks=52)
        last_year = (
            history.groupby(["destination_id", "stay_week"])["target_unconstrained"]
            .sum()
            .reindex(index)
        )
        totals["yoy_lift"] = totals["q50"] / last_year.where(last_year > 0) - 1
        cells: list[dict[str, object]] = []
        for destination in self.destinations["destination_id"]:
            events = self._events(
                str(destination),
                pd.Timestamp(weeks[0]),
                pd.Timestamp(weeks[-1]) + pd.Timedelta(days=6),
            )
            events = events.assign(strength=events["intensity"].abs()).sort_values(
                ["strength", "event_id"], ascending=[False, True]
            )
            for week in weeks:
                row = totals.loc[(destination, week)]
                overlapping = events.loc[
                    (events["start_date"] < week + pd.Timedelta(days=7))
                    & (events["end_date"] >= week)
                ]
                cells.append(
                    {
                        "destination_id": str(destination),
                        "week": pd.Timestamp(week).date(),
                        "p10": float(row["q10"]),
                        "p50": float(row["q50"]),
                        "p90": float(row["q90"]),
                        "yoy_lift": None if pd.isna(row["yoy_lift"]) else float(row["yoy_lift"]),
                        "event": None if overlapping.empty else str(overlapping.iloc[0]["name"]),
                    }
                )
        destinations = self.destinations.copy()
        destinations["product_count"] = (
            destinations["destination_id"]
            .map(self.products.groupby("destination_id").size())
            .fillna(0)
        )
        destinations["open_offer_count"] = (
            destinations["destination_id"]
            .map(self.items.groupby("destination_id").size())
            .fillna(0)
        )
        result: dict[str, object] = {
            "weeks": [pd.Timestamp(w).date() for w in weeks],
            "destinations": destinations.to_dict("records"),
            "cells": cells,
        }
        self._read_cache[cache_key] = result
        return result

    def _transactions(self, product_id: str, table: str, event_week: str) -> pd.DataFrame:
        if table not in self._transaction_cache:
            self._transaction_cache[table] = visible_transactions(self.store, table, event_week)
        groups, empty = self._transaction_cache[table]
        return groups.get(product_id, empty)

    def item_forecast_provenance(self, product_id: str, driver_week: date) -> dict[str, object]:
        """Return the public demand evidence at the dataset cutoff, without model explanations."""
        bookings = self._transactions(product_id, "bookings", "booking_week")
        cancellations = self._transactions(product_id, "cancellations", "cancel_week")
        history = self.history_frame.loc[self.history_frame["product_id"] == product_id]
        shared_key = f"demand:series:{product_id}"
        if shared_key not in self._read_cache:
            forecast = self.forecast_frame.loc[self.forecast_frame["product_id"] == product_id]
            self._read_cache[shared_key] = {
                "series": demand_series(
                    self.store,
                    forecast,
                    history.sort_values("stay_week").tail(104),
                    bookings,
                    cancellations,
                    self.pickup_profiles,
                    self.items.loc[self.items["product_id"] == product_id],
                    searches_available=self.searches_available,
                )
            }
        return {
            "as_of": self.store.config.as_of,
            **self._read_cache[shared_key],
            "pickup_curve": pickup_curve(
                self.store, pd.Timestamp(driver_week), bookings, cancellations, history
            ),
        }

    def calendar_source(self) -> str:
        """Return dataset calendar provenance at the level recorded for all event rows."""
        if self.store.manifest.get("dataset_type") == "imported":
            return "Imported dataset calendar_events"
        return "OptiVoyage simulation calendar"

    def item_forecast(
        self, product_id: str, driver_week: date | None = None, *, explain: bool = True
    ) -> dict[str, object]:
        """Return up to 104 completed weeks and horizon quantiles in units, with local tree drivers."""
        products = self.products.loc[self.products["product_id"] == product_id]
        if products.empty:
            raise KeyError(product_id)
        product = products.astype(object).where(pd.notna(products), None).iloc[0].to_dict()
        supplier = self.suppliers.loc[self.suppliers["supplier_id"] == product["supplier_id"]].iloc[
            0
        ]
        product["supplier_name"] = str(supplier["name"])
        forecast = self.forecast_frame.loc[
            self.forecast_frame["product_id"] == product_id
        ].sort_values("stay_week")
        if forecast.empty:
            raise ValueError("No horizon forecast is available for this product")
        selected_week = (
            pd.Timestamp(driver_week) if driver_week is not None else forecast.iloc[0]["stay_week"]
        )
        selected = self.horizon_features.loc[
            (self.horizon_features["product_id"] == product_id)
            & (self.horizon_features["stay_week"] == selected_week)
        ]
        if selected.empty:
            raise ValueError("driver_week must be a travel week in the forecast horizon")
        cache_key = f"item:{product_id}:{selected_week.date()}:{explain}"
        if cache_key in self._read_cache:
            return self._read_cache[cache_key]
        history = (
            self.history_frame.loc[self.history_frame["product_id"] == product_id]
            .sort_values("stay_week")
            .tail(104)
        )
        history = history[
            ["stay_week", "final_bookings", "target_unconstrained", "sold_out"]
        ].rename(columns={"final_bookings": "bookings", "target_unconstrained": "unconstrained"})
        history["sold_out"] = history["sold_out"].astype(bool)
        start = history["stay_week"].min() if not history.empty else forecast["stay_week"].min()
        events = self._events(
            str(product["destination_id"]),
            start,
            forecast["stay_week"].max() + pd.Timedelta(days=6),
        )
        drivers: list[dict[str, object]] = []
        if explain:
            from optivoyage.demand.lgbm import LightGBMQuantileForecaster

            if isinstance(self.forecaster, LightGBMQuantileForecaster):
                explainer = self._explainers.get("q50")
                if explainer is None:
                    explainer = tree_explainer(self.forecaster)
                    self._explainers["q50"] = explainer
                explanations = explain_predictions(self.forecaster, selected, explainer=explainer)
                drivers = [asdict(driver) for driver in explanations.iloc[0]["drivers"]]
        result: dict[str, object] = {
            "product": product,
            "history": history.to_dict("records"),
            "forecast": forecast[["stay_week", *QUANTILE_COLUMNS]].to_dict("records"),
            "events": events[["name", "kind", "start_date", "end_date", "intensity"]]
            .assign(source=self.calendar_source())
            .to_dict("records"),
            "driver_week": selected_week.date(),
            "drivers": drivers,
            "model": self.model_info(),
            **self.item_forecast_provenance(product_id, selected_week.date()),
            "driver_availability": {
                "available": bool(drivers),
                "reason": None
                if drivers
                else (
                    "This forecast model has no local tree explanations."
                    if explain
                    else "No explanation was baked for this product and week."
                ),
            },
        }
        self._read_cache[cache_key] = result
        return result

    def _pricing_inputs(self, product_id: str, travel_week: date) -> tuple[PricingInputs, date]:
        if not bool((self.products["product_id"] == product_id).any()):
            raise KeyError(product_id)
        week = pd.Timestamp(travel_week)
        if week != week_start(week):
            raise ValueError("travel_week must be a Monday in the forecast horizon")
        forecast = self.forecast_frame.loc[
            (self.forecast_frame["product_id"] == product_id)
            & (self.forecast_frame["stay_week"] == week)
        ]
        if forecast.empty:
            raise ValueError("travel_week must be a Monday in the forecast horizon")
        candidates = self.items.loc[
            (self.items["product_id"] == product_id) & (self.items["travel_week"] == week)
        ]
        if candidates.empty:
            raise ValueError(
                "No observed supplier offer is available for this product and travel_week"
            )
        row = candidates.iloc[0]
        if "pricing:responses" not in self._read_cache:
            self._read_cache["pricing:responses"] = {
                "models": fit_price_responses(self.store, extrapolation=self.price_extrapolation)
            }
        responses = cast(
            dict[tuple[str, str], PriceResponse], self._read_cache["pricing:responses"]["models"]
        )
        response = replace(
            responses[(str(row["destination_id"]), str(row["kind"]))],
            market_rate=float(row["market_rate"]),
        )
        return (
            PricingInputs(
                product_id,
                week.date(),
                float(row["market_rate"]),
                float(row["selling_price"]),
                float(row["unit_cost"]),
                float(row["salvage_value"]),
                tuple(float(row[column]) for column in QUANTILE_COLUMNS),
                response,
                lot_size=int(row["lot_size"]),
                min_units=int(row["min_units"]),
                available_units=int(row["available_units"]),
                sales_retention=float(row["sales_retention"]),
            ),
            pd.Timestamp(row["buy_by"]).date(),
        )

    def pricing_curve(self, product_id: str, travel_week: date) -> dict[str, object]:
        """Return cached contract price points in INR for one Monday in the forecast horizon.

        With no attached plan line, capacity is the lot-feasible newsvendor quantity.
        Unknown products raise KeyError; invalid weeks or missing observed supplier
        offers raise ValueError rather than inventing a purchase cost.
        """
        cache_key = f"pricing:curve:{product_id}:{travel_week}"
        if cache_key not in self._read_cache:
            inputs, _ = self._pricing_inputs(product_id, travel_week)
            self._read_cache[cache_key] = pricing_curve(inputs).to_dict()
        return self._read_cache[cache_key]

    def timing_analysis(self, product_id: str, travel_week: date) -> dict[str, object]:
        """Return cached weekly supplier-buying values through the latest observed purchase lead.

        The decision clock uses the same as-of Monday as candidate economics and
        forecasts. Unknown products raise KeyError; invalid horizon weeks or missing
        observed offers raise ValueError. No future or hidden facts are read.
        """
        cache_key = f"pricing:timing:{product_id}:{travel_week}"
        if cache_key not in self._read_cache:
            inputs, expiry = self._pricing_inputs(product_id, travel_week)
            if "pricing:timing_models" not in self._read_cache:
                self._read_cache["pricing:timing_models"] = {
                    "models": fit_timing_curves(self.store)
                }
            curves = cast(
                dict[tuple[str, str], LeadTimeCurve],
                self._read_cache["pricing:timing_models"]["models"],
            )
            product = self.products.loc[self.products["product_id"] == product_id].iloc[0]
            quotes = self.items if "quote_week" in self.items else latest_market_quotes(self.store)
            selected_quote = quotes.loc[
                (quotes["product_id"] == product_id)
                & (quotes["travel_week"] == pd.Timestamp(travel_week)),
                "quote_week",
            ]
            analysis = timing_analysis(
                inputs,
                curves[(str(product["destination_id"]), str(product["kind"]))],
                as_of=week_start(self.store.config.as_of).date(),
                current_offer_expiry=expiry,
                market_quote_week=(
                    pd.Timestamp(selected_quote.iloc[0]).date()
                    if not selected_quote.empty
                    else None
                ),
            ).to_dict()
            deadline = order_deadline(expiry)
            self._read_cache[cache_key] = {
                **analysis,
                "order_deadline": deadline.isoformat(),
                "deadline_status": deadline_status(deadline, self.store.config.as_of),
            }
        return self._read_cache[cache_key]

    def model_metrics(self) -> dict[str, object]:
        """Read persisted forecast metrics and any recorded recovery scores."""
        version = self.model_info()["version"]
        cache_key = f"metrics:{version}"
        if cache_key in self._read_cache:
            return self._read_cache[cache_key]
        path = self.store.path / "models" / version / "backtest.json"
        if not path.is_file():
            raise ValueError(
                "Train and evaluate a registered model before requesting model metrics"
            )
        report = cast(dict[str, object], json.loads(path.read_text(encoding="utf-8")))
        report["model"] = self.model_info()
        self._read_cache[cache_key] = report
        return report

    def opportunities(
        self,
        destination_id: str | None = None,
        kind: str | None = None,
        limit: int = 100,
        offset: int = 0,
        *,
        item_ids: Sequence[str] | None = None,
        offer_ids: Sequence[str] | None = None,
    ) -> OpportunityPage:
        """Rank cached planner candidates by score; filter before counting and pagination."""
        if limit < 0 or offset < 0:
            raise ValueError("limit and offset must be nonnegative")
        records = score_items(self.items, distributions=self.distributions, reasons=self.reasons)
        selected_items = set(item_ids) if item_ids is not None else None
        selected_offers = set(offer_ids) if offer_ids is not None else None
        filtered = sorted(
            (
                item
                for item in records
                if (destination_id is None or item.destination_id == destination_id)
                and (kind is None or item.kind == kind)
                and (selected_items is None or item.item_id in selected_items)
                and (selected_offers is None or item.offer_id in selected_offers)
            ),
            key=lambda item: (-item.score, item.item_id),
        )
        return OpportunityPage(
            tuple(filtered[offset : offset + limit]), len(filtered), limit, offset
        )

    def make_plan(self, request: PlanParameters) -> PlanResult:
        """Allocate a filtered future-item universe; compute all totals on identical distributions."""
        started = perf_counter()
        if request.mode != "fast":
            raise ValueError("Only fast planning is currently available")
        if (
            request.horizon_start is not None
            and request.horizon_end is not None
            and request.horizon_start > request.horizon_end
        ):
            raise ValueError("horizon_start must be on or before horizon_end")
        self.validate_offer_controls(request)
        items = self._filtered_items(request)
        dist = purchase_distributions(items)
        allocation = allocate_greedy(
            items,
            request.budget,
            request.max_destination_share,
            request.max_supplier_share,
            distributions=dist,
            minimum_quantities=locked_minimums(items, request.locked_quantities),
        )
        return self._plan_result(request, items, allocation.quantities, started)

    def _candidate_items(self, request: PlanParameters) -> pd.DataFrame:
        mask = pd.Series(True, index=self.items.index)
        if request.destination_ids is not None:
            mask &= self.items["destination_id"].isin(request.destination_ids)
        if request.kinds is not None:
            mask &= self.items["kind"].isin(request.kinds)
        if request.horizon_start is not None:
            mask &= self.items["travel_week"] >= pd.Timestamp(request.horizon_start)
        if request.horizon_end is not None:
            mask &= self.items["travel_week"] <= pd.Timestamp(request.horizon_end)
        return self.items.loc[mask]

    def _filtered_items(self, request: PlanParameters) -> pd.DataFrame:
        items = self._candidate_items(request)
        if request.include_offer_ids is not None:
            items = items.loc[items["offer_id"].isin(request.include_offer_ids)]
        if request.exclude_offer_ids:
            items = items.loc[~items["offer_id"].isin(request.exclude_offer_ids)]
        return items

    def validate_offer_controls(
        self, request: PlanParameters, *, budget_multipliers: Sequence[float] = (1,)
    ) -> None:
        """Validate explicitly selected offers and lock feasibility at the smallest INR budget."""
        controls = (
            ("include_offer_ids", request.include_offer_ids),
            ("exclude_offer_ids", request.exclude_offer_ids),
            ("locked_quantities", request.locked_quantities),
        )
        if not any(ids for _, ids in controls):
            return
        open_offer_ids = set(open_offers(self.items, self.store.config.as_of)["offer_id"])
        for field_name, ids in controls:
            invalid = set(ids or ()) - open_offer_ids
            if invalid:
                raise ValueError(
                    f"{field_name} contains an unknown or closed offer: {min(invalid)}"
                )
        if request.locked_quantities:
            items = self._filtered_items(request)
            required = locked_minimums(items, request.locked_quantities)
            validate_locked_spend(
                items,
                required,
                request.budget * min(budget_multipliers),
                request.max_destination_share,
                request.max_supplier_share,
            )

    @staticmethod
    def _empty_reason(request: PlanParameters, items: pd.DataFrame) -> EmptyReason:
        lots, minimum, available, cost = (
            items[column].to_numpy(dtype=np.float64)
            for column in ("lot_size", "min_units", "available_units", "unit_cost")
        )
        units = np.maximum(1, np.ceil(minimum / lots)) * lots
        eligible = units <= available
        if not eligible.any():
            return EmptyReason.NO_OPEN_OFFERS
        cheapest = float(np.min(units[eligible] * cost[eligible]))
        if cheapest > request.budget:
            return EmptyReason.BUDGET_BELOW_CHEAPEST_LOT
        if cheapest > request.budget * min(
            request.max_destination_share, request.max_supplier_share
        ):
            return EmptyReason.CAPS_EXCLUDE_EVERYTHING
        return EmptyReason.NO_ALLOCATION_SELECTED

    def _plan_result(
        self,
        request: PlanParameters,
        items: pd.DataFrame,
        q: NDArray[np.int64],
        started: float,
        evaluation: PortfolioEvaluation | None = None,
        solver: SolverInfo = FAST_SOLVER,
        *,
        scenarios: ScenarioSet | None = None,
        free_item_ids: tuple[str, ...] | None = None,
    ) -> PlanResult:
        dist = purchase_distributions(items)
        c, p, v = (
            items[column].to_numpy(dtype=np.float64)
            for column in ("unit_cost", "selling_price", "salvage_value")
        )
        sales = dist.expected_min(q)
        overage = np.maximum(0, q - sales)
        profit = expected_profit(dist, q, p, c, v)
        if evaluation is not None:
            sales = evaluation.per_item["expected_units_sold"].to_numpy(dtype=np.float64)
            profit = evaluation.per_item["expected_profit"].to_numpy(dtype=np.float64)
            overage = np.maximum(0, q - sales)
        ratio = critical_ratio(p, c, v, retention=dist.retention)
        sellthrough = 1 - dist.cdf(np.nextafter(q.astype(float), -np.inf))
        lines = tuple(
            PlanLine(
                str(row.item_id),
                str(row.product_id),
                str(row.product_name),
                str(row.kind),
                str(row.destination_id),
                str(row.destination_name),
                str(row.supplier_id),
                str(row.supplier_name),
                row.travel_week.date(),
                str(row.offer_id),
                row.buy_by.date(),
                int(q[i]),
                int(row.lot_size),
                float(c[i]),
                float(p[i]),
                float(v[i]),
                float(q[i] * c[i]),
                float(row.q10),
                float(row.q50),
                float(row.q90),
                float(sales[i]),
                float(profit[i]),
                float(sellthrough[i]),
                float(ratio[i]),
                self.reasons[index],
            )
            for i, (index, row) in enumerate(
                zip(items.index, items.itertuples(index=False), strict=True)
            )
            if q[i] > 0
        )
        lines = tuple(sorted(lines, key=lambda line: (-line.spend, line.line_id)))
        spend, units, sold = float(q @ c), int(q.sum()), float(sales.sum())
        total_profit = float(profit.sum())
        metrics = PlanMetrics(
            request.budget,
            spend,
            spend / request.budget,
            float((p * sales + v * overage).sum()),
            total_profit,
            total_profit / spend if spend else None,
            units,
            sold,
            sold / units if units else 0,
            float(overage.sum()),
            float(((c - v) * overage).sum()),
            float(dist.expected_shortfall(q).sum()),
            len(items),
            len(lines),
            solver.actual,
            (perf_counter() - started) * 1000,
            evaluation.var95 if evaluation is not None else None,
            evaluation.cvar95 if evaluation is not None else None,
            evaluation.probability_of_loss if evaluation is not None else None,
        )
        eligible = self._filtered_items(request)
        constraints, excluded = allocation_diagnostics(
            self._candidate_items(request),
            eligible,
            items,
            q,
            request.budget,
            request.max_destination_share,
            request.max_supplier_share,
            scenarios=scenarios if solver.actual == "milp_cvar" else None,
            risk_aversion=request.risk_aversion,
            alpha=request.alpha,
            free_item_ids=free_item_ids if solver.actual == "milp_cvar" else None,
        )
        return PlanResult(
            metrics,
            PlanAllocation(
                _slices(lines, "destination_id"),
                _slices(lines, "kind"),
                _slices(lines, "travel_week"),
            ),
            lines,
            solver,
            self._empty_reason(request, eligible) if not lines else None,
            constraints,
            excluded,
        )

    def scenario_inputs(self, items: pd.DataFrame, *, plan_id: str = "") -> ScenarioInputs:
        """Build observed-only joint simulation inputs for N item rows, with INR economics.

        Empty portfolios use one unpurchased marginal solely to permit zero-profit
        evaluation. Demand is already net of future cancellations, so draws do
        not deduct them again. Dependency factors use the documented prior when
        no paired PIT table is registered.
        """
        decision = week_start(self.store.config.as_of)
        source = items if not items.empty else self.items.iloc[:1]
        if source.empty:
            source = self.destinations.iloc[:1][["destination_id"]].assign(
                item_id="empty-portfolio",
                travel_week=decision,
                currency="INR",
                payment_terms="prepaid",
                market_rate=0.0,
                selling_price=0.0,
                sales_retention=1.0,
                **dict.fromkeys(QUANTILE_COLUMNS, 0.0),
            )
        enriched = source.copy()
        dimensions = self.destinations.set_index("destination_id")
        for column in ("region", "dest_type", "is_international"):
            if column not in enriched:
                enriched[column] = enriched["destination_id"].map(dimensions[column])
        suppliers = self.suppliers.set_index("supplier_id")
        for column in ("currency", "payment_terms"):
            if column not in enriched and column in suppliers:
                enriched[column] = enriched["supplier_id"].map(suppliers[column])
        enriched["decision_week"] = decision
        if "sales_retention" not in enriched:
            enriched["sales_retention"] = estimate_sales_retention(
                enriched, self.pickup_profiles, as_of=pd.Timestamp(self.store.config.as_of)
            )
        rates_key = "scenarios:cancellations"
        if rates_key not in self._read_cache:
            catalog = self.products.merge(
                self.destinations[["destination_id", "dest_type"]], on="destination_id"
            )
            self._read_cache[rates_key] = {
                "rates": estimate_cancellation_rates(
                    self.store.table("bookings"),
                    self.store.table("cancellations"),
                    catalog,
                    as_of=pd.Timestamp(self.store.config.as_of),
                )
            }
        rates = cast(CancellationRates, self._read_cache[rates_key]["rates"])
        saved = "demand_p10" in enriched
        columns = ["demand_p10", "demand_p50", "demand_p90"] if saved else QUANTILE_COLUMNS
        levels = (0.1, 0.5, 0.9) if saved else (0.05, 0.1, 0.25, 0.5, 0.75, 0.9, 0.95)
        return RemainingScenarioInputs(
            QuantileMarginals.from_quantiles(
                tuple(enriched["item_id"].astype(str)),
                levels=levels,
                values=enriched[columns].to_numpy(dtype=np.float64),
            ),
            enriched,
            FactorLoadings.default(),
            cancellation_rates=rates,
            fx=self.store.table("fx_rates"),
            as_of=pd.Timestamp(self.store.config.as_of),
            calendar_events=self.calendar,
            plan_id=plan_id,
        )

    def _exact_items(self, request: PlanParameters, *, include_fast: bool = False) -> pd.DataFrame:
        items = self._filtered_items(request)
        if len(items) <= 300:
            return items
        selected = screen(
            score_items(items, distributions=purchase_distributions(items)),
            k=300,
            max_destination_share=1,
        )
        keep = items["item_id"].isin(selected)
        if request.locked_quantities:
            keep |= items["offer_id"].isin(request.locked_quantities)
        if include_fast:
            allocation = allocate_greedy(
                items,
                request.budget,
                request.max_destination_share,
                request.max_supplier_share,
                distributions=purchase_distributions(items),
                minimum_quantities=locked_minimums(items, request.locked_quantities),
            )
            # Retain the full-budget portfolio beyond the ranked active block.
            keep |= allocation.quantities > 0
        return items.loc[keep]

    def make_exact_plan(
        self,
        request: PlanParameters,
        *,
        seed: int = 7,
        progress: Callable[[float, str], None] = _no_progress,
        time_limit: float = 20,
    ) -> PlanResult:
        """Solve whole-lot purchases with 256 draws and a 10,000-draw reference guard.

        Budget and caps are in INR/fractions. The explicit seed controls simulation;
        progress reports phase boundaries and permits cooperative cancellation.
        Optimize 64 ranked lines jointly, retaining the other full-universe fast
        purchases as fixed scenario contributions. The fast allocation supplies
        objective floors on both optimization and reference reporting samples.
        At zero risk, worst-case reallocation loss is capped at 0.5% of the
        fast plan's forecast profit to limit changes in realized outcomes.
        """
        started = perf_counter()
        self.validate_offer_controls(request)
        progress(0.05, "Building inputs")
        items = self._exact_items(request, include_fast=True)
        universe = self._filtered_items(request)
        fast = allocate_greedy(
            universe,
            request.budget,
            request.max_destination_share,
            request.max_supplier_share,
            distributions=purchase_distributions(universe),
            minimum_quantities=locked_minimums(universe, request.locked_quantities),
        )
        incumbent = (
            pd.Series(fast.quantities, index=universe.index)
            .loc[items.index]
            .to_numpy(dtype=np.int64)
        )
        inputs = self.scenario_inputs(items)
        progress(0.15, "Generating scenarios")
        # Optimization/reporting use calibrated net demand; counterfactual gross units
        # are needed only for independent cancellation stress simulations.
        in_sample = replace(inputs.draw(n_scenarios=256, seed=seed), gross_demand=None)
        reporting = replace(inputs.draw(n_scenarios=10_000, seed=seed + 1), gross_demand=None)
        free_item_ids = tuple(
            screen(
                score_items(items, distributions=purchase_distributions(items)),
                k=64,
                max_destination_share=1,
            )
        )
        minimum_quantities = locked_minimums(items, request.locked_quantities)
        if minimum_quantities is not None:
            free_item_ids = tuple(
                dict.fromkeys((*free_item_ids, *items.loc[minimum_quantities > 0, "item_id"]))
            )
        max_reallocation_loss = None
        if request.risk_aversion == 0:
            p, c, v = (
                universe[column].to_numpy(dtype=np.float64)
                for column in ("selling_price", "unit_cost", "salvage_value")
            )
            fast_profit = float(
                expected_profit(purchase_distributions(universe), fast.quantities, p, c, v).sum()
            )
            max_reallocation_loss = 0.005 * max(0.0, fast_profit)
        progress(0.3, "Solving")
        solution = solve_portfolio(
            items,
            in_sample,
            request.budget,
            request.risk_aversion,
            request.alpha,
            request.max_destination_share,
            request.max_supplier_share,
            time_limit=time_limit,
            incumbent_quantities=incumbent,
            free_item_ids=free_item_ids,
            reference_scenarios=reporting,
            max_reallocation_loss=max_reallocation_loss,
            minimum_quantities=minimum_quantities,
        )
        if not solution.feasible:
            raise ValueError(f"No feasible portfolio: {solution.message}")
        if solution.fallback:
            logger.warning("Exact planning used greedy fallback: %s", solution.message)
        progress(0.75, "Evaluating")
        evaluation = evaluate_portfolio(items, solution.quantities, reporting)
        return self._plan_result(
            request,
            items,
            solution.quantities,
            started,
            evaluation,
            solution.solver,
            scenarios=in_sample,
            free_item_ids=free_item_ids,
        )

    def frontier(
        self,
        request: PlanParameters,
        *,
        risk_aversions: tuple[float, ...] = (0, 0.1, 0.25, 0.5, 1, 2),
        budget_multipliers: tuple[float, ...] = (1,),
        seed: int = 7,
        progress: Callable[[float, str], None] = _no_progress,
        time_limit: float = 10,
    ) -> tuple[tuple[tuple[PlanParameters, PlanResult], ...], int]:
        """Return durable-plan-ready frontier points for each INR budget and risk weight.

        All points share 256 optimization and 10,000 fresh reporting draws.
        For several budgets the recommended knee belongs to the base-nearest
        budget; each budget's knee is selected by the frontier solver.
        """
        self.validate_offer_controls(request, budget_multipliers=budget_multipliers)
        progress(0.05, "Building inputs")
        items = self._exact_items(request)
        minimum_quantities = locked_minimums(items, request.locked_quantities)
        inputs = self.scenario_inputs(items)
        progress(0.15, "Generating scenarios")
        in_sample = inputs.draw(n_scenarios=256, seed=seed)
        out_sample = inputs.draw(n_scenarios=10_000, seed=seed + 1)
        results: list[tuple[PlanParameters, PlanResult]] = []
        knee = 0
        recommended = min(
            range(len(budget_multipliers)), key=lambda i: abs(budget_multipliers[i] - 1)
        )
        for i, multiplier in enumerate(budget_multipliers):
            progress(0.3 + 0.55 * i / len(budget_multipliers), "Solving frontier")
            started = perf_counter()
            frontier = efficient_frontier(
                items,
                in_sample,
                out_sample,
                request.budget * multiplier,
                risk_aversions,
                request.alpha,
                request.max_destination_share,
                request.max_supplier_share,
                time_limit=time_limit,
                minimum_quantities=minimum_quantities,
            )
            progress(0.3 + 0.55 * (i + 1) / len(budget_multipliers), "Evaluating frontier")
            if i == recommended:
                knee = len(results) + frontier.knee_index
            for point in frontier.points:
                parameters = replace(
                    request,
                    budget=request.budget * multiplier,
                    risk_aversion=point.risk_aversion,
                    mode="exact",
                )
                evaluation = evaluate_portfolio(items, point.solution.quantities, out_sample)
                results.append(
                    (
                        parameters,
                        self._plan_result(
                            parameters,
                            items,
                            point.solution.quantities,
                            started,
                            evaluation,
                            point.solution.solver,
                            scenarios=in_sample,
                        ),
                    )
                )
        return tuple(results), knee

    def simulate_risk(
        self,
        lines: Sequence[PlanLine],
        *,
        plan_id: str,
        n_scenarios: int,
        seed: int,
        stresses: Sequence[StressTest] = (),
    ) -> dict[str, object]:
        """Evaluate persisted line economics/quantities on fresh S draws; amounts are INR.

        Quantiles and economics come from the saved plan so reports remain usable
        after dataset/model changes. Observed metadata supplies dependency inputs.
        """
        frame = pd.DataFrame([asdict(line) for line in lines])
        if frame.empty:
            frame = self.items.iloc[:0].copy()
            frame["quantity"] = pd.Series(dtype="int64")
        else:
            frame["item_id"] = frame["line_id"]
            frame["travel_week"] = pd.to_datetime(frame["travel_week"])
            frame["available_units"] = frame["quantity"]
            frame["min_units"] = 0
        inputs = self.scenario_inputs(frame, plan_id=plan_id)
        return simulate_plan(
            frame,
            frame["quantity"].to_numpy(dtype=np.int64),
            inputs,
            n_scenarios,
            seed=seed,
            stresses=stresses,
        ).to_dict()
