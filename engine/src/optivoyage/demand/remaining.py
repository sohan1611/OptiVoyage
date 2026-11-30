"""Point-in-time pickup and calibrated net bookings still to come."""

import logging
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, replace
from typing import Any, Self

import numpy as np
import pandas as pd
from numpy.typing import ArrayLike, NDArray
from scipy.optimize import minimize_scalar

from optivoyage.data.store import DatasetStore
from optivoyage.demand.baseline import QUANTILES
from optivoyage.domain.time import week_start

logger = logging.getLogger(__name__)
SEGMENT = ["destination_id", "kind"]
KEYS = ["product_id", "stay_week"]
MIN_LONG_PICKUP_LEAD = 12
MAX_LONG_PICKUP_LEAD = 15
DEFAULT_LONG_LEAD_PICKUP = False
LONG_PICKUP_VALIDATION_LEADS = (12, 14, 16)


def pickup_estimate(
    total: ArrayLike, on_books: ArrayLike, share: ArrayLike, strength: ArrayLike = 1.0
) -> NDArray[np.float64]:
    """Blend N gross-total forecasts and multiplicative net pickup into future net units.

    The pickup weight is b*s/(b*s + strength*(1-s)), increasing with historical
    elapsed share s and on-books b. Strength is fitted on an earlier observed
    training prefix; ratio calibration uses later point-in-time decisions.
    """
    forecast, booked, elapsed, prior = np.broadcast_arrays(
        np.asarray(total, dtype=np.float64),
        np.asarray(on_books, dtype=np.float64),
        np.asarray(share, dtype=np.float64),
        np.asarray(strength, dtype=np.float64),
    )
    if any(not np.isfinite(v).all() or (v < 0).any() for v in (forecast, booked, elapsed)):
        raise ValueError(
            "Forecasts, on-books units and pickup shares must be finite and nonnegative"
        )
    elapsed = np.minimum(elapsed, 1)
    if not np.isfinite(prior).all() or (prior <= 0).any():
        raise ValueError("Pickup prior strength must be finite and positive")
    denominator = booked * elapsed + prior * (1 - elapsed)
    weight = np.divide(
        booked * elapsed, denominator, out=np.zeros_like(booked), where=denominator > 0
    )
    pickup = np.divide(
        booked * (1 - elapsed), elapsed, out=np.zeros_like(booked), where=elapsed > 0
    )
    return np.asarray(
        np.maximum(0, weight * pickup + (1 - weight) * forecast * (1 - elapsed)), dtype=np.float64
    )


