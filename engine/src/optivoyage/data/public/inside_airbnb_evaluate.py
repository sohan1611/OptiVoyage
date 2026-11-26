"""Compare Inside Airbnb calendar pickup with hotel bookings and forecast later scrapes."""

import argparse
import itertools
import json
import logging
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
from numpy.typing import NDArray
from rich.console import Console
from scipy.optimize import minimize_scalar

from optivoyage.config import config_hash
from optivoyage.data.public.inside_airbnb import (
    DEFAULT_ROOT,
    HORIZON,
    SNAPSHOTS,
    Calendar,
    read_calendar,
    verify_sources,
)
from optivoyage.data.store import ensure_dataset
from optivoyage.demand.remaining import pickup_estimate
from optivoyage.domain.enums import ProductKind
from optivoyage.domain.time import week_start

logger = logging.getLogger(__name__)
DEFAULT_REPORT = Path("artifacts/reports/public-inside-airbnb.json")
DEFAULT_HOTELS = Path("artifacts/public-data/raw/hotel-bookings/hotels.csv")
PACE_FINAL_LEAD = 28
FORECAST_FINAL_LEAD = 83
MIN_DAILY_COVERAGE = 0.90
LEAD_EDGES = (0, 7, 14, 28, 56, 84, 112, 140, 168, 196, 224, 252, 280, 308, 336, 366)
REFERENCE_LEADS = (0, 7, 14, 28, 56, 84, 112, 140, 182, 252, 280)
METHODS = ("engine_pickup", "additive", "multiplicative")


def _bucket(days: pd.Series) -> pd.Series:
    labels = [f"{low}-{high - 1}" for low, high in itertools.pairwise(LEAD_EDGES)]
    return pd.cut(days, bins=LEAD_EDGES, labels=labels, right=False)


def matched_pace(calendars: list[Calendar]) -> pd.DataFrame:
    """Pair earlier and nearest observations of the same listing nights, within 28 days of stay."""
    frames: list[pd.DataFrame] = []
    days = np.arange(PACE_FINAL_LEAD + 1)
    calendar_coverage = [
        np.count_nonzero(calendar.availability, axis=0)
        >= MIN_DAILY_COVERAGE * len(calendar.listings)
        for calendar in calendars
    ]
    for index, final in enumerate(calendars):
        final_day = final.snapshot.scraped_on
        if index + 1 < len(calendars):
            next_day = calendars[index + 1].snapshot.scraped_on
            final_leads = days[days < (next_day - final_day).days]
        else:
            final_leads = days
        final_leads = final_leads[calendar_coverage[index][final_leads]]
        for earlier, covered in zip(calendars[:index], calendar_coverage[:index], strict=True):
            gap = (final_day - earlier.snapshot.scraped_on).days
            leads = final_leads[final_leads + gap < HORIZON]
            leads = leads[covered[leads + gap]]
            _, first_rows, last_rows = np.intersect1d(
                earlier.listings, final.listings, assume_unique=True, return_indices=True
            )
            first = earlier.availability[np.ix_(first_rows, leads + gap)]
            last = final.availability[np.ix_(last_rows, leads)]
            both = (first > 0) & (last > 0)
            stay = pd.Timestamp(final_day) + pd.to_timedelta(leads, unit="D")
            frames.append(
                pd.DataFrame(
                    {
                        "city": final.snapshot.city,
                        "stay_date": stay,
                        "quarter": stay.quarter,
                        "earlier_snapshot": pd.Timestamp(earlier.snapshot.scraped_on),
                        "final_snapshot": pd.Timestamp(final_day),
                        "earlier_lead": leads + gap,
                        "final_lead": leads,
                        "matched_listings": both.sum(axis=0),
                        "earlier": (both & (first == 2)).sum(axis=0),
                        "final": (both & (last == 2)).sum(axis=0),
                        "became_unavailable": (both & (first == 1) & (last == 2)).sum(axis=0),
                        "reopened": (both & (first == 2) & (last == 1)).sum(axis=0),
                    }
                )
            )
    if not frames:
        return pd.DataFrame()
    result = pd.concat(frames, ignore_index=True)
    return result.loc[result["matched_listings"] > 0].assign(
        lead_bucket=lambda rows: _bucket(rows["earlier_lead"])
    )


