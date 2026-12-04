"""Decision-horizon net-arrival forecasts when only reservation transactions are available."""

import logging
from dataclasses import dataclass

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from optivoyage.data.store import DatasetStore
from optivoyage.demand.baseline import QUANTILE_COLUMNS
from optivoyage.features.modeling import FeatureTable, build_modeling_table
from optivoyage.twin.simulator import EVENT_WEEKS

KEYS = ["product_id", "stay_week"]
logger = logging.getLogger(__name__)


def arrival_scale(rows: pd.DataFrame) -> NDArray[np.float64]:
    """Return a positive visible-cohort scale in units, independent of future arrival labels."""
    return np.asarray(
        np.maximum(
            1.0,
            rows["pace_on_hand"].clip(lower=0).fillna(0).to_numpy(float)
            + rows["hist_trailing_8w_mean"].fillna(0).to_numpy(float),
        ),
        dtype=np.float64,
    )


def net_arrival_targets(
    rows: pd.DataFrame,
    bookings: pd.DataFrame,
    cancellations: pd.DataFrame,
    *,
    inclusive: bool = True,
) -> NDArray[np.float64]:
    """Return N net arrivals at/after each decision Monday, clipped at zero in whole units.

    Inputs must contain only observations visible at the fit cutoff and completed
    stay cohorts. Earlier reservations' later cancellations remain deductions,
    matching the planner's realized-demand contract. Equality belongs to arrivals,
    so historical predictors must exclude the decision week's transactions.
    With inclusive=False that bucket is already observed and only later
    transactions contribute to the label.
    """

    def future(frame: pd.DataFrame, event: str) -> NDArray[np.float64]:
        if frame.empty:
            return np.zeros(len(rows))
        facts = frame.groupby([*KEYS, event], as_index=False)["units"].sum()
        facts = facts.sort_values(event)
        facts["prior_units"] = facts.groupby(KEYS, observed=True)["units"].cumsum()
        totals = facts.groupby(KEYS)["units"].sum()
        left = rows[[*KEYS, "decision_week"]].assign(_row=np.arange(len(rows)))
        joined = pd.merge_asof(
            left.sort_values("decision_week"),
            facts,
            left_on="decision_week",
            right_on=event,
            by=KEYS,
            allow_exact_matches=not inclusive,
        ).sort_values("_row")
        return np.asarray(
            totals.reindex(pd.MultiIndex.from_frame(rows[KEYS]), fill_value=0).to_numpy(float)
            - joined["prior_units"].fillna(0).to_numpy(float),
            dtype=np.float64,
        )

    return np.maximum(0, future(bookings, "booking_week") - future(cancellations, "cancel_week"))


@dataclass(frozen=True, slots=True)
class _DecisionHistory(DatasetStore):
    """Expose start-of-week decisions to prior buckets, or allow an observed as-of bucket."""

    include_current_week: bool = False

    def table(self, name: str) -> pd.DataFrame:
        frame = DatasetStore.table(self, name)
        if name in EVENT_WEEKS:
            event = EVENT_WEEKS[name]
            visible = (
                frame[event].le(pd.Timestamp(self.config.as_of))
                if self.include_current_week
                else frame[event].lt(pd.Timestamp(self.config.as_of))
            )
            frame = frame.loc[visible].copy()
            if not self.include_current_week:
                frame[event] += pd.Timedelta(weeks=1)
        return frame


