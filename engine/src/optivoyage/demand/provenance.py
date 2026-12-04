"""Observed transactions, training targets and decision-horizon demand in units."""

from collections.abc import Mapping

import pandas as pd

from optivoyage.data.store import DatasetStore
from optivoyage.demand.baseline import QUANTILE_COLUMNS
from optivoyage.demand.remaining import PickupProfile, estimate_remaining, net_on_books
from optivoyage.domain.time import week_start


def remaining_for_planning(
    store: DatasetStore,
    items: pd.DataFrame,
    profiles: Mapping[str, PickupProfile],
    *,
    searches_available: bool,
) -> pd.DataFrame:
    """Use the planning forecast for net arrivals, including reservation-only datasets."""
    from optivoyage.demand.booking_remaining import apply_booking_remaining

    items[QUANTILE_COLUMNS] = estimate_remaining(
        items, profiles, as_of=pd.Timestamp(store.config.as_of)
    )
    return apply_booking_remaining(
        store,
        items,
        decision=week_start(store.config.as_of),
        seed=store.config.seed,
        inclusive=False,
        searches_available=searches_available,
    )


def visible_transactions(
    store: DatasetStore, table: str, event_week: str
) -> tuple[dict[str, pd.DataFrame], pd.DataFrame]:
    """Group public weekly unit transactions by product at the dataset cutoff."""
    rows = store.table(table)
    rows = rows.loc[rows[event_week] <= pd.Timestamp(store.config.as_of)]
    return {str(key): frame for key, frame in rows.groupby("product_id", sort=False)}, rows.iloc[:0]


def demand_series(
    store: DatasetStore,
    forecast: pd.DataFrame,
    history: pd.DataFrame,
    bookings: pd.DataFrame,
    cancellations: pd.DataFrame,
    profiles: Mapping[str, PickupProfile],
    candidates: pd.DataFrame,
    *,
    searches_available: bool,
) -> list[dict[str, object]]:
    """Return completed training labels and live remaining quantiles for one product."""
    cutoff = pd.Timestamp(store.config.as_of)
    future = forecast[["product_id", "stay_week", *QUANTILE_COLUMNS]].rename(
        columns={"stay_week": "travel_week"}
    )
    future["on_books"] = net_on_books(future, bookings, cancellations, as_of=cutoff)
    # Existing candidates retain the exact planner results, including a direct net-arrival fit.
    remaining_columns = ["travel_week", *QUANTILE_COLUMNS]
    planned = candidates[remaining_columns]
    unplanned = future.loc[~future["travel_week"].isin(planned["travel_week"])].copy()
    if not unplanned.empty:
        unplanned = remaining_for_planning(
            store, unplanned, profiles, searches_available=searches_available
        )
        planned = pd.concat([planned, unplanned[remaining_columns]], ignore_index=True)
    remaining = planned.set_index("travel_week").to_dict("index")
    targets = history.set_index("stay_week")[["final_bookings", "target_unconstrained"]].to_dict(
        "index"
    )
    accepted = bookings.groupby("stay_week")["units"].sum()
    cancelled = cancellations.groupby("stay_week")["units"].sum()
    rows: list[dict[str, object]] = []
    for week in sorted(targets.keys() | remaining.keys()):
        target = targets.get(week)
        observed = int(accepted.get(week, 0)) - int(cancelled.get(week, 0))
        rows.append(
            {
                "stay_week": pd.Timestamp(week).date(),
                "observed_net_bookings": observed,
                "reconstructed_demand": None if target is None else target["target_unconstrained"],
                "censoring_corrected": (
                    None
                    if target is None
                    else target["target_unconstrained"] > target["final_bookings"]
                ),
                "reconstruction_reason": (
                    "Training targets are available for completed stay weeks only."
                    if target is None
                    else None
                ),
                "on_books": max(0, observed),
                "remaining_demand": remaining.get(week, dict.fromkeys(QUANTILE_COLUMNS, 0.0)),
            }
        )
    return rows


def pickup_curve(
    store: DatasetStore,
    selected: pd.Timestamp,
    bookings: pd.DataFrame,
    cancellations: pd.DataFrame,
    history: pd.DataFrame,
) -> dict[str, object]:
    """Compare cumulative net units at matching leads for completed same-product stays."""
    cutoff = week_start(store.config.as_of)
    first = week_start(store.config.history_start)
    cohorts = history.loc[history["stay_week"] < cutoff, "stay_week"]
    events = pd.concat(
        [
            bookings.rename(columns={"booking_week": "event_week"}),
            cancellations.rename(columns={"cancel_week": "event_week"}).assign(
                units=-cancellations["units"]
            ),
        ],
        ignore_index=True,
    )
    events["lead"] = (events["stay_week"] - events["event_week"]).dt.days // 7
    by_lead = events.pivot_table(index="stay_week", columns="lead", values="units", aggfunc="sum")
    earliest = int(events["lead"].max()) if not events.empty else 0
    leads = range(max(earliest, (selected - cutoff).days // 7), -1, -1)
    curves = (
        by_lead.reindex(index=[*cohorts, selected], columns=list(leads)).fillna(0).cumsum(axis=1)
    )
    points = []
    for lead in leads:
        event_week = selected - pd.Timedelta(weeks=lead)
        if not first <= event_week <= cutoff:
            continue
        comparable = cohorts.loc[cohorts - pd.Timedelta(weeks=lead) >= first]
        points.append(
            {
                "weeks_before_travel": lead,
                "observed_net_bookings": int(curves.at[selected, lead]),
                "historical_average": (
                    float(curves.loc[comparable, lead].mean()) if not comparable.empty else None
                ),
                "historical_sample_count": len(comparable),
                "historical_reason": (
                    "No completed same-product stays cover this lead." if comparable.empty else None
                ),
            }
        )
    accepted = int(bookings.loc[bookings["stay_week"].isin(cohorts), "units"].sum())
    cancelled = int(cancellations.loc[cancellations["stay_week"].isin(cohorts), "units"].sum())
    return {
        "points": points,
        "cancellation_rate": cancelled / accepted if accepted else None,
        "cancellation_rate_reason": (
            None if accepted else "No accepted bookings for completed same-product stays."
        ),
    }