def _event_curve(quarter: pd.Series, lead: pd.Series, units: pd.Series) -> NDArray[np.float64]:
    events = pd.DataFrame({"quarter": quarter, "lead": lead.clip(0, HORIZON - 1), "units": units})
    histogram = (
        events.groupby(["quarter", "lead"])["units"]
        .sum()
        .unstack(fill_value=0)
        .reindex(index=range(1, 5), columns=range(HORIZON), fill_value=0)
        .to_numpy(dtype=float)
    )
    # The opening-of-lead curve includes events at that lead and all earlier events.
    return np.asarray(np.cumsum(histogram[:, ::-1], axis=1)[:, ::-1].clip(min=0), dtype=np.float64)


def _twin_curve(root: Path) -> tuple[NDArray[np.float64], dict[str, object]]:
    twin = ensure_dataset("small", root)
    products = twin.table("products")
    hotels = products.loc[products["kind"].eq(ProductKind.HOTEL_ROOM), "product_id"]
    frames = []
    for table, day, sign in (("bookings", "booking_week", 1), ("cancellations", "cancel_week", -1)):
        rows = twin.table(table)
        rows = rows.loc[
            rows["product_id"].isin(hotels) & rows["stay_week"].lt(week_start(twin.config.as_of))
        ]
        frames.append(
            pd.DataFrame(
                {
                    "quarter": rows["stay_week"].dt.quarter,
                    "lead": (rows["stay_week"] - rows[day]).dt.days // 7,
                    "units": rows["units"] * sign,
                }
            )
        )
    events = pd.concat(frames, ignore_index=True)
    weekly = _event_curve(events["quarter"], events["lead"], events["units"])
    if not weekly[:, 0].any():
        raise ValueError("The small twin has no completed net hotel bookings")
    return weekly[:, np.arange(HORIZON) // 7], {
        "preset": "small",
        "config_hash": config_hash(twin.config),
        "max_lead_weeks": twin.config.dynamics.max_lead_weeks,
        "hotel_products": len(hotels),
        "net_final_units": int(weekly[:, 0].sum()),
    }


def _hotels_curve(path: Path) -> tuple[NDArray[np.float64], dict[str, object]]:
    fields = [
        "arrival_date_year",
        "arrival_date_month",
        "arrival_date_day_of_month",
        "lead_time",
        "stays_in_weekend_nights",
        "stays_in_week_nights",
        "is_canceled",
    ]
    raw = pd.read_csv(path, usecols=fields)
    stays = raw.loc[raw["is_canceled"].eq(0)]
    arrival = pd.to_datetime(
        stays["arrival_date_year"].astype(str)
        + "-"
        + stays["arrival_date_month"]
        + "-"
        + stays["arrival_date_day_of_month"].astype(str),
        format="%Y-%B-%d",
    )
    nights = stays["stays_in_weekend_nights"] + stays["stays_in_week_nights"]
    position = np.repeat(np.arange(len(stays)), nights.to_numpy(dtype=int))
    offset = np.arange(len(position)) - np.repeat(nights.cumsum() - nights, nights)
    stay = arrival.iloc[position].reset_index(drop=True) + pd.to_timedelta(offset, unit="D")
    lead = stays["lead_time"].iloc[position].reset_index(drop=True) + np.asarray(offset)
    return _event_curve(stay.dt.quarter, lead, pd.Series(1, index=stay.index)), {
        "source": str(path),
        "realized_room_nights": len(stay),
    }


