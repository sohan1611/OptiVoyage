"""Realized seasonal P&L from the twin's hidden demand, read only after decisions.

Each candidate row is one product and travel week. Servable demand is accepted
bookings arriving at or after the decision minus cancellations arriving in that
same window, clipped at zero. Units sell at that window's average booked price (the row's selling price when nothing was booked); units priced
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
    """Per-row servable realized net demand (whole units) and INR price, in item order."""

    demand: FloatArray
    price: FloatArray


def evaluation_store(store: DatasetStore) -> DatasetStore:
    """Return the same dataset opened for evaluation-only hidden reads."""
    return type(store)(store.path, store.manifest, store.config, True, store.validate)


def realized_outcomes(hidden: DatasetStore, items: pd.DataFrame) -> Realized:
    """Return net arrivals at/after decision_week and their observed INR selling prices.

    No earlier accepted bookings or unmet historical searches enter the demand
    ceiling. The same realized window is used for every strategy and the oracle.
    """
    keys = items[["product_id", "travel_week", "decision_week"]].rename(
        columns={"travel_week": "stay_week"}
    )
    bookings = hidden.table("bookings").merge(keys, on=KEYS, validate="many_to_one")
    bookings = bookings.loc[bookings["booking_week"] >= bookings["decision_week"]]
    booked = (
        bookings.assign(revenue=bookings["units"] * bookings["avg_price"])
        .groupby(KEYS, as_index=False)[["units", "revenue"]]
        .sum()
    )
    cancellations = hidden.table("cancellations").merge(keys, on=KEYS, validate="many_to_one")
    cancellations = cancellations.loc[
        cancellations["cancel_week"] >= cancellations["decision_week"]
    ]
    cancelled = (
        cancellations.groupby(KEYS, as_index=False)["units"]
        .sum()
        .rename(columns={"units": "cancelled"})
    )
    frame = (
        items[["product_id", "travel_week", "selling_price"]]
        .rename(columns={"travel_week": "stay_week"})
        .merge(booked, on=KEYS, how="left", validate="one_to_one")
        .merge(cancelled, on=KEYS, how="left", validate="one_to_one")
    )
    units = frame["units"].fillna(0).to_numpy(dtype=np.float64)
    demand = np.maximum(0, units - frame["cancelled"].fillna(0).to_numpy(dtype=np.float64))
    revenue = frame["revenue"].fillna(0).to_numpy(dtype=np.float64)
    price = np.divide(
        revenue,
        units,
        out=frame["selling_price"].to_numpy(dtype=np.float64, copy=True),
        where=units > 0,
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
