"""Observed-only, point-in-time features at product / stay week / decision lead grain."""

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from optivoyage.data.store import DatasetStore
from optivoyage.demand.unconstrain import unconstrain
from optivoyage.domain.time import week_start, weeks_between

TARGETS = (
    "final_bookings",
    "final_net_bookings",
    "final_searches",
    "final_sold_out_searches",
    "sold_out",
    "target_unconstrained",
)
KEYS = ["product_id", "stay_week"]


@dataclass(frozen=True, slots=True)
class FeatureTable:
    """Model rows, explicit feature allowlist, categoricals and training-only target names."""

    frame: pd.DataFrame
    feature_columns: tuple[str, ...]
    categorical_columns: tuple[str, ...]
    target_columns: tuple[str, ...] = TARGETS


def _lookup(
    rows: pd.DataFrame,
    facts: pd.DataFrame,
    by: list[str],
    date_column: str,
    values: list[str],
    *,
    cumulative: bool = False,
) -> pd.DataFrame:
    """Backward as-of lookup; equality is visible and absent cumulative events mean zero."""
    if facts.empty:
        return pd.DataFrame(
            {
                value: pd.Series(
                    pd.NaT
                    if pd.api.types.is_datetime64_any_dtype(facts[value])
                    else (0.0 if cumulative else np.nan),
                    index=rows.index,
                    dtype="datetime64[ns]"
                    if pd.api.types.is_datetime64_any_dtype(facts[value])
                    else "float64",
                )
                for value in values
            }
        )
    right = facts[[*by, date_column, *values]].copy()
    if cumulative:
        right = right.groupby([*by, date_column], as_index=False, observed=True)[values].sum()
        right = right.sort_values([*by, date_column])
        right[values] = right.groupby(by, observed=True)[values].cumsum()
    right = right.rename(columns={date_column: "_time"})
    left = rows[by].copy()
    left["_time"] = rows["decision_week"]
    left["_row"] = np.arange(len(left))
    result = pd.merge_asof(
        left.sort_values("_time"),
        right.sort_values("_time"),
        on="_time",
        by=by,
        direction="backward",
    ).sort_values("_row")[values]
    result.index = rows.index
    return result.fillna(0.0).astype("float64") if cumulative else result


def _ratio(numerator: pd.Series, denominator: pd.Series) -> pd.Series:
    return numerator / denominator.replace(0, np.nan)


def _calendar(rows: pd.DataFrame, events: pd.DataFrame) -> None:
    # Loop over public events, vectorizing across rows; never consult twin pressure helpers.
    rows["cal_event_intensity"] = 0.0
    rows["cal_long_weekend"] = False
    rows["cal_school_vacation"] = False
    for event in events.itertuples(index=False):
        applies = (
            (event.scope == "all")
            | ((event.scope == "region") & (rows["attr_region"] == event.scope_value))
            | ((event.scope == "destination") & (rows["attr_destination_id"] == event.scope_value))
        )
        start = rows["stay_week"].clip(lower=event.start_date)
        end = (rows["stay_week"] + pd.Timedelta(days=7)).clip(
            upper=event.end_date + pd.Timedelta(days=1)
        )
        overlap = ((end - start).dt.total_seconds() / (7 * 86400)).clip(0, 1)
        rows["cal_event_intensity"] += np.where(applies, overlap * event.intensity, 0.0)
        active = applies & (overlap > 0)
        if event.kind == "long_weekend":
            rows["cal_long_weekend"] |= active
        if event.kind == "school_vacation":
            rows["cal_school_vacation"] |= active