def summarize_pace(
    pace: pd.DataFrame, twin: NDArray[np.float64], hotels: NDArray[np.float64] | None
) -> list[dict[str, object]]:
    """Compare matched unavailable-night shares with bookings at the same lead pairs and quarters."""
    if pace.empty:
        return []
    rows = pace.copy()
    for name, curve in (("small_twin", twin), ("hotels_public", hotels)):
        if curve is None:
            continue
        quarter = rows["quarter"].to_numpy(dtype=int) - 1
        first = curve[quarter, rows["earlier_lead"].to_numpy(dtype=int)]
        final = curve[quarter, rows["final_lead"].to_numpy(dtype=int)]
        rows[name] = np.divide(first, final, out=np.full(len(final), np.nan), where=final > 0)
    output: list[dict[str, object]] = []
    for keys, group in rows.groupby(["city", "quarter", "lead_bucket"], observed=True):
        city, quarter, bucket = keys
        final = int(group["final"].sum())
        newly_unavailable = int(group["became_unavailable"].sum())
        row = {
            "city": city,
            "quarter": int(quarter),
            "lead_bucket": bucket,
            "pairs": len(group),
            "mean_earlier_lead": float(group["earlier_lead"].mean()),
            "mean_final_lead": float(group["final_lead"].mean()),
            "matched_listing_nights": int(group["matched_listings"].sum()),
            "final_unavailable": final,
            "became_unavailable": newly_unavailable,
            "reopened": int(group["reopened"].sum()),
            "inside_airbnb": float(group["earlier"].sum() / final) if final else None,
            "still_unavailable_share": (final - newly_unavailable) / final if final else None,
        }
        for name in ("small_twin", "hotels_public"):
            if name in group:
                valid = group.loc[group[name].notna()]
                weight = valid["final"].sum()
                row[name] = (
                    float(np.average(valid[name], weights=valid["final"])) if weight else None
                )
        output.append(row)
    return output


def _reference_shares(curve: NDArray[np.float64]) -> dict[int, dict[int, float | None]]:
    return {
        quarter: {
            lead: float(row[lead] / row[0]) if row[0] > 0 else None for lead in REFERENCE_LEADS
        }
        for quarter, row in enumerate(curve, start=1)
    }


def _transitions(aggregates: pd.DataFrame) -> pd.DataFrame:
    frames = []
    covered = aggregates["listings"].ge(MIN_DAILY_COVERAGE * aggregates["eligible_listings"])
    for _, city in aggregates.loc[covered].groupby("city"):
        snapshots = [rows for _, rows in city.groupby("snapshot_date", sort=True)]
        for earlier, later in itertools.pairwise(snapshots):
            pair = earlier.merge(
                later, on=["city", "stay_date"], suffixes=("_first", "_last"), validate="one_to_one"
            )
            lead = (pair["stay_date"] - pair["snapshot_date_last"]).dt.days
            pair = pair.loc[lead.between(0, FORECAST_FINAL_LEAD)].copy()
            pair["earlier_lead"] = (pair["stay_date"] - pair["snapshot_date_first"]).dt.days
            pair["lead_bucket"] = _bucket(pair["earlier_lead"])
            frames.append(pair)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def _engine_inputs(
    frame: pd.DataFrame,
) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]]:
    supply = frame["listings_first"].to_numpy(dtype=float)
    prior = frame["prior"].to_numpy(dtype=float) * supply
    start = frame["unavailable_first"].to_numpy(dtype=float)
    share = frame["engine_share"].to_numpy(dtype=float)
    return supply, prior, start, share


def _blend_strength(earlier_predictions: pd.DataFrame) -> float:
    if earlier_predictions.empty:
        return 1.0
    supply, prior, start, share = _engine_inputs(earlier_predictions)
    target = (
        earlier_predictions["occupancy_proxy_last"].to_numpy(dtype=float) * supply - start
    ).clip(min=0)
    scale = 1 + prior * (1 - share)

    def loss(log_strength: float) -> float:
        predicted = pickup_estimate(prior, start, share, np.exp(log_strength))
        return float(np.mean(((predicted - target) / scale) ** 2))

    fitted = minimize_scalar(loss, bounds=(-6, 10), method="bounded", options={"xatol": 1e-6})
    if not fitted.success:
        logger.warning("Calendar pickup strength fit did not converge; using unit strength")
        return 1.0
    return float(np.exp(fitted.x))


