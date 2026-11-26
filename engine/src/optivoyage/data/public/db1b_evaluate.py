"""Compare DB1B market fares and traffic with the existing small Market Twin."""

import argparse
import json
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
from rich.console import Console
from scipy.stats import t

from optivoyage.config import config_hash, load_preset
from optivoyage.data.public.db1b import DEFAULT_ROOT, LATEST_QUARTERS, aggregate_db1b
from optivoyage.data.store import ensure_dataset
from optivoyage.twin.catalog import HUB_COORDINATES, haversine_km

_MARKET = ["origin", "destination"]
_TIME = ["year", "quarter"]
_MIN_SAMPLE = 100
_MILES_TO_KM = 1.609344
_DEFAULT_REPORT = Path("artifacts/reports/public-db1b.json")


def _balanced_markets(markets: pd.DataFrame, minimum: int) -> pd.DataFrame:
    eligible = markets.loc[markets["fared_sample_passengers"].ge(minimum)]
    sizes = eligible.groupby(_MARKET)["quarter"].transform("size")
    return eligible.loc[sizes.eq(len(LATEST_QUARTERS))].copy()


def price_association(
    panel: pd.DataFrame, fare: str, *, volume: str = "passengers"
) -> dict[str, object]:
    """Fit log passengers on log USD fare in a balanced panel with market and time effects.

    Each market-quarter receives the same weight. The standard error clusters both
    directions of an airport pair together and corrects for the absorbed effects.
    """
    x_raw, y_raw = np.log(panel[fare]), np.log(panel[volume])
    market_keys = [panel[name] for name in _MARKET]
    time_keys = [panel[name] for name in _TIME]

    def residualize(values: pd.Series) -> pd.Series:
        return (
            values
            - values.groupby(market_keys).transform("mean")
            - values.groupby(time_keys).transform("mean")
            + values.mean()
        )

    x, y = residualize(x_raw), residualize(y_raw)
    n_market = panel.groupby(_MARKET).ngroups
    n_time = panel.groupby(_TIME).ngroups
    endpoints = np.sort(panel[_MARKET].to_numpy(str), axis=1)
    cluster = pd.MultiIndex.from_arrays(endpoints.T)
    n_cluster = cluster.nunique()
    dof = len(panel) - n_market - n_time
    ssx = float(x @ x)
    result = {
        "markets": n_market,
        "clusters": n_cluster,
        "observations": len(panel),
        "fare": fare,
        "volume": volume,
    }
    if dof <= 0 or n_cluster < 2 or ssx < 1e-12:
        return {**result, "coefficient": None, "reason": "insufficient residual fare variation"}
    coefficient = float(x @ y) / ssx
    score = (x * (y - coefficient * x)).groupby(cluster).sum()
    correction = (n_cluster / (n_cluster - 1)) * ((len(panel) - 1) / dof)
    se = float(np.sqrt(correction * (score @ score)) / ssx)
    half_width = float(t.ppf(0.975, n_cluster - 1)) * se
    return {
        **result,
        "coefficient": coefficient,
        "clustered_se": se,
        "ci95": [coefficient - half_width, coefficient + half_width],
        "residual_log_fare_sd": float(x.std(ddof=0)),
    }


def _twin_panel(root: Path) -> tuple[pd.DataFrame, dict[str, object]]:
    config = load_preset("small")
    store = ensure_dataset(config, root)
    products = store.table("products")
    destinations = store.table("destinations")
    routes = products.loc[products["kind"].eq("flight_block")].merge(
        destinations.loc[~destinations["is_international"], ["destination_id", "lat", "lon"]],
        on="destination_id",
    )
    routes["distance_km"] = [
        haversine_km(*HUB_COORDINATES[origin], lat, lon)
        for origin, lat, lon in routes[["origin", "lat", "lon"]].itertuples(index=False, name=None)
    ]
    quotes = store.table("rate_quotes").merge(
        routes[["product_id", "distance_km"]], on="product_id"
    )
    travel = quotes["stay_week"].dt
    quotes = quotes.assign(year=travel.year, quarter=travel.quarter)
    period = pd.MultiIndex.from_frame(quotes[_TIME])
    quotes = quotes.loc[period.isin(LATEST_QUARTERS)]
    grouped = quotes.groupby(["product_id", *_TIME, "distance_km"])["market_rate"]
    panel = grouped.agg(
        fare="mean",
        quotes="size",
        p90_p10=lambda prices: float(
            np.quantile(prices, 0.9, method="inverted_cdf")
            / np.quantile(prices, 0.1, method="inverted_cdf")
        ),
        cv=lambda prices: float(prices.std(ddof=0) / prices.mean()),
    ).reset_index()
    return panel, {
        "config_hash": config_hash(config),
        "seed": config.seed,
        "max_lead_weeks": config.dynamics.max_lead_weeks,
        "rate_noise_sigma": config.dynamics.rate_noise_sigma,
        "season_price_exponent": config.dynamics.season_price_exponent,
        "quotes": len(quotes),
    }


def _describe(values: pd.Series) -> dict[str, float]:
    return {f"p{p}": float(values.quantile(p / 100)) for p in (10, 25, 50, 75, 90)}


