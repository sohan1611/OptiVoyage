"""Realized seasonal P&L from the twin's hidden demand, read only after decisions.

Each candidate row is one product and travel week. Realized net demand is the
twin's true (unconstrained) demand reduced by the observed cancellation share of
that stay week, rounded to whole units. Units sell at the realized average
booked price (the row's selling price when nothing was booked); units priced
below salvage are withheld and salvaged. Unsold units recover the salvage value.
Lost sales count realized demand above the units bought on stocked rows only.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from optivoyage.backtest.models import BacktestResult, SeasonId, StrategyId
from optivoyage.data.store import DatasetStore

FloatArray = NDArray[np.float64]
KEYS = ["product_id", "stay_week"]


@dataclass(frozen=True, slots=True)
class Realized:
    """Per-row realized net demand (whole units) and selling price (INR), in item order."""

    demand: FloatArray
    price: FloatArray


def evaluation_store(store: DatasetStore) -> DatasetStore:
    """Return the same dataset opened for evaluation-only hidden reads."""
    return type(store)(store.path, store.manifest, store.config, True, store.validate)


def realized_outcomes(hidden: DatasetStore, items: pd.DataFrame) -> Realized:
    """Join hidden true demand and observed cancellations/prices onto candidate rows."""
    truth = hidden.hidden("ground_truth_demand")[[*KEYS, "true_demand"]]
    bookings = hidden.table("bookings")
    booked = (
        bookings.assign(revenue=bookings["units"] * bookings["avg_price"])
        .groupby(KEYS, as_index=False)[["units", "revenue"]]
        .sum()
    )
    cancelled = (
        hidden.table("cancellations")
        .groupby(KEYS, as_index=False)["units"]
        .sum()
        .rename(columns={"units": "cancelled"})
    )
    frame = (
        items[["product_id", "travel_week", "selling_price"]]
        .rename(columns={"travel_week": "stay_week"})
        .merge(truth, on=KEYS, how="left", validate="one_to_one")
        .merge(booked, on=KEYS, how="left", validate="one_to_one")
        .merge(cancelled, on=KEYS, how="left", validate="one_to_one")
    )
    units = frame["units"].fillna(0).to_numpy(dtype=np.float64)
    rate = np.clip(
        np.divide(
            frame["cancelled"].fillna(0).to_numpy(dtype=np.float64),
            units,
            out=np.zeros(len(frame)),
            where=units > 0,
        ),
        0.0,
        1.0,
    )
    demand = np.rint(frame["true_demand"].fillna(0).to_numpy(dtype=np.float64) * (1 - rate))
    revenue = frame["revenue"].fillna(0).to_numpy(dtype=np.float64)
    price = np.where(
        units > 0,
        np.divide(revenue, units, out=np.zeros(len(frame)), where=units > 0),
        frame["selling_price"].to_numpy(dtype=np.float64),
    )
    return Realized(np.asarray(demand, dtype=np.float64), np.asarray(price, dtype=np.float64))


def realized_result(
    strategy: StrategyId,
    season: SeasonId,
    items: pd.DataFrame,
    quantities: NDArray[np.int64],
    realized: Realized,
    cvar_95: float | None,
) -> BacktestResult:
    """Account one portfolio: profit = sales revenue + salvage - spend, all INR."""
    q = np.asarray(quantities, dtype=np.float64)
    cost = items["unit_cost"].to_numpy(dtype=np.float64)
    salvage = items["salvage_value"].to_numpy(dtype=np.float64)
    sellable = realized.price >= salvage
    sales = np.where(sellable, np.minimum(q, realized.demand), 0.0)
    unsold = q - sales
    spend = float(q @ cost)
    profit = float(sales @ realized.price + unsold @ salvage - spend)
    stocked = q > 0
    bought = float(q.sum())
    return BacktestResult(
        strategy=strategy,
        season=season,
        spend=spend,
        realized_profit=profit,
        realized_roi=profit / spend if spend > 0 else 0.0,
        sell_through=float(sales.sum()) / bought if bought > 0 else 0.0,
        unsold_units=int(np.rint(unsold.sum())),
        unsold_cost=float(unsold @ cost),
        lost_sales_units=int(np.rint(np.maximum(0.0, realized.demand - q)[stocked].sum())),
        cvar_95=cvar_95,
    )
