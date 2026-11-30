"""Refit on strictly pre-decision events, without loading or writing registered models."""

import logging
from dataclasses import dataclass

import numpy as np
import pandas as pd

from optivoyage.backtest.models import SeasonSpec
from optivoyage.backtest.seasons import SeasonWindow
from optivoyage.data.store import DatasetStore
from optivoyage.demand.backtest import _OriginStore
from optivoyage.demand.baseline import QUANTILE_COLUMNS
from optivoyage.demand.booking_remaining import apply_booking_remaining
from optivoyage.demand.lgbm import LightGBMQuantileForecaster
from optivoyage.demand.remaining import (
    DEFAULT_LONG_LEAD_PICKUP,
    MAX_LONG_PICKUP_LEAD,
    MIN_LONG_PICKUP_LEAD,
    estimate_remaining,
    estimate_sales_retention,
    fit_pickup_profiles,
    net_on_books,
)
from optivoyage.demand.scenarios import RemainingScenarioInputs
from optivoyage.features.modeling import FeatureTable, build_modeling_table
from optivoyage.optimize.economics import build_economics
from optivoyage.optimize.sale_price import DEFAULT_SALE_PRICE_CALIBRATION
from optivoyage.risk.inputs import ScenarioInputs
from optivoyage.scenarios import FactorLoadings, QuantileMarginals, estimate_cancellation_rates

logger = logging.getLogger(__name__)
KEYS = ["product_id", "stay_week"]


class NoSeasonOffersError(ValueError):
    """The decision and travel dates are valid but no eligible supply is visible."""


@dataclass(frozen=True, slots=True)
class SeasonContext:
    """Observed-only candidate rows, fitted forecast and scenario inputs in item order."""

    window: SeasonWindow
    snapshot: DatasetStore
    features: FeatureTable
    model: LightGBMQuantileForecaster
    items: pd.DataFrame

    def scenario_inputs(self) -> ScenarioInputs:
        """Return joint remaining-demand/cancellation/price/FX inputs from visible facts."""
        items = self.items
        rates = estimate_cancellation_rates(
            self.snapshot.table("bookings"),
            self.snapshot.table("cancellations"),
            self.features.frame.rename(columns={"attr_dest_type": "dest_type"}),
            as_of=pd.Timestamp(self.snapshot.config.as_of),
        )
        return RemainingScenarioInputs(
            QuantileMarginals.from_quantiles(
                items["item_id"].tolist(), values=items[QUANTILE_COLUMNS].to_numpy(float)
            ),
            items,
            FactorLoadings.default(),
            cancellation_rates=rates,
            fx=self.snapshot.table("fx_rates"),
            as_of=self.window.decision_date,
        )