def booking_remaining_forecast(
    store: DatasetStore,
    *,
    decision: pd.Timestamp,
    leads: tuple[int, ...],
    seed: int,
    inclusive: bool = True,
) -> pd.DataFrame:
    """Fit seven calibrated net-arrival quantiles from completed reservation-only cohorts.

    Historical features see strictly earlier weekly transactions, and labels use
    the same post-decision net arrivals as realized evaluation. The last eight
    completed stay weeks calibrate uncertainty. Product identity distinguishes
    anonymous room codes without inferring quality from their labels. No source
    name, evaluation-season outcome or unobserved search demand is used.
    """
    from optivoyage.demand.lgbm import LightGBMQuantileForecaster

    config = store.config.model_copy(update={"as_of": decision.date()})
    view = _DecisionHistory(
        store.path,
        store.manifest,
        config,
        validate=store.validate,
        include_current_week=not inclusive,
    )
    table = build_modeling_table(view, decision_leads=leads)
    rows = table.frame.copy()
    completed = rows["stay_week"] < decision
    rows["is_train"] = completed
    bookings = store.table("bookings")
    cancellations = store.table("cancellations")
    bookings = bookings.loc[
        (
            (bookings["booking_week"] < decision)
            if inclusive
            else (bookings["booking_week"] <= decision)
        )
        & (bookings["stay_week"] < decision)
    ]
    cancellations = cancellations.loc[
        (
            (cancellations["cancel_week"] < decision)
            if inclusive
            else (cancellations["cancel_week"] <= decision)
        )
        & (cancellations["stay_week"] < decision)
    ]
    rows.loc[completed, "target_unconstrained"] = net_arrival_targets(
        rows.loc[completed], bookings, cancellations, inclusive=inclusive
    )
    rows.loc[~completed, "target_unconstrained"] = np.nan
    rows["attr_product_id"] = rows["product_id"].astype("category")
    columns = (*table.feature_columns, "attr_product_id")
    categories = (*table.categorical_columns, "attr_product_id")
    scale = arrival_scale(rows)

    def fit(mask: pd.Series, normalized: bool) -> LightGBMQuantileForecaster:
        training = rows.copy()
        training["is_train"] = mask
        if normalized:
            training["target_unconstrained"] = training["target_unconstrained"] / scale
        return LightGBMQuantileForecaster(seed=seed, backend="fourier", n_jobs=1).fit(
            FeatureTable(training, columns, categories, table.target_columns)
        )

    def predict(
        model: LightGBMQuantileForecaster, subset: pd.DataFrame, normalized: bool
    ) -> pd.DataFrame:
        result = model.predict(subset)
        if normalized:
            result[QUANTILE_COLUMNS] *= arrival_scale(subset)[:, None]
        return result

    # Evaluate extrapolation on completed historical weeks with a true earlier
    # origin: no training stay is as late as any scored decision. Select using
    # count-unit pinball loss, never the current season's profits or outcomes.
    weeks = pd.DatetimeIndex(rows.loc[completed, "stay_week"].unique()).sort_values()
    validation = completed & rows["stay_week"].isin(weeks[-8:])
    origin = rows.loc[validation, "decision_week"].min()
    prefix = completed & rows["stay_week"].lt(origin)
    normalized = False
    losses: dict[str, float] = {}
    if rows.loc[prefix, "stay_week"].nunique() >= 20:
        target = rows.loc[validation, "target_unconstrained"].to_numpy(float)
        for name, scaled in (("raw", False), ("scaled", True)):
            candidate = fit(prefix, scaled)
            values = predict(candidate, rows.loc[validation], scaled)[QUANTILE_COLUMNS].to_numpy(
                float
            )
            error = target[:, None] - values
            tau = np.array([0.05, 0.10, 0.25, 0.50, 0.75, 0.90, 0.95])
            losses[name] = float(np.maximum(tau * error, (tau - 1) * error).mean())
        normalized = losses["scaled"] < losses["raw"]
    else:
        logger.warning(
            "Too little earlier history for net-arrival scale selection; fitting raw counts"
        )
    model = fit(completed, normalized)
    prediction = rows.loc[~completed & rows["decision_week"].eq(decision)]
    result = predict(model, prediction, normalized)
    result["remaining_method"] = "direct_net_arrivals"
    result["sales_retention"] = 1.0
    result["remaining_scaling"] = "visible_cohort" if normalized else "raw_counts"
    return result[
        [*KEYS, *QUANTILE_COLUMNS, "remaining_method", "sales_retention", "remaining_scaling"]
    ]


def has_visible_search_history(store: DatasetStore) -> bool:
    """Check whether search observations exist at or before this dataset's cutoff."""
    searches = store.table("searches")
    return bool((searches["search_week"] <= pd.Timestamp(store.config.as_of)).any())


def apply_booking_remaining(
    store: DatasetStore,
    items: pd.DataFrame,
    *,
    decision: pd.Timestamp,
    seed: int,
    inclusive: bool = True,
    searches_available: bool | None = None,
) -> pd.DataFrame:
    """Use direct net arrivals only when the current dataset view has no visible searches.

    Callers that already checked the same dataset revision and cutoff may supply
    that result to avoid re-reading the search table.
    """
    if items.empty:
        return items
    if searches_available is None:
        searches_available = has_visible_search_history(store)
    if searches_available:
        return items
    leads = tuple(
        sorted(set(((items["travel_week"] - decision).dt.days // 7).tolist()) | {4, 8, 12})
    )
    forecast = booking_remaining_forecast(
        store, decision=decision, leads=leads, seed=seed, inclusive=inclusive
    )
    result = items.drop(columns=[*QUANTILE_COLUMNS, "sales_retention"], errors="ignore").merge(
        forecast.rename(columns={"stay_week": "travel_week"}),
        on=["product_id", "travel_week"],
        how="left",
        validate="one_to_one",
    )
    if result[QUANTILE_COLUMNS].isna().any().any():
        raise ValueError("Direct net-arrival forecast is missing a requested product/travel week")
    return result
