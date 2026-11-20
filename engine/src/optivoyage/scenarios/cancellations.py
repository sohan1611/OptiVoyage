"""Observed cancellation-rate pooling and beta-binomial unit losses."""

from dataclasses import dataclass
from math import isfinite

import numpy as np
import pandas as pd
from numpy.typing import ArrayLike, NDArray

type FloatArray = NDArray[np.float32]
_BUCKETS = np.array(["0-2", "3-4", "5-8", "9+"])


def lead_buckets(leads: ArrayLike) -> NDArray[np.str_]:
    """Bucket nonnegative week leads into 0-2, 3-4, 5-8 and 9+ weeks."""
    values = np.asarray(leads, dtype=float)
    if not np.isfinite(values).all() or (values < 0).any():
        raise ValueError("Cancellation leads must be finite, nonnegative weeks")
    return np.asarray(_BUCKETS[np.searchsorted([2, 4, 8], values)], dtype=np.str_)


def _leads(items: pd.DataFrame) -> NDArray[np.float64] | None:
    if "decision_lead" in items:
        return np.asarray(items["decision_lead"], dtype=float)
    if "lead_weeks" in items:
        return np.asarray(items["lead_weeks"], dtype=float)
    for decision in ("decision_week", "offer_week"):
        if decision in items and "travel_week" in items:
            return np.asarray(
                (pd.to_datetime(items["travel_week"]) - pd.to_datetime(items[decision]))
                / pd.Timedelta(weeks=1),
                dtype=float,
            )
    return None


@dataclass(frozen=True, slots=True)
class CancellationRates:
    """Pooled unit cancellation probabilities with a configurable beta concentration.

    Table columns are dest_type, lead_bucket, booked, cancelled and rate.
    Unseen types/buckets, or items without type/lead metadata, use global_rate.
    """

    table: pd.DataFrame
    global_rate: float
    concentration: float = 20.0

    def __post_init__(self) -> None:
        if not isfinite(self.global_rate) or not 0 <= self.global_rate <= 1:
            raise ValueError("Global cancellation rate must lie within [0, 1]")
        if not isfinite(self.concentration) or self.concentration <= 0:
            raise ValueError("Beta concentration must be finite and positive")
        if not {"dest_type", "lead_bucket", "rate"}.issubset(self.table.columns):
            raise ValueError("Cancellation table requires dest_type, lead_bucket and rate")
        rates = self.table["rate"].to_numpy(float)
        if not np.isfinite(rates).all() or ((rates < 0) | (rates > 1)).any():
            raise ValueError("Cancellation rates must lie within [0, 1]")
        if self.table.duplicated(["dest_type", "lead_bucket"]).any():
            raise ValueError("Cancellation rate keys must be unique")
        object.__setattr__(self, "table", self.table.copy(deep=True))

    def for_items(self, items: pd.DataFrame) -> FloatArray:
        """Return N rate probabilities in the input item order, with global fallback."""
        column = "dest_type" if "dest_type" in items else "attr_dest_type"
        leads = _leads(items)
        if column not in items or leads is None:
            return np.full(len(items), self.global_rate, dtype=np.float32)
        keys = pd.MultiIndex.from_arrays([items[column].to_numpy(), lead_buckets(leads)])
        lookup = self.table.set_index(["dest_type", "lead_bucket"])["rate"]
        return np.asarray(lookup.reindex(keys).fillna(self.global_rate), dtype=np.float32)