@dataclass(frozen=True, slots=True)
class PickupProfile:
    """Net on-books P25/mean/P75 fractions and seven PIT ratio quantiles by weekly lead."""

    fractions: tuple[tuple[float, ...], ...]
    ratios: tuple[tuple[float, ...], ...]
    samples: tuple[int, ...]
    strength: float = 1.0
    sales_retention: tuple[float, ...] = ()

    def retention_at(self, lead: int) -> float:
        """Return the observed acquired-booking survival fraction at a weekly lead."""
        return (
            self.sales_retention[min(lead, len(self.sales_retention) - 1)]
            if self.sales_retention
            else 1.0
        )

    def quantiles(
        self, lead: ArrayLike, total: ArrayLike, on_books: ArrayLike
    ) -> NDArray[np.float64]:
        """Return N x 7 monotone nonnegative net-to-come quantiles, including zero mass."""
        leads = np.atleast_1d(np.asarray(lead, dtype=np.int64))
        if (leads < 0).any():
            raise ValueError("Pickup leads must be nonnegative whole weeks")
        index = np.minimum(leads, len(self.fractions) - 1)
        point = pickup_estimate(
            total, on_books, np.asarray(self.fractions)[index, 1], self.strength
        )
        return np.maximum.accumulate(
            np.maximum(0, point[:, None] * np.asarray(self.ratios)[index]), axis=1
        )

    def remaining(self, lead: int, total: float, on_books: int) -> float:
        """Return the calibrated median net bookings arriving after the visible week."""
        index = min(lead, len(self.fractions) - 1)
        point = pickup_estimate(total, on_books, self.fractions[index][1], self.strength)
        return max(0.0, float(point) * self.ratios[index][3])

    def forecast_total(
        self, lead: int, on_books: int, remaining_p50: float, remaining_p90: float | None = None
    ) -> float:
        """Invert a saved remaining median to preserve the original forecast during replay.

        A zero median ratio or a closed booking window carries no information
        about the original total forecast and uses on-books instead.
        """
        index = min(lead, len(self.fractions) - 1)
        share, ratio = self.fractions[index][1], self.ratios[index][3]
        remaining = remaining_p50
        if ratio <= 0 and remaining_p90 is not None:
            ratio, remaining = self.ratios[index][5], remaining_p90
        denominator = share * on_books + self.strength * (1 - share)
        weight = share * on_books / denominator if denominator > 0 else 0.0
        coefficient = (1 - weight) * (1 - share)
        if ratio <= 0 or coefficient <= 0:
            return float(on_books)
        pickup = on_books * (1 / share - 1) if share > 0 else 0.0
        return max(0.0, (remaining / ratio - weight * pickup) / coefficient)

    def to_dict(self) -> dict[str, Any]:
        """Return JSON-safe public coefficients without historical observations."""
        return {
            "fractions": [list(row) for row in self.fractions],
            "ratios": [list(row) for row in self.ratios],
            "samples": list(self.samples),
            "strength": self.strength,
            "sales_retention": list(self.sales_retention),
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> Self:
        """Restore fitted coefficients verbatim for deterministic session resume."""
        return cls(
            tuple(tuple(float(v) for v in row) for row in value["fractions"]),
            tuple(tuple(float(v) for v in row) for row in value["ratios"]),
            tuple(int(v) for v in value["samples"]),
            float(value.get("strength", 1.0)),
            tuple(float(v) for v in value.get("sales_retention", ())),
        )


def _past_mean(
    history: pd.DataFrame, rows: pd.DataFrame, column: str, groups: list[str]
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    # A stay becomes usable the following Monday, never at its own decision.
    stats = history.groupby([*groups, "stay_week"], as_index=False)[column].agg(["sum", "count"])
    stats = stats.sort_values("stay_week")
    stats[["sum", "count"]] = stats.groupby(groups)[["sum", "count"]].cumsum()
    stats["visible_week"] = stats["stay_week"] + pd.Timedelta(weeks=1)
    left = rows[[*groups, "decision_week"]].assign(_row=np.arange(len(rows)))
    joined = pd.merge_asof(
        left.sort_values("decision_week"),
        stats.sort_values("visible_week"),
        left_on="decision_week",
        right_on="visible_week",
        by=groups,
    ).sort_values("_row")
    count = joined["count"].fillna(0).to_numpy(dtype=float)
    mean = np.divide(
        joined["sum"].fillna(0).to_numpy(dtype=float),
        count,
        out=np.full(len(rows), np.nan),
        where=count > 0,
    )
    return mean, count


def _history(store: DatasetStore) -> tuple[pd.DataFrame, pd.DataFrame]:
    cutoff = week_start(store.config.as_of)
    bookings, cancels = store.table("bookings"), store.table("cancellations")
    bookings = bookings.loc[(bookings["stay_week"] < cutoff) & (bookings["booking_week"] <= cutoff)]
    cancels = cancels.loc[(cancels["stay_week"] < cutoff) & (cancels["cancel_week"] <= cutoff)]
    events = pd.concat(
        [
            bookings[[*KEYS, "booking_week", "units"]].rename(
                columns={"booking_week": "event_week"}
            ),
            cancels[[*KEYS, "cancel_week", "units"]]
            .rename(columns={"cancel_week": "event_week"})
            .assign(units=lambda f: -f["units"]),
        ],
        ignore_index=True,
    )
    history = bookings.groupby(KEYS)["units"].sum().rename("gross").to_frame()
    history["final"] = (
        events.groupby(KEYS)["units"].sum().reindex(history.index, fill_value=0).clip(lower=0)
    )
    searches = store.table("searches")
    searches = searches.loc[(searches["stay_week"] < cutoff) & (searches["search_week"] <= cutoff)]
    exposure = (
        searches.groupby(KEYS)[["searches", "sold_out_searches"]]
        .sum()
        .reindex(history.index, fill_value=0)
    )
    open_searches = (exposure["searches"] - exposure["sold_out_searches"]).clip(lower=0)
    # Completed-stay conversion is observable before every decision that uses
    # this stay as history. Include rejected search exposure in the total-demand
    # reference, matching the unconstrained forecast's units rather than sales.
    lost = np.divide(
        history["gross"].to_numpy(float) * exposure["sold_out_searches"].to_numpy(float),
        open_searches.to_numpy(float),
        out=np.zeros(len(history)),
        where=open_searches.to_numpy(float) > 0,
    )
    if ((open_searches == 0) & (exposure["sold_out_searches"] > 0)).any():
        logger.warning(
            "No open search exposure for some completed stays; using their accepted units"
        )
    history["reference_total"] = history["gross"] + lost
    history = (
        history.reset_index()
        .merge(
            store.table("products")[["product_id", *SEGMENT]],
            on="product_id",
            validate="many_to_one",
        )
        .sort_values("stay_week")
        .reset_index(drop=True)
    )
    history["trailing"] = history.groupby("product_id")["reference_total"].transform(
        lambda s: s.rolling(8, min_periods=4).mean()
    )
    return history, events


def _trailing_reference(
    history: pd.DataFrame, rows: pd.DataFrame, lag: int = 0
) -> NDArray[np.float64]:
    trailing = history[["product_id", "stay_week", "trailing"]].copy()
    trailing["visible_week"] = trailing["stay_week"] + pd.Timedelta(weeks=1)
    left = rows[["product_id", "decision_week"]].assign(_row=np.arange(len(rows)))
    left["decision_week"] -= pd.Timedelta(weeks=lag)
    joined = pd.merge_asof(
        left.sort_values("decision_week"),
        trailing.sort_values("visible_week"),
        left_on="decision_week",
        right_on="visible_week",
        by="product_id",
    ).sort_values("_row")
    return np.asarray(joined["trailing"].to_numpy(), dtype=np.float64)


def _bucket(lead: int) -> int:
    return min(lead, 4) if lead <= 5 else (6 if lead <= 8 else 9)


def _cohort_retention(
    history: pd.DataFrame, events: pd.DataFrame, max_lead: int
) -> NDArray[np.float64]:
    """Estimate acquired-customer survival from completed market cancellation hazards."""
    cells = events.assign(lead=(events["stay_week"] - events["event_week"]).dt.days // 7)
    last = max(max_lead, int(cells["lead"].max()))
    index = pd.MultiIndex.from_frame(history[KEYS])
    accepted = (
        cells.loc[cells["units"] >= 0]
        .pivot_table(index=KEYS, columns="lead", values="units", aggfunc="sum", fill_value=0)
        .reindex(index=index, columns=range(last + 1), fill_value=0)
        .fillna(0)
        .to_numpy(float)
    )
    cancelled = (
        -cells.loc[cells["units"] < 0]
        .pivot_table(index=KEYS, columns="lead", values="units", aggfunc="sum", fill_value=0)
        .reindex(index=index, columns=range(last + 1), fill_value=0)
        .fillna(0)
        .to_numpy(float)
    )
    closing = np.cumsum((accepted - cancelled)[:, ::-1], axis=1)[:, ::-1]
    opening = np.maximum(0, closing + cancelled)
    hazard = np.divide(cancelled, opening, out=np.zeros_like(cancelled), where=opening > 0).clip(
        0, 1
    )
    survival = np.cumprod(1 - hazard, axis=1)
    gross = np.cumsum(accepted, axis=1)
    retained = np.cumsum(accepted * survival, axis=1)
    result = np.ones((len(history), max_lead + 1))
    for lead in range(1, max_lead + 1):
        rows = history[["product_id", *SEGMENT]].assign(
            gross=gross[:, lead - 1], retained=retained[:, lead - 1]
        )
        grouped = rows.groupby("product_id")[["gross", "retained"]].sum()
        pooled = rows.groupby("kind")[["gross", "retained"]].sum()
        local = grouped["retained"] / grouped["gross"].where(grouped["gross"] > 0)
        fallback = pooled["retained"] / pooled["gross"].where(pooled["gross"] > 0)
        result[:, lead] = (
            rows["product_id"]
            .map(local)
            .fillna(rows["kind"].map(fallback))
            .fillna(1)
            .to_numpy(float)
        )
    return result.clip(0, 1)


def _pickup_loss(
    log_strength: float,
    total: NDArray[np.float64],
    booked: NDArray[np.float64],
    share: NDArray[np.float64],
    target: NDArray[np.float64],
    scale: NDArray[np.float64],
) -> float:
    prediction = pickup_estimate(total, booked, share, np.exp(log_strength))
    return float(np.mean(((prediction - target) / scale) ** 2))


def _product_keys(store: DatasetStore) -> list[tuple[str, str, str]]:
    dimensions = store.table("products")[["product_id", *SEGMENT]].drop_duplicates()
    return [
        (str(r.product_id), str(r.destination_id), str(r.kind))
        for r in dimensions.itertuples(index=False)
    ]


def _calibration_rows(history: pd.DataFrame, events: pd.DataFrame, max_lead: int) -> pd.DataFrame:
    lagged = history[["product_id", "stay_week", "reference_total"]].copy()
    lagged["stay_week"] += pd.Timedelta(weeks=52)
    history = history.merge(
        lagged.rename(columns={"reference_total": "last_year"}),
        on=KEYS,
        how="left",
        validate="one_to_one",
    )
    calibration = []
    for lead in range(max_lead + 1):
        rows = history.copy()
        rows["decision_week"] = rows["stay_week"] - pd.Timedelta(weeks=lead)
        visible = events["event_week"] <= events["stay_week"] - pd.Timedelta(weeks=lead)
        booked = events.loc[visible].groupby(KEYS)["units"].sum()
        rows["on_books"] = (
            booked.reindex(pd.MultiIndex.from_frame(rows[KEYS]), fill_value=0).to_numpy().clip(0)
        )
        rows["actual"] = (rows["final"] - rows["on_books"]).clip(lower=0)
        rows["share"] = (rows["on_books"] / rows["final"].where(rows["final"] > 0)).clip(0, 1)
        own, own_count = _past_mean(rows, rows, "share", ["product_id"])
        local, count = _past_mean(rows, rows, "share", SEGMENT)
        pooled, pooled_count = _past_mean(rows, rows, "share", ["kind"])
        pit_share = np.where(own_count >= 8, own, np.where(count >= 8, local, pooled))
        reference, old = _trailing_reference(history, rows), _trailing_reference(history, rows, 52)
        growth = np.divide(
            reference, old, out=np.ones(len(rows)), where=np.isfinite(old) & (old > 0)
        ).clip(0.6, 1.6)
        total = rows["last_year"].to_numpy(float) * growth
        total = np.where(np.isfinite(total), total, reference)
        valid = np.isfinite(total) & np.isfinite(pit_share) & (pooled_count >= 8)
        rows["forecast_total"], rows["pit_share"], rows["valid"] = total, pit_share, valid
        rows["bucket"] = _bucket(lead)
        rows["lead"] = lead
        calibration.append(
            rows[
                [
                    "product_id",
                    *SEGMENT,
                    "stay_week",
                    "decision_week",
                    "on_books",
                    "actual",
                    "forecast_total",
                    "pit_share",
                    "valid",
                    "bucket",
                    "share",
                    "lead",
                ]
            ]
        )
    return pd.concat(calibration, ignore_index=True)


def _fit_profiles(
    keys: list[tuple[str, str, str]],
    observations: pd.DataFrame,
    cutoff: pd.Timestamp,
    max_lead: int,
    retention_by_product: pd.DataFrame | None = None,
) -> dict[str, PickupProfile]:
    summaries = []
    for groups in (["product_id"], SEGMENT, ["kind"]):
        grouped = observations.groupby([*groups, "lead"])["share"]
        stats = grouped.agg(["mean", "count"])
        bounds = grouped.quantile([0.25, 0.75]).unstack()
        stats["low"], stats["high"] = bounds[0.25], bounds[0.75]
        summaries.append(stats.to_dict("index"))
    # Learn the monotone blend on an early prefix, then calibrate only decisions
    # after that prefix is complete. Calibration labels never fit their own blend.
    strengths: dict[str, float] = {}
    for kind in sorted(observations["kind"].unique()):
        training = observations.loc[
            observations["kind"].eq(kind)
            & observations["stay_week"].lt(cutoff)
            & observations["valid"]
        ]
        if training.empty:
            logger.warning(
                "Insufficient earlier pickup weight training for %s; using unit strength", kind
            )
            strengths[str(kind)] = 1.0
            continue
        total = training["forecast_total"].to_numpy(float)
        booked = training["on_books"].to_numpy(float)
        share = training["pit_share"].to_numpy(float)
        target = training["actual"].to_numpy(float)
        scale = 1 + total * (1 - share)

        fitted = minimize_scalar(
            _pickup_loss,
            args=(total, booked, share, target, scale),
            bounds=(-6, 10),
            method="bounded",
            options={"xatol": 1e-6},
        )
        if not fitted.success:
            logger.warning(
                "Pickup weight calibration did not converge for %s; using unit strength", kind
            )
        strengths[str(kind)] = float(np.exp(fitted.x)) if fitted.success else 1.0
    ratios = observations.loc[
        observations["valid"] & observations["decision_week"].gt(cutoff)
    ].copy()
    predicted = pickup_estimate(
        ratios["forecast_total"].to_numpy(float),
        ratios["on_books"].to_numpy(float),
        ratios["pit_share"].to_numpy(float),
        ratios["kind"].map(strengths).to_numpy(float),
    )
    ratios["ratio"] = np.divide(
        ratios["actual"].to_numpy(float),
        predicted,
        out=np.full(len(ratios), np.nan),
        where=predicted > 0,
    )
    ratios = ratios.dropna(subset=["ratio"])
    curves = []
    for groups in (["product_id", "bucket"], [*SEGMENT, "bucket"], ["kind", "bucket"]):
        grouped = ratios.groupby(groups)["ratio"]
        stats = grouped.quantile(QUANTILES).unstack()
        stats["count"] = grouped.count()
        curves.append(stats.to_dict("index"))
    profiles: dict[str, PickupProfile] = {}
    warned: set[str] = set()
    for key in keys:
        fractions: list[tuple[float, ...]] = []
        values: list[tuple[float, ...]] = []
        samples: list[int] = []
        for lead in range(max_lead + 1):
            share = summaries[0].get((key[0], lead), {})
            if share.get("count", 0) < 8:
                share = summaries[1].get((key[1], key[2], lead), {})
            if share.get("count", 0) < 8:
                share = summaries[2].get((key[2], lead), {})
            if lead == 0 and not share.get("count", 0):
                logger.warning(
                    "No completed net pickup history for %s; using zero observed share", key
                )
            fractions.append(
                (float(share["low"]), float(share["mean"]), float(share["high"]))
                if share.get("count", 0)
                else (0.0, 0.0, 0.0)
            )
            bucket = _bucket(lead)
            selected = curves[0].get((key[0], bucket), {})
            if selected.get("count", 0) < 32:
                selected = curves[1].get((key[1], key[2], bucket), {})
            if selected.get("count", 0) < 32:
                selected = curves[2].get((key[2], bucket), {})
            if lead == 0:
                values.append((0.0,) * 7)
            elif not selected.get("count", 0):
                if key[0] not in warned:
                    logger.warning(
                        "No PIT ratio calibration for %s lead %s; using unit ratios", key, lead
                    )
                    warned.add(key[0])
                values.append((1.0,) * 7)
            else:
                values.append(tuple(float(selected[p]) for p in QUANTILES))
            samples.append(int(selected.get("count", 0)))
        retention: tuple[float, ...] = ()
        if retention_by_product is not None:
            retention = (
                tuple(float(v) for v in retention_by_product.loc[key[0]])
                if key[0] in retention_by_product.index
                else (1.0,) * (max_lead + 1)
            )
        # Kinds without completed history keep the neutral unit blend strength.
        profiles[key[0]] = PickupProfile(
            tuple(fractions),
            tuple(values),
            tuple(samples),
            strengths.get(key[2], 1.0),
            retention,
        )

    return profiles


def fit_pickup_profiles(store: DatasetStore, *, max_lead: int) -> dict[str, PickupProfile]:
    """Fit observed-only pickup and PIT empirical ratios through max_lead weeks.

    Historical decisions use shares and demand proxies from earlier completed stays.
    Targets are accepted arrivals minus cancellations after each decision, clipped
    at zero. Ratio calibration pools by lead bucket, product and broader segments.
    """
    if max_lead < 1:
        raise ValueError("max_lead must be at least one week")
    history, events = _history(store)
    if history.empty:
        raise ValueError("Remaining-demand calibration requires completed observed bookings")
    retention = _cohort_retention(history, events, max_lead)
    retention_by_product = (
        history[["product_id"]]
        .join(
            pd.DataFrame(retention, columns=[f"retention_{lead}" for lead in range(max_lead + 1)])
        )
        .groupby("product_id")
        .first()
    )
    return _fit_profiles(
        _product_keys(store),
        _calibration_rows(history, events, max_lead),
        history["stay_week"].quantile(0.4),
        max_lead,
        retention_by_product,
    )


def iter_pickup_profiles(
    store: DatasetStore, origins: tuple[pd.Timestamp, ...], *, max_lead: int
) -> Iterator[tuple[pd.Timestamp, dict[str, PickupProfile]]]:
    """Fit planner quantile profiles on completed observed prefixes at weekly origins.

    Share and reference features depend only on each calibration row's decision and
    stay. Compute them once, then fit all pooled statistics on the strictly earlier
    stays at each origin. Event weeks cannot exceed the associated stay week.
    Inventory capacity retention is separate from the net-arrival quantiles.
    """
    if not origins or max_lead < 1:
        raise ValueError("Pickup calibration requires an origin and at least one lead week")
    snapshot = replace(store, config=store.config.model_copy(update={"as_of": max(origins).date()}))
    history, events = _history(snapshot)
    if history.empty:
        raise ValueError("Remaining-demand calibration requires completed observed bookings")
    keys = _product_keys(store)
    calibration = _calibration_rows(history, events, max_lead)
    for origin in origins:
        prefix = history.loc[history["stay_week"] < origin, "stay_week"]
        if prefix.empty:
            raise ValueError(f"No completed observed bookings before {origin.date()}")
        yield (
            origin,
            _fit_profiles(
                keys,
                calibration.loc[calibration["stay_week"] < origin],
                prefix.quantile(0.4),
                max_lead,
            ),
        )


def _classical_pickup(
    history: pd.DataFrame, rows: pd.DataFrame
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    def historical_mean(column: str) -> NDArray[np.float64]:
        own, own_count = _past_mean(history, rows, column, ["product_id"])
        local, local_count = _past_mean(history, rows, column, SEGMENT)
        pooled, _ = _past_mean(history, rows, column, ["kind"])
        return np.asarray(
            np.where(own_count >= 8, own, np.where(local_count >= 8, local, pooled)),
            dtype=np.float64,
        )

    additive = historical_mean("actual")
    mean_booked = historical_mean("on_books")
    multiplicative = np.divide(
        rows["on_books"].to_numpy(float) * additive,
        mean_booked,
        out=additive.copy(),
        where=mean_booked > 0,
    )
    return additive, multiplicative


def _pickup_observations(history: pd.DataFrame, events: pd.DataFrame, lead: int) -> pd.DataFrame:
    rows = history[[*KEYS, *SEGMENT, "final"]].copy()
    rows["decision_week"] = rows["stay_week"] - pd.Timedelta(weeks=lead)
    visible = events["event_week"] < events["stay_week"] - pd.Timedelta(weeks=lead)
    booked = events.loc[visible].groupby(KEYS)["units"].sum()
    rows["on_books"] = (
        booked.reindex(pd.MultiIndex.from_frame(rows[KEYS]), fill_value=0).clip(0).to_numpy()
    )
    rows["actual"] = (rows["final"] - rows["on_books"]).clip(lower=0)
    rows["additive"], rows["multiplicative"] = _classical_pickup(rows, rows)
    return rows


def _apply_long_lead_pickup(
    items: pd.DataFrame,
    result: NDArray[np.float64],
    store: DatasetStore,
    decision: pd.Timestamp,
) -> None:
    leads = (items["travel_week"] - decision).dt.days // 7
    eligible = leads.between(MIN_LONG_PICKUP_LEAD, MAX_LONG_PICKUP_LEAD)
    if not eligible.any():
        return
    history, events = _history(store)
    if history.empty:
        logger.warning("No completed history for the long-lead pickup blend")
        return
    boundary = history["stay_week"].quantile(0.55)
    targets = items.loc[eligible, ["product_id", "travel_week", *SEGMENT, "on_books"]].copy()
    targets["decision_week"] = pd.Series(
        decision, index=targets.index, dtype=history["stay_week"].dtype
    )
    targets["position"] = np.flatnonzero(eligible)
    targets["lead"] = leads.loc[eligible].to_numpy()
    for column in ("product_id", *SEGMENT):
        history[column] = history[column].astype("str")
        targets[column] = targets[column].astype("str")
    requested_leads = {int(lead) for lead in targets["lead"].unique()}
    observations = {
        lead: _pickup_observations(history, events, lead)
        for lead in sorted(set(LONG_PICKUP_VALIDATION_LEADS) | requested_leads)
    }
    validation = pd.concat([observations[lead] for lead in LONG_PICKUP_VALIDATION_LEADS]).dropna(
        subset=["additive"]
    )
    weights = np.linspace(0, 1, 11)
    for (kind, lead), group in targets.groupby(["kind", "lead"], observed=True):
        training = validation.loc[
            validation["kind"].eq(kind) & validation["stay_week"].lt(boundary)
        ]
        rows = observations[int(lead)]
        calibration = rows.loc[
            rows["kind"].eq(kind) & rows["decision_week"].gt(boundary) & rows["additive"].notna()
        ]
        if training.empty or calibration.empty:
            logger.warning("Insufficient earlier pickup history for %s at %s weeks", kind, lead)
            continue
        actual, additive, multiplicative = (
            training[name].to_numpy(float) for name in ("actual", "additive", "multiplicative")
        )
        losses = np.abs(
            additive[:, None] * weights + multiplicative[:, None] * (1 - weights) - actual[:, None]
        ).sum(axis=0)
        weight = float(weights[int(np.argmin(losses))])
        add, mult = _classical_pickup(rows, group)
        center = weight * add + (1 - weight) * mult
        calibrated = weight * calibration["additive"] + (1 - weight) * calibration["multiplicative"]
        offsets = np.quantile(np.log1p(calibration["actual"]) - np.log1p(calibrated), QUANTILES)
        offsets[:3] = np.minimum(offsets[:3], 0)
        offsets[3] = 0
        offsets[4:] = np.maximum(offsets[4:], 0)
        valid = np.isfinite(center)
        result[group["position"].to_numpy(int)[valid]] = np.maximum(
            np.expm1(np.log1p(center[valid, None]) + offsets), 0
        )


def estimate_remaining(
    items: pd.DataFrame,
    profiles: Mapping[str, PickupProfile],
    *,
    as_of: pd.Timestamp,
    long_lead_store: DatasetStore | None = None,
) -> NDArray[np.float64]:
    """Return N x 7 net-to-come quantiles for rows with total q50 and net on_books.

    as_of is the latest visible event week; purchases serve later weeks. Input
    order is preserved using product pickup profiles from observed history.
    An optional store at the last visible Monday enables the historical blend
    for stays 12 to 15 weeks after the next Monday's decision.
    """
    leads = ((items["travel_week"] - week_start(as_of)).dt.days // 7).to_numpy(np.int64)
    result = pickup_quantiles(items, profiles, leads)
    if long_lead_store is not None:
        if week_start(long_lead_store.config.as_of) != week_start(as_of):
            raise ValueError("Long-lead pickup history must end at the last visible week")
        _apply_long_lead_pickup(
            items, result, long_lead_store, week_start(as_of) + pd.Timedelta(weeks=1)
        )
    return result


def pickup_quantiles(
    items: pd.DataFrame, profiles: Mapping[str, PickupProfile], leads: NDArray[np.int64]
) -> NDArray[np.float64]:
    """Return N x 7 planner pickup quantiles in units, with one weekly lead per item."""
    result = np.zeros((len(items), 7), dtype=np.float64)
    total, booked = (items[column].to_numpy(float) for column in ("q50", "on_books"))
    for key, indices in items.groupby("product_id", sort=False).indices.items():
        result[indices] = profiles[str(key)].quantiles(
            leads[indices], total[indices], booked[indices]
        )
    return result


def estimate_sales_retention(
    items: pd.DataFrame, profiles: Mapping[str, PickupProfile], *, as_of: pd.Timestamp
) -> NDArray[np.float64]:
    """Return N acquired-booking survival fractions from completed observed cohorts.

    This limits inventory capacity lost to later cancellations after a block fills;
    it does not reduce the separately calibrated net-arrival demand distribution.
    """
    result = np.ones(len(items))
    leads = ((items["travel_week"] - week_start(as_of)).dt.days // 7).to_numpy(np.int64)
    for key, indices in items.groupby("product_id", sort=False).indices.items():
        values = profiles[str(key)].sales_retention
        if values:
            result[indices] = np.asarray(values)[np.minimum(leads[indices], len(values) - 1)]
    return result


def net_on_books(
    items: pd.DataFrame, bookings: pd.DataFrame, cancellations: pd.DataFrame, *, as_of: pd.Timestamp
) -> NDArray[np.int64]:
    """Return N net observed units aligned to product_id/travel_week candidate rows.

    Sum accepted bookings minus cancellations whose event week is at or before
    as_of, clipping at zero. Missing item history contributes zero; snapshots may
    impose a stricter cutoff. No hidden facts are read.
    """
    accepted = bookings.loc[bookings["booking_week"] <= as_of].groupby(KEYS)["units"].sum()
    cancelled = (
        cancellations.loc[cancellations["cancel_week"] <= as_of].groupby(KEYS)["units"].sum()
    )
    net = accepted.subtract(cancelled, fill_value=0).clip(lower=0)
    index = pd.MultiIndex.from_frame(
        items[["product_id", "travel_week"]].rename(columns={"travel_week": "stay_week"})
    )
    return np.asarray(net.reindex(index, fill_value=0).to_numpy(), dtype=np.int64)