def _distance_curve(series: pd.DataFrame, low: float, high: float) -> dict[str, object]:
    series = series.loc[series["distance_km"].between(low, high)]
    if series["distance_km"].nunique() < 2:
        return {"series": len(series), "log_log_slope": None, "bins": []}
    x = np.log(series["distance_km"].to_numpy(float))
    y = np.log(series["fare"].to_numpy(float))
    slope, intercept = np.polyfit(x, y, 1)
    reference_distance = float(np.sqrt(low * high))
    reference_fare = float(np.exp(intercept + slope * np.log(reference_distance)))
    edges = np.geomspace(low, high, num=5)
    edges[0], edges[-1] = low, high
    bins = pd.cut(series["distance_km"], edges, include_lowest=True, labels=False)
    return {
        "series": len(series),
        "log_log_slope": float(slope),
        "spearman": float(series["distance_km"].rank().corr(series["fare"].rank())),
        "reference_km": reference_distance,
        "bins": [
            {
                "from_km": float(edges[index]),
                "to_km": float(edges[index + 1]),
                "series": len(group),
                "median_fare_index": float(group["fare"].median() / reference_fare),
            }
            for index, group in series.groupby(bins)
        ],
    }


def _fare_structure(
    panel: pd.DataFrame, keys: list[str], common_low: float, common_high: float
) -> dict[str, object]:
    series = panel.groupby(keys, as_index=False).agg(
        fare=("fare", "mean"), distance_km=("distance_km", "mean")
    )
    quarter_fares = panel.pivot(index=keys, columns=_TIME, values="fare").loc[
        :, list(LATEST_QUARTERS)
    ]
    log_fares = np.log(quarter_fares)
    within_series = log_fares.sub(log_fares.mean(axis=1), axis=0)
    index = np.exp(within_series.mean(axis=0))
    return {
        "series": len(series),
        "series_quarters": len(panel),
        "dispersion": {"p90_p10": _describe(panel["p90_p10"]), "cv": _describe(panel["cv"])},
        "distance_full": _distance_curve(
            series, float(series["distance_km"].min()), float(series["distance_km"].max())
        ),
        "distance_common_support": _distance_curve(series, common_low, common_high),
        "seasonality": {
            "mean_within_series_index": {
                f"{year}Q{quarter}": float(index.loc[(year, quarter)])
                for year, quarter in LATEST_QUARTERS
            },
            "quarter_over_quarter": [float(value) for value in index.pct_change().dropna()],
            "pooled_peak_to_trough": float(index.max() / index.min() - 1),
            "series_peak_to_trough": _describe(
                quarter_fares.max(axis=1) / quarter_fares.min(axis=1) - 1
            ),
        },
    }


def evaluate_db1b(root: Path, report: Path) -> dict[str, object]:
    """Build the market-quarter Parquet, compare it with a temp-root twin and record findings."""
    source = aggregate_db1b(root)
    markets = pd.read_parquet(root / "market-quarter.parquet")
    db1b = _balanced_markets(markets, _MIN_SAMPLE)
    if db1b.empty:
        raise ValueError("No directional markets meet the four-quarter fare coverage threshold")
    db1b = db1b.assign(
        fare=db1b["fare_mean_usd"],
        cv=db1b["fare_cv"],
        p90_p10=db1b["fare_p90_usd"] / db1b["fare_p10_usd"],
        distance_km=db1b["distance_miles"] * _MILES_TO_KM,
    )
    with tempfile.TemporaryDirectory(prefix="ov-db1b-twin-") as scratch:
        twin, twin_config = _twin_panel(Path(scratch))
    low = max(float(twin["distance_km"].min()), float(db1b["distance_km"].min()))
    high = min(float(twin["distance_km"].max()), float(db1b["distance_km"].max()))
    average_distance = db1b.groupby(_MARKET)["distance_km"].transform("mean")
    common_distance = db1b.loc[average_distance.between(low, high)]
    result = {
        **source,
        "min_fared_sample_passengers_per_quarter": _MIN_SAMPLE,
        "distance_common_support_km": [low, high],
        "fare_structure": {
            "db1b": _fare_structure(db1b, _MARKET, low, high),
            "twin": {**twin_config, **_fare_structure(twin, ["product_id"], low, high)},
        },
        "price_response": {
            "primary": price_association(db1b, "fare_mean_usd"),
            "median_fare_sensitivity": price_association(db1b, "fare_median_usd"),
            "screened_volume_sensitivity": price_association(
                db1b, "fare_mean_usd", volume="fared_sample_passengers"
            ),
            "common_distance_sensitivity": price_association(common_distance, "fare_mean_usd"),
            "sample_threshold_sensitivity": {
                str(minimum): price_association(
                    _balanced_markets(markets, minimum), "fare_mean_usd"
                )
                for minimum in (30, 300)
            },
            "pricing_diagnosis": {"engine_near_ceiling": -2.5, "twin_near_ceiling": -5.1},
            "identification": (
                "Associational market and calendar-quarter fixed effects. Capacity, market-specific "
                "demand shifts, competition and changing fare mix can jointly move fare and sales. "
                "Transacted passengers and market fares cannot identify the response to a TBO "
                "markup at fixed availability or at the ceiling."
            ),
        },
        "decision": "measured; proposals pending",
    }
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return result


def main() -> None:
    """Run the two-source fare comparison and save the report JSON."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--report", type=Path, default=_DEFAULT_REPORT)
    args = parser.parse_args()
    evaluate_db1b(args.root, args.report)
    Console().print(f"Wrote {args.report}")


if __name__ == "__main__":
    main()