def forecast_snapshots(aggregates: pd.DataFrame) -> pd.DataFrame:
    """Predict later-scrape occupancy using only earlier observed transitions and lead support."""
    transitions = _transitions(aggregates)
    if transitions.empty:
        return pd.DataFrame()
    transitions["change"] = (
        transitions["occupancy_proxy_last"] - transitions["occupancy_proxy_first"]
    )
    end = transitions["occupancy_proxy_last"]
    transitions["share"] = (transitions["occupancy_proxy_first"] / end.where(end > 0)).clip(0, 1)
    predictions: list[pd.DataFrame] = []
    for _, city in transitions.groupby("city"):
        scored: list[pd.DataFrame] = []
        for origin, rows in city.groupby("snapshot_date_first", sort=True):
            target_date = rows["snapshot_date_last"].iloc[0]
            history = city.loc[
                city["snapshot_date_last"].le(origin) & city["stay_date"].lt(target_date)
            ]
            if history.empty:
                continue
            history = history.groupby("lead_bucket", observed=True).agg(
                additive_change=("change", "mean"),
                prior=("occupancy_proxy_last", "mean"),
                initial=("occupancy_proxy_first", "mean"),
                engine_share=("share", "mean"),
                training_rows=("change", "size"),
            )
            frame = rows.merge(history, on="lead_bucket", how="inner", validate="many_to_one")
            if frame.empty:
                continue
            first = frame["occupancy_proxy_first"]
            frame["additive"] = (first + frame["additive_change"]).clip(0, 1)
            initial = frame["initial"].where(frame["initial"] > 0)
            frame["multiplicative"] = (first * (frame["prior"] / initial)).fillna(frame["prior"])
            frame["multiplicative"] = frame["multiplicative"].clip(0, 1)
            frame["engine_share"] = frame["engine_share"].fillna(0)
            earlier = pd.concat(scored, ignore_index=True) if scored else pd.DataFrame()
            if not earlier.empty:
                earlier = earlier.loc[
                    earlier["snapshot_date_last"].le(origin) & earlier["stay_date"].lt(target_date)
                ]
            strength = _blend_strength(earlier)
            supply, prior, booked, share = _engine_inputs(frame)
            frame["engine_pickup"] = (
                (booked + pickup_estimate(prior, booked, share, strength)) / supply
            ).clip(0, 1)
            frame["engine_strength"] = strength
            scored.append(frame)
        predictions.extend(scored)
    return pd.concat(predictions, ignore_index=True) if predictions else pd.DataFrame()


def summarize_forecasts(predictions: pd.DataFrame) -> list[dict[str, object]]:
    """Report occupancy and signed-change WAPE and bias with equal weight per city-stay forecast."""
    if predictions.empty:
        return []
    summaries: list[dict[str, object]] = []
    slices = [
        ({"scope": "all"}, predictions),
        *[
            ({"lead_bucket": bucket}, rows)
            for bucket, rows in predictions.groupby("lead_bucket", observed=True)
        ],
        *[
            ({"city": city, "lead_bucket": bucket}, rows)
            for (city, bucket), rows in predictions.groupby(["city", "lead_bucket"], observed=True)
        ],
    ]
    for key, rows in slices:
        actual = rows["occupancy_proxy_last"]
        change = actual - rows["occupancy_proxy_first"]
        occupancy_mass, change_mass = float(actual.abs().sum()), float(change.abs().sum())
        for method in METHODS:
            error = rows[method] - actual
            absolute_error, bias = float(error.abs().sum()), float(error.sum())
            summaries.append(
                {
                    **key,
                    "forecasts": len(rows),
                    "method": method,
                    "wape": absolute_error / occupancy_mass if occupancy_mass else None,
                    "bias": bias / occupancy_mass if occupancy_mass else None,
                    "remaining_wape": absolute_error / change_mass if change_mass else None,
                    "remaining_bias": bias / change_mass if change_mass else None,
                    "mae_occupancy": absolute_error / len(rows),
                }
            )
    return summaries