def build_point_in_time(
    store: DatasetStore,
    window: SeasonWindow,
    *,
    seed: int,
    sale_price_calibration: bool = DEFAULT_SALE_PRICE_CALIBRATION,
    long_lead_pickup: bool = DEFAULT_LONG_LEAD_PICKUP,
) -> SeasonContext:
    """Refit seven quantiles on completed pre-decision stays and return seasonal offer rows.

    Weekly observations are strict: the latest visible event is the Monday before
    the decision. Calendar events and static product dimensions are known ahead.
    Offers use their latest visible alternative and its offered availability,
    subject to the quote expiry and supplier release deadline. Missing prior-year booked
    units/revenue mean zero; no later observations fill them. No hidden tables or
    latest-model registry are accessed. Forecasting uses the portable Fourier
    seasonality backend and a single CPU thread for deterministic refits.
    """
    snapshot = _OriginStore(
        store.path,
        store.manifest,
        store.config.model_copy(
            update={
                "as_of": (window.decision_date - pd.Timedelta(weeks=1)).date(),
                "horizon_end": window.weeks[-1].date(),
            }
        ),
        allow_hidden=False,
        validate=store.validate,
    )
    window_leads = {(week - window.decision_date).days // 7 for week in window.weeks}
    leads = tuple(sorted({4, 8, 12} | window_leads))
    # The general builder only materializes decisions through its as-of Monday.
    # Rebuild prediction rows with the true decision clock; event reads stay strict.
    prediction_store = _DecisionStore(
        snapshot.path,
        snapshot.manifest,
        snapshot.config.model_copy(update={"as_of": window.decision_date.date()}),
        allow_hidden=False,
        validate=snapshot.validate,
    )
    economics = build_economics(
        prediction_store,
        sale_price_calibration=sale_price_calibration,
        include_decision_week=False,
    )
    release = economics["travel_week"] - pd.to_timedelta(economics["release_days"], unit="D")
    economics = economics.loc[
        economics["travel_week"].isin(window.weeks)
        & release.ge(window.decision_date)
        & economics["available_units"].gt(0)
    ]
    if isinstance(window.season, SeasonSpec) and window.season.destination_ids:
        economics = economics.loc[economics["destination_id"].isin(window.season.destination_ids)]
    if economics.empty:
        raise NoSeasonOffersError(
            f"No visible supplier offers with quotes for season {window.season.value}"
        )
    features = build_modeling_table(snapshot, decision_leads=leads)
    prediction_features = build_modeling_table(prediction_store, decision_leads=leads)
    future = prediction_features.frame.loc[
        prediction_features.frame["stay_week"].isin(window.weeks)
        & prediction_features.frame["decision_week"].eq(window.decision_date)
    ].copy()
    model = LightGBMQuantileForecaster(seed=seed, backend="fourier", n_jobs=1).fit(features)
    forecast = model.predict(future)
    items = economics.merge(
        forecast.rename(columns={"stay_week": "travel_week"}),
        on=["product_id", "travel_week"],
        validate="one_to_one",
    )
    if items.empty:
        raise ValueError(f"No forecast rows for visible offers in season {window.season.value}")
    dims = snapshot.table("destinations")[["destination_id", "region", "dest_type", "currency"]]
    items = items.merge(dims, on="destination_id", validate="many_to_one")
    bookings = snapshot.table("bookings")
    items["on_books"] = net_on_books(
        items,
        bookings,
        snapshot.table("cancellations"),
        as_of=window.decision_date,
    )
    # The pickup profile is indexed from the last visible week, one before the decision.
    profiles = fit_pickup_profiles(
        snapshot, max_lead=max(snapshot.config.dynamics.max_lead_weeks, max(window_leads) + 1)
    )
    items[QUANTILE_COLUMNS] = estimate_remaining(
        items,
        profiles,
        as_of=pd.Timestamp(snapshot.config.as_of),
        long_lead_store=(
            snapshot
            if long_lead_pickup
            and MIN_LONG_PICKUP_LEAD <= min(window_leads) <= MAX_LONG_PICKUP_LEAD
            else None
        ),
    )
    items["sales_retention"] = estimate_sales_retention(
        items, profiles, as_of=pd.Timestamp(snapshot.config.as_of)
    )
    items = apply_booking_remaining(
        prediction_store, items, decision=window.decision_date, seed=seed
    )
    prior = bookings.assign(revenue=bookings["units"] * bookings["avg_price"])
    prior = prior.groupby(KEYS, as_index=False)[["units", "revenue"]].sum()
    prior["stay_week"] += pd.Timedelta(weeks=52)
    items = items.merge(
        prior.rename(
            columns={
                "stay_week": "travel_week",
                "units": "last_year_units",
                "revenue": "last_year_revenue",
            }
        ),
        on=["product_id", "travel_week"],
        how="left",
        validate="one_to_one",
    )
    items[["last_year_units", "last_year_revenue"]] = items[
        ["last_year_units", "last_year_revenue"]
    ].fillna(0)
    items["decision_week"] = window.decision_date
    if not items["last_year_units"].sum():
        logger.warning(
            "%s has no matched prior-year bookings; historical strategies buy zero",
            window.season.value,
        )
    items = items.sort_values("item_id").reset_index(drop=True)
    # Keep large mutable tables out of generated contract records.
    assert model.training_cutoff is not None
    assert model.training_cutoff < window.decision_date
    assert np.isfinite(items[QUANTILE_COLUMNS].to_numpy(float)).all()
    return SeasonContext(window, snapshot, features, model, items)


class _DecisionStore(DatasetStore):
    """Prediction clock at the decision, with strictly earlier weekly observations."""

    def table(self, name: str) -> pd.DataFrame:
        from optivoyage.twin.simulator import EVENT_WEEKS

        frame = super().table(name)
        if name in EVENT_WEEKS:
            frame = frame.loc[frame[EVENT_WEEKS[name]] < pd.Timestamp(self.config.as_of)].copy()
        return frame