def build_modeling_table(
    store: DatasetStore,
    decision_leads: tuple[int, ...] = (4, 8, 12),
    include_future: bool = True,
) -> FeatureTable:
    """Build weekly item/lead rows from public catalog and event-dated observed facts only.

    Counts are units/searches, rates are INR, ratios dimensionless. Final history uses
    stays strictly before the decision Monday. Trailing means require a full window;
    missing prior-year history and zero-denominator ratios remain NaN. Look-to-book
    is accepted bookings divided by searches. Last-two-week pace is gross accepted
    bookings in (decision-2 weeks, decision]. Offers remain open until their release
    deadline (travel Monday minus release_days); latest eligible offer wins.
    """
    if (
        not decision_leads
        or len(set(decision_leads)) != len(decision_leads)
        or any(not isinstance(lead, int) or lead <= 0 for lead in decision_leads)
    ):
        raise ValueError("decision_leads must contain distinct positive integer weeks")
    config = store.config
    first, as_of = week_start(config.history_start), week_start(config.as_of)
    weeks = weeks_between(config.history_start, config.horizon_end)
    products = store.table("products")
    destinations = store.table("destinations")
    attrs = ["kind", "destination_id", "star_band", "room_type", "capacity", "base_rate"]
    dims = products[["product_id", *attrs]].merge(
        destinations[["destination_id", "region", "dest_type", "is_international", "currency"]],
        on="destination_id",
        validate="many_to_one",
    )
    dims = dims.rename(
        columns={c: f"attr_{c}" for c in [*attrs, "region", "dest_type", "is_international"]}
    )
    items = pd.MultiIndex.from_product([products["product_id"], weeks], names=KEYS).to_frame(
        index=False
    )
    rows = items.merge(pd.DataFrame({"decision_lead": decision_leads}), how="cross")
    rows["decision_week"] = rows["stay_week"] - pd.to_timedelta(rows["decision_lead"] * 7, unit="D")
    rows["is_train"] = rows["stay_week"] <= as_of
    rows = rows.loc[
        (rows["decision_week"] <= as_of) & (include_future | rows["is_train"])
    ].reset_index(drop=True)
    rows = rows.merge(dims, on="product_id", validate="many_to_one")
    bookings, cancellations, searches = (
        store.table(n) for n in ("bookings", "cancellations", "searches")
    )
    accepted = _lookup(rows, bookings, KEYS, "booking_week", ["units"], cumulative=True)["units"]
    cancelled = _lookup(rows, cancellations, KEYS, "cancel_week", ["units"], cumulative=True)[
        "units"
    ]
    rows["pace_on_hand"] = accepted - cancelled
    earlier = rows.copy()
    earlier["decision_week"] -= pd.Timedelta(weeks=2)
    rows["pace_bookings_last_2w"] = (
        accepted
        - _lookup(earlier, bookings, KEYS, "booking_week", ["units"], cumulative=True)["units"]
    )
    intent = _lookup(
        rows, searches, KEYS, "search_week", ["searches", "sold_out_searches"], cumulative=True
    )
    rows["intent_searches_to_date"] = intent["searches"]
    rows["intent_look_to_book"] = _ratio(accepted, intent["searches"])
    rows["intent_sold_out_searches_to_date"] = intent["sold_out_searches"]
    rows["intent_sold_out_to_date"] = intent["sold_out_searches"] > 0

    index = pd.MultiIndex.from_frame(items)
    finals = pd.DataFrame(index=index)
    finals["final_bookings"] = bookings.groupby(KEYS)["units"].sum().reindex(index, fill_value=0)
    finals["final_net_bookings"] = finals["final_bookings"] - cancellations.groupby(KEYS)[
        "units"
    ].sum().reindex(index, fill_value=0)
    for source, target in (
        ("searches", "final_searches"),
        ("sold_out_searches", "final_sold_out_searches"),
    ):
        finals[target] = searches.groupby(KEYS)[source].sum().reindex(index, fill_value=0)
    finals["sold_out"] = (finals["final_sold_out_searches"] > 0).astype(float)
    finals["target_unconstrained"] = (
        unconstrain(store).set_index(KEYS)["unconstrained_demand"].reindex(index, fill_value=0.0)
    )
    target_index = pd.MultiIndex.from_frame(rows[KEYS])
    for target in TARGETS:
        rows[target] = finals[target].reindex(target_index).to_numpy(dtype=float)
        rows.loc[~rows["is_train"], target] = np.nan

    last_year = rows.copy()
    last_year["stay_week"] -= pd.Timedelta(weeks=52)
    last_year["decision_week"] -= pd.Timedelta(weeks=52)
    ly_index = pd.MultiIndex.from_frame(last_year[KEYS])
    ly_final = finals["final_bookings"].reindex(ly_index).to_numpy(dtype=float)
    rows["hist_same_week_last_year"] = np.where(
        last_year["stay_week"] < rows["decision_week"], ly_final, np.nan
    )
    ly_accepted = _lookup(last_year, bookings, KEYS, "booking_week", ["units"], cumulative=True)[
        "units"
    ]
    ly_cancelled = _lookup(
        last_year, cancellations, KEYS, "cancel_week", ["units"], cumulative=True
    )["units"]
    rows["hist_same_lead_last_year"] = (ly_accepted - ly_cancelled).where(
        last_year["stay_week"] >= first
    )
    rows["pace_on_hand_ratio_last_year"] = _ratio(
        rows["pace_on_hand"], rows["hist_same_lead_last_year"]
    )
    history = finals[["final_bookings"]].reset_index()
    history["decision_week"] = history["stay_week"] + pd.Timedelta(weeks=1)
    for window in (4, 8, 12):
        name = f"hist_trailing_{window}w_mean"
        history[name] = history.groupby("product_id")["final_bookings"].transform(
            lambda s, w=window: s.rolling(w, min_periods=w).mean()
        )
        rows[name] = _lookup(rows, history, ["product_id"], "decision_week", [name])[name]
    prior = rows.copy()
    prior["decision_week"] -= pd.Timedelta(weeks=52)
    ly_mean = _lookup(prior, history, ["product_id"], "decision_week", ["hist_trailing_8w_mean"])[
        "hist_trailing_8w_mean"
    ]
    rows["hist_yoy_trailing_8w_ratio"] = _ratio(rows["hist_trailing_8w_mean"], ly_mean)

    trend = store.table("trend_index").rename(columns={"index": "trend_index"})
    trend_rows = rows.rename(columns={"attr_destination_id": "destination_id"})
    rows["trend_index"] = _lookup(trend_rows, trend, ["destination_id"], "week", ["trend_index"])[
        "trend_index"
    ]
    trend_rows = trend_rows.copy()
    trend_rows["decision_week"] -= pd.Timedelta(weeks=4)
    rows["trend_change_4w"] = (
        rows["trend_index"]
        - _lookup(trend_rows, trend, ["destination_id"], "week", ["trend_index"])["trend_index"]
    )
    quotes = _lookup(rows, store.table("rate_quotes"), KEYS, "quote_week", ["market_rate"])[
        "market_rate"
    ]
    rows["price_market_rate_ratio"] = quotes / rows["attr_base_rate"]
    fx = store.table("fx_rates")
    current_fx = _lookup(rows, fx, ["currency"], "week", ["inr_per_unit"])["inr_per_unit"]
    prior_fx_rows = rows.copy()
    prior_fx_rows["decision_week"] -= pd.Timedelta(weeks=12)
    prior_fx = _lookup(prior_fx_rows, fx, ["currency"], "week", ["inr_per_unit"])["inr_per_unit"]
    rows["price_fx_ratio"] = _ratio(current_fx, prior_fx).where(rows["currency"] != "INR", 1.0)
    offers = store.table("allotment_offers").rename(columns={"travel_week": "stay_week"})
    offers["release_week"] = offers["stay_week"] - pd.to_timedelta(offers["release_days"], unit="D")
    offer = _lookup(
        rows, offers, KEYS, "offer_week", ["unit_cost", "release_week", "available_units"]
    )
    rows["price_open_offer"] = (offer["release_week"] >= rows["decision_week"]) & (
        offer["available_units"] > 0
    )
    rows["price_offer_discount"] = (1 - offer["unit_cost"] / quotes).where(rows["price_open_offer"])
    angle = 2 * np.pi * rows["stay_week"].dt.isocalendar().week.astype(float) / 52
    rows["cal_week_sin"], rows["cal_week_cos"] = np.sin(angle), np.cos(angle)
    rows["cal_month"] = rows["stay_week"].dt.month
    _calendar(rows, store.table("calendar_events"))
    rows = rows.drop(columns="currency")
    categorical = tuple(
        f"attr_{c}" for c in ("kind", "destination_id", "region", "dest_type", "room_type")
    )
    for column in categorical:
        rows[column] = rows[column].astype("category")
    features = tuple(
        c
        for c in rows.columns
        if c.startswith(("cal_", "hist_", "pace_", "intent_", "trend_", "price_", "attr_"))
    )
    return FeatureTable(rows, features, categorical)


def write_features(table: FeatureTable, store_path: Path) -> Path:
    """Write modeling rows and their explicit column specification inside a dataset folder."""
    folder = store_path / "features"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "modeling.parquet"
    table.frame.to_parquet(path, index=False)
    (folder / "spec.json").write_text(
        json.dumps(
            {
                "feature_columns": table.feature_columns,
                "categorical_columns": table.categorical_columns,
                "target_columns": table.target_columns,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return path