def _origin_metrics(predictions: pd.DataFrame) -> list[dict[str, object]]:
    if predictions.empty:
        return []
    return [
        {
            "city": city,
            "origin": first.date().isoformat(),
            "target": last.date().isoformat(),
            "engine_strength": float(rows["engine_strength"].iloc[0]),
            "metrics": [m for m in summarize_forecasts(rows) if m.get("scope") == "all"],
        }
        for (city, first, last), rows in predictions.groupby(
            ["city", "snapshot_date_first", "snapshot_date_last"]
        )
    ]


def evaluate_inside_airbnb(root: Path, report: Path, hotels_path: Path) -> None:
    """Aggregate the downloaded archive, run the two comparisons and persist auditable results."""
    receipts = verify_sources(root)
    counts = []
    aggregates = []
    matches = []
    for city in dict.fromkeys(snapshot.city for snapshot in SNAPSHOTS):
        calendars = []
        for snapshot in SNAPSHOTS:
            if snapshot.city != city:
                continue
            calendar = read_calendar(root, snapshot)
            calendars.append(calendar)
            counts.append(
                {"city": city, "snapshot_date": snapshot.scraped_on.isoformat(), **calendar.counts}
            )
            aggregates.append(calendar.aggregate())
        matches.append(matched_pace(calendars))
    daily = pd.concat(aggregates, ignore_index=True)
    pace = pd.concat(matches, ignore_index=True)
    with tempfile.TemporaryDirectory(prefix="ov-inside-airbnb-twin-") as scratch:
        twin, twin_info = _twin_curve(Path(scratch))
    hotels, hotels_info = _hotels_curve(hotels_path) if hotels_path.is_file() else (None, None)
    predictions = forecast_snapshots(daily)
    metrics = summarize_forecasts(predictions)
    daily.to_parquet(root / "daily.parquet", index=False)
    pace.to_parquet(root / "matched-pace.parquet", index=False)
    predictions.to_parquet(root / "predictions.parquet", index=False)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(
        json.dumps(
            {
                "receipts": receipts,
                "snapshots": counts,
                "daily_observations": len(daily),
                "minimum_daily_listing_coverage": MIN_DAILY_COVERAGE,
                "pace": {
                    "final_lead_max": PACE_FINAL_LEAD,
                    "small_twin": twin_info,
                    "hotels_public": hotels_info,
                    "reference_shares_at_lead": {
                        "small_twin": _reference_shares(twin),
                        "hotels_public": _reference_shares(hotels) if hotels is not None else None,
                    },
                    "by_city_quarter_lead": summarize_pace(pace, twin, hotels),
                    "excluding_march_scrapes": summarize_pace(
                        pace.loc[
                            pace["earlier_snapshot"].dt.month.ne(3)
                            & pace["final_snapshot"].dt.month.ne(3)
                        ],
                        twin,
                        hotels,
                    )
                    if not pace.empty
                    else [],
                },
                "forecast": {
                    "target_lead_max": FORECAST_FINAL_LEAD,
                    "metrics": metrics,
                    "by_origin": _origin_metrics(predictions),
                },
            },
            indent=2,
            allow_nan=False,
        )
        + "\n",
        encoding="utf-8",
    )


def main() -> None:
    """Run the downloaded data comparison using a temporary small twin dataset."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--hotels", type=Path, default=DEFAULT_HOTELS)
    args = parser.parse_args()
    evaluate_inside_airbnb(args.root, args.report, args.hotels)
    Console().print(f"Wrote {args.report}")


if __name__ == "__main__":
    main()