def estimate_cancellation_rates(
    bookings: pd.DataFrame,
    cancellations: pd.DataFrame,
    items: pd.DataFrame,
    *,
    as_of: pd.Timestamp,
    shrinkage: float = 100.0,
    concentration: float = 20.0,
) -> CancellationRates:
    """Pool observed units by destination type/event lead on completed stays at as_of.

    Inputs use catalog product_id/dest_type and observed booking_week/cancel_week,
    stay_week and units. Rates are (cancelled + shrinkage * global_rate) /
    (booked + shrinkage), where shrinkage is in booked units. Cancellation
    events can concern older bookings, so bucket rates are capped at one.
    """
    if not isfinite(shrinkage) or shrinkage <= 0:
        raise ValueError("Cancellation shrinkage must be finite and positive booked units")
    cutoff = pd.Timestamp(as_of)
    if pd.isna(cutoff):
        raise ValueError("Cancellation estimation requires a valid as_of date")
    column = "dest_type" if "dest_type" in items else "attr_dest_type"
    if not {"product_id", column}.issubset(items.columns):
        raise ValueError("Cancellation estimation requires product_id and dest_type metadata")
    catalog = items[["product_id", column]].rename(columns={column: "dest_type"}).drop_duplicates()
    if catalog.isna().any().any() or catalog["product_id"].duplicated().any():
        raise ValueError("Each product requires exactly one nonmissing destination type")
    pooled = []
    for frame, event, name in (
        (bookings, "booking_week", "booked"),
        (cancellations, "cancel_week", "cancelled"),
    ):
        if not {"product_id", "stay_week", event, "units"}.issubset(frame.columns):
            raise ValueError(f"Observed {name} requires product_id, stay_week, {event} and units")
        events = pd.to_datetime(frame[event])
        stays = pd.to_datetime(frame["stay_week"])
        selected = frame.loc[(events <= cutoff) & (stays <= cutoff)].copy()
        if not selected["product_id"].isin(catalog["product_id"]).all():
            raise ValueError(
                "Observed cancellations/bookings contain products missing from metadata"
            )
        units = selected["units"].to_numpy(float)
        if not np.isfinite(units).all() or (units < 0).any():
            raise ValueError(
                "Observed cancellation and booking units must be finite and nonnegative"
            )
        selected = selected.merge(catalog, on="product_id", validate="many_to_one")
        leads = pd.to_datetime(selected["stay_week"]) - pd.to_datetime(selected[event])
        selected["lead_bucket"] = lead_buckets(leads / pd.Timedelta(weeks=1))
        pooled.append(
            selected.groupby(["dest_type", "lead_bucket"], observed=True)["units"]
            .sum()
            .rename(name)
        )
    table = pd.concat(pooled, axis=1).fillna(0.0).reset_index()
    total_booked = float(table["booked"].sum())
    if total_booked <= 0:
        raise ValueError("Cancellation estimation requires positive completed observed bookings")
    global_rate = min(1.0, float(table["cancelled"].sum()) / total_booked)
    table["rate"] = (
        (table["cancelled"] + shrinkage * global_rate) / (table["booked"] + shrinkage)
    ).clip(0, 1)
    return CancellationRates(table, global_rate, concentration)


def draw_cancellations(
    demand: FloatArray,
    rates: ArrayLike,
    rng: np.random.Generator,
    *,
    concentration: float = 20.0,
) -> FloatArray:
    """Draw S x N cancelled units via Beta-Binomial(D, rate*k, (1-rate)*k).

    Gross D must be finite nonnegative integer units; rates are scalar or N
    probabilities. Exact zero/one rates are deterministic, avoiding invalid beta
    parameters. Independent beta draws per scenario/item allow overdispersion.
    """
    if not isfinite(concentration) or concentration <= 0:
        raise ValueError("Beta concentration must be finite and positive")
    if demand.ndim != 2:
        raise ValueError("Gross demand must have shape (S, N)")
    if (
        not np.isfinite(demand).all()
        or (demand < 0).any()
        or (demand != np.rint(demand)).any()
        or (demand >= 2**63).any()
    ):
        raise ValueError("Gross demand must contain finite nonnegative int64-compatible units")
    probabilities = np.asarray(rates, dtype=float)
    if probabilities.ndim > 1 or (
        probabilities.ndim == 1 and len(probabilities) != demand.shape[1]
    ):
        raise ValueError("Cancellation rates must be scalar or an N-vector")
    probabilities = np.broadcast_to(probabilities, (demand.shape[1],))
    if not np.isfinite(probabilities).all() or ((probabilities < 0) | (probabilities > 1)).any():
        raise ValueError("Cancellation rates must lie within [0, 1]")
    result = np.zeros_like(demand)
    certain = probabilities == 1
    result[:, certain] = demand[:, certain]
    active = (probabilities > 0) & (probabilities < 1)
    if active.any():
        rates_active = probabilities[active]
        beta = rng.beta(
            rates_active * concentration,
            (1 - rates_active) * concentration,
            size=(len(demand), int(active.sum())),
        )
        result[:, active] = rng.binomial(demand[:, active].astype(np.int64), beta)
    return result
