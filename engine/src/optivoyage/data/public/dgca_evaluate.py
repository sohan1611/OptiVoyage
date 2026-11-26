"""Monthly, version-aware flight forecasts and a descriptive Market Twin calibration check."""

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import cast

import lightgbm as lgb
import numpy as np
import pandas as pd
import typer

from optivoyage.data.public.openflights import (
    FEATURE_COLUMNS as OPENFLIGHTS_FEATURES,
)
from optivoyage.data.public.openflights import (
    SOURCE_FILES as OPENFLIGHTS_SOURCE_FILES,
)
from optivoyage.data.public.openflights import (
    RouteFeatures,
    dgca_route_features,
    download_openflights,
    load_catalog,
)
from optivoyage.data.public.sources import source_fingerprint
from optivoyage.demand.conformal import HorizonCalibration
from optivoyage.demand.diagnostics import interval_diagnostics
from optivoyage.demand.lgbm import MODEL_DEFAULTS

app = typer.Typer(help="Download, prepare and evaluate official monthly domestic passenger data.")
CALENDAR = Path(__file__).with_name("calendars") / "india_festivals.csv"
OPENFLIGHTS_ROOT = Path("artifacts/public-data/openflights")
OPENFLIGHTS_REPORT = Path("artifacts/reports/public-openflights.json")
FEATURES = [
    "horizon",
    "target_month",
    "month_sin",
    "month_cos",
    "days",
    "trend",
    "log_base",
    "lag0",
    "lag1",
    "lag2",
    "lag3",
    "lag11",
    "seasonal_ratio",
    "recent_ratio",
    "series",
]


@dataclass(frozen=True, slots=True)
class EvaluationOptions:
    """Fixed monthly origins, COVID exclusions and deterministic quantile-tree training settings."""

    start: str = "2023-12"
    end: str = "2026-07"
    stride: int = 3
    rounds: int = 150
    seed: int = 7


def festival_features(months: pd.Series, calendar: pd.DataFrame) -> pd.DataFrame:
    """Return month-level named event-intensity sums using only predetermined calendar dates."""
    events = calendar.copy()
    events["month"] = pd.to_datetime(events["start_date"]).dt.to_period("M").dt.to_timestamp()
    pivot = events.pivot_table(
        index="month", columns="name", values="intensity", aggfunc="sum", fill_value=0
    )
    result = pivot.reindex(pd.DatetimeIndex(months), fill_value=0).reset_index(drop=True)
    result.columns = [
        "festival_" + str(c).lower().replace(" ", "_").replace("/", "_") for c in result
    ]
    return result.astype(float)


def monthly_examples(panel: pd.DataFrame, calendar: pd.DataFrame) -> pd.DataFrame:
    """Build monthly direct 1-3 horizon examples; every lag must precede its decision and be version-available.

    COVID 2020-2021 observations are excluded from targets and lag features, rather
    than interpolated. Absent routes remain missing. A pooled model can forecast a
    recently seen route without inventing years of route history.
    """
    required = {"series", "month", "passengers", "available_on"}
    if not required <= set(panel):
        raise ValueError(
            "Monthly examples require source-version availability and passenger columns"
        )
    if panel.duplicated(["month", "series"]).any():
        raise ValueError("Monthly examples require unique series/month keys")
    clean = panel.loc[~panel["month"].dt.year.isin([2020, 2021])].copy()
    if "origin" in clean:
        clean = clean.loc[clean["origin"].ne(clean["destination"])].copy()
    parts: list[pd.DataFrame] = []
    # Candidates come exclusively from observations known at the historical origin.
    months = pd.date_range(clean["month"].min(), clean["month"].max(), freq="MS")
    for origin in months:
        decision = origin + pd.offsets.MonthBegin(1) - pd.Timedelta(nanoseconds=1)
        known = clean.loc[clean["month"].le(origin) & clean["available_on"].le(decision)]
        recent = known.loc[known["month"].ge(origin - pd.offsets.MonthBegin(3))]
        series = sorted(recent["series"].unique())
        if not series:
            continue
        lookup = known.set_index(["series", "month"])["passengers"]
        counts = known.groupby("series").size()
        for horizon in (1, 2, 3):
            target = origin + pd.offsets.MonthBegin(horizon)
            frame = pd.DataFrame({"series": series})
            frame["origin_month"], frame["decision"], frame["month"] = origin, decision, target
            frame["horizon"] = horizon
            frame["history_count"] = frame["series"].map(counts)
            for lag in (0, 1, 2, 3, 11):
                keys = pd.MultiIndex.from_arrays(
                    [series, [origin - pd.offsets.MonthBegin(lag)] * len(series)]
                )
                frame[f"lag{lag}_units"] = lookup.reindex(keys).to_numpy(float)
            keys = pd.MultiIndex.from_arrays(
                [series, [target - pd.offsets.MonthBegin(12)] * len(series)]
            )
            seasonal = lookup.reindex(keys).to_numpy(float)
            recents = frame[["lag0_units", "lag1_units", "lag2_units", "lag3_units"]]
            frame["base"] = recents.mean(axis=1)
            frame["seasonal_naive"] = pd.Series(seasonal).fillna(recents.bfill(axis=1).iloc[:, 0])
            frame["seasonal_fallback"] = np.isnan(seasonal)
            frame["moving_average"] = recents.mean(axis=1)
            frame["target_month"] = target.month
            frame["month_sin"] = np.sin(2 * np.pi * target.month / 12)
            frame["month_cos"] = np.cos(2 * np.pi * target.month / 12)
            frame["days"] = target.days_in_month
            frame["trend"] = target.year * 12 + target.month - 2019 * 12
            frame["log_base"] = np.log1p(frame["base"])
            for lag in (0, 1, 2, 3, 11):
                frame[f"lag{lag}"] = np.log1p(frame[f"lag{lag}_units"]) - frame["log_base"]
            frame["seasonal_ratio"] = np.log1p(frame["seasonal_naive"]) - frame["log_base"]
            frame["recent_ratio"] = frame["lag1"] - frame["lag2"]
            events = festival_features(frame["month"], calendar)
            frame = pd.concat([frame, events], axis=1)
            parts.append(frame)
    if not parts:
        raise ValueError("No historically available monthly observations")
    examples = pd.concat(parts, ignore_index=True)
    labels = clean[["month", "series", "passengers", "available_on"]]
    result = examples.merge(labels, on=["month", "series"], how="left", validate="many_to_one")
    return result.loc[result["base"].notna()].reset_index(drop=True)


def score(predictions: pd.DataFrame) -> dict[str, float | int | None]:
    """Return P50 WAPE, signed bias relative to actual volume, and row-weighted coverage."""
    actual = predictions["actual"].to_numpy(float)
    if not len(actual) or not np.isfinite(actual).all() or (actual < 0).any():
        raise ValueError("Scoring requires finite nonnegative observed targets")
    denominator = float(actual.sum())
    error = predictions["p50"].to_numpy(float) - actual
    return {
        "rows": len(actual),
        "passengers": denominator,
        "wape": float(np.abs(error).sum()) / denominator if denominator else None,
        "bias": float(error.sum()) / denominator if denominator else None,
        "coverage_p10_p90": float(
            ((actual >= predictions["p10"]) & (actual <= predictions["p90"])).mean()
        ),
    }


def _matrix(frame: pd.DataFrame, columns: list[str], levels: list[str]) -> pd.DataFrame:
    matrix = frame[columns].copy()
    matrix["series"] = pd.Categorical(matrix["series"], categories=levels)
    return matrix


def calibration_split(training: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Reserve six recent completed target months behind an earlier, version-aware fit.

    The auxiliary fit precedes every calibration decision, and excludes all
    calibration target months, including alternate horizons of the same target.
    Production point models still use their original full expanding history.
    """
    months = pd.DatetimeIndex(training["month"].unique()).sort_values()
    recent = training.loc[training["month"].isin(months[-6:])].copy()
    first_origin = recent["origin_month"].min()
    cutoff = first_origin - pd.Timedelta(nanoseconds=1)
    prefix = training.loc[
        training["available_on"].le(cutoff)
        & training["month"].lt(first_origin)
        & training["origin_month"].lt(first_origin)
    ].copy()
    if prefix.empty or recent.empty:
        raise ValueError("Monthly calibration requires an earlier available training prefix")
    return prefix, recent


def rolling_evaluate(
    examples: pd.DataFrame,
    options: EvaluationOptions = EvaluationOptions(),
    *,
    openflights: RouteFeatures | None = None,
) -> tuple[pd.DataFrame, dict[str, object]]:
    """Fit expanding pooled log-demand quantiles and baselines on identical version-aware monthly origins.

    Historical labels must be available by the fit decision. Baseline intervals
    use earlier observed log residuals only. No test-fold residual calibrates its
    own interval. Opting into OpenFlights compares two no-calendar tree models
    on exactly the same folds, rows and calibration settings.
    """
    if options.stride < 1 or options.rounds < 1 or options.seed < 0:
        raise ValueError("Require positive stride/rounds and nonnegative seed")
    origins = pd.date_range(options.start + "-01", options.end + "-01", freq="MS")[
        :: options.stride
    ]
    rows: list[pd.DataFrame] = []
    audit: list[dict[str, object]] = []
    skipped: list[dict[str, object]] = []
    festival_columns = [c for c in examples if c.startswith("festival_")]
    models = {"lightgbm": FEATURES}
    baselines: tuple[str, ...] = ("seasonal_naive", "moving_average")
    prediction_columns = ["series", "origin_month", "month", "horizon", "passengers"]
    if openflights is None:
        models["lightgbm_festivals"] = FEATURES + festival_columns
    else:
        examples = examples.merge(
            openflights.frame[["series", *OPENFLIGHTS_FEATURES]],
            on="series",
            how="left",
            validate="many_to_one",
        )
        models["lightgbm_openflights"] = [*FEATURES, *OPENFLIGHTS_FEATURES]
        baselines = ()
        prediction_columns.append("history_count")
    for origin in origins:
        decision = origin + pd.offsets.MonthBegin(1) - pd.Timedelta(nanoseconds=1)
        training = examples.loc[
            examples["available_on"].le(decision)
            & examples["month"].le(origin)
            & examples["origin_month"].lt(origin)
            & examples["passengers"].notna()
            & ~examples["month"].dt.year.isin([2020, 2021])
        ].copy()
        candidates = examples.loc[examples["origin_month"].eq(origin)].copy()
        testing = candidates.copy()
        scorable = testing["passengers"].notna()
        if training["month"].nunique() < 24 or not scorable.any():
            skipped.append(
                {
                    "origin": str(origin.date()),
                    "training_months": int(training["month"].nunique()),
                    "candidate_rows": len(candidates),
                    "scorable_rows": int(scorable.sum()),
                    "reason": "Require 24 completed non-COVID training months and at least one published target for a known route.",
                }
            )
            continue
        levels = sorted(training["series"].unique())
        target = np.log1p(training["passengers"].to_numpy(float)) - training["log_base"].to_numpy(
            float
        )
        prefix, calibration_rows = calibration_split(training)
        calibration_audit: list[dict[str, object]] = []
        audit.append(
            {
                "origin": str(origin.date()),
                "decision": str(decision),
                "training_rows": len(training),
                "training_max_month": str(training["month"].max().date()),
                "training_max_available_on": str(training["available_on"].max()),
                "candidate_rows": len(candidates),
                "scored_rows": int(scorable.sum()),
                "scored_passengers": int(testing["passengers"].sum()),
                "series": int(testing.loc[scorable, "series"].nunique()),
                "seasonal_fallback_rows": int(testing.loc[scorable, "seasonal_fallback"].sum()),
                "calibration_start": str(calibration_rows["month"].min().date()),
                "calibration_end": str(calibration_rows["month"].max().date()),
                "calibration_first_decision": str(calibration_rows["decision"].min()),
                "calibration_rows": len(calibration_rows),
                "calibration_prefix_rows": len(prefix),
                "calibration_prefix_max_month": str(prefix["month"].max().date()),
                "calibration_prefix_max_available_on": str(prefix["available_on"].max()),
                "calibration_groups": calibration_audit,
            }
        )
        for model_name, columns in models.items():
            train = _matrix(training, columns, levels)
            test = _matrix(testing, columns, levels)
            params = MODEL_DEFAULTS | {
                "num_threads": 1,
                "seed": options.seed,
                "feature_fraction_seed": options.seed,
                "bagging_seed": options.seed,
                "data_random_seed": options.seed,
                "num_leaves": 31,
                "min_data_in_leaf": 80,
            }
            values = []
            calibration_values = []
            prefix_levels = sorted(prefix["series"].unique())
            prefix_matrix = _matrix(prefix, columns, prefix_levels)
            calibration_matrix = _matrix(calibration_rows, columns, prefix_levels)
            prefix_target = np.log1p(prefix["passengers"].to_numpy(float)) - prefix[
                "log_base"
            ].to_numpy(float)
            for quantile in (0.1, 0.5, 0.9):
                model = lgb.train(
                    params | {"alpha": quantile},
                    lgb.Dataset(train, label=target, categorical_feature=["series"]),
                    num_boost_round=options.rounds,
                )
                prediction = np.asarray(model.predict(test, num_threads=1), dtype=float)
                values.append(
                    np.maximum(np.expm1(prediction + testing["log_base"].to_numpy(float)), 0)
                )
                auxiliary = lgb.train(
                    params | {"alpha": quantile},
                    lgb.Dataset(prefix_matrix, label=prefix_target, categorical_feature=["series"]),
                    num_boost_round=options.rounds,
                )
                calibration_values.append(
                    np.asarray(auxiliary.predict(calibration_matrix, num_threads=1), dtype=float)
                    + calibration_rows["log_base"].to_numpy(float)
                )
            result = testing[prediction_columns].rename(columns={"passengers": "actual"})
            result[["p10", "p50", "p90"]] = np.sort(np.column_stack(values), axis=1)
            interval_calibration = HorizonCalibration.fit(
                np.maximum(np.sort(np.column_stack(calibration_values), axis=1), 0),
                np.log1p(calibration_rows["passengers"].to_numpy(float)),
                calibration_rows["horizon"].to_numpy(np.int64),
            )
            result[["raw_p10", "raw_p50", "raw_p90"]] = result[["p10", "p50", "p90"]]
            corrected = np.maximum(
                np.expm1(
                    interval_calibration.apply(
                        np.log1p(result[["p10", "p50", "p90"]].to_numpy(float)),
                        testing["horizon"].to_numpy(np.int64),
                    )
                ),
                0,
            )
            result[["p10", "p90"]] = corrected[:, [0, 2]]
            result["model"] = model_name
            calibration_audit.append(
                {
                    "model": result["model"].iloc[0],
                    "pooled_log_adjustment": interval_calibration.pooled,
                    "min_rows": interval_calibration.min_rows,
                    "groups": interval_calibration.groups,
                }
            )
            rows.append(result)
        for baseline in baselines:
            result = testing[prediction_columns].rename(columns={"passengers": "actual"})
            result["p50"] = testing[baseline]
            for horizon in (1, 2, 3):
                calibration = training.loc[training["horizon"].eq(horizon)]
                error = np.log1p(calibration["passengers"]) - np.log1p(calibration[baseline])
                low, high = np.quantile(error.dropna(), [0.1, 0.9])
                mask = result["horizon"].eq(horizon)
                result.loc[mask, "p10"] = np.maximum(
                    np.expm1(np.log1p(result.loc[mask, "p50"]) + min(low, 0)), 0
                )
                result.loc[mask, "p90"] = np.maximum(
                    np.expm1(np.log1p(result.loc[mask, "p50"]) + max(high, 0)), 0
                )
            result["model"] = baseline
            result["p10"] = np.minimum(result["p10"], result["p50"])
            result["p90"] = np.maximum(result["p90"], result["p50"])
            rows.append(result)
    if not rows:
        raise ValueError(
            "No origin has at least 24 observed non-COVID training months and test observations"
        )
    predictions = pd.concat(rows, ignore_index=True)
    metrics: dict[str, object] = {}
    for model, frame in predictions.groupby("model"):
        frame = frame.loc[frame["actual"].notna()]
        model_metrics: dict[str, object] = dict(score(frame)) | {
            "by_horizon": {str(h): score(g) for h, g in frame.groupby("horizon")},
            "interval_diagnostics": interval_diagnostics(frame.assign(date=frame["month"])),
        }
        if openflights is not None:
            cold_start = frame.loc[frame["history_count"].lt(12)]
            model_metrics["cold_start"] = score(cold_start) if not cold_start.empty else None
        if str(model).startswith("lightgbm"):
            raw = frame.drop(columns=["p10", "p50", "p90"]).rename(
                columns={"raw_p10": "p10", "raw_p50": "p50", "raw_p90": "p90"}
            )
            model_metrics["raw_interval_diagnostics"] = interval_diagnostics(
                raw.assign(date=raw["month"])
            )
        metrics[str(model)] = model_metrics
    return predictions, {
        "options": asdict(options),
        "metrics": metrics,
        "origins": audit,
        "skipped_origins": skipped,
        "covid": "Exclude 2020-2021 target and lag observations. No interpolation; score recovery/normal demand only.",
        "availability": "Each workbook version is visible only at/after its ETag-verified S3 Last-Modified and month end. This enforces temporal cutoffs against observed asset versions; S3 timestamps are a publication proxy, not proof of historical public release or portal-link availability. Initial publication dates and earlier vintages remain unverified.",
        "baseline_intervals": "Empirical 10th/90th log residuals on earlier version-available training examples, separately by horizon.",
        "calibration": "Auxiliary trees fit before every calibration decision; six most recent completed, version-visible target months estimate signed finite-sample central-80% log CQR corrections by horizon and fixed predicted-scale decade (minimum 100 rows), falling back to horizon then pooled. Production trees/P50 unchanged. No evaluation residual is used to calibrate its own forecast; no settings selected on evaluation folds.",
        "model": f"Pooled direct monthly LightGBM quantiles, existing MODEL_DEFAULTS; log1p demand offset by visible recent demand; {options.rounds} fixed rounds, 31 leaves, no held-out tuning. Weekly entry point is incompatible with monthly observations.",
        "calendar_selection": "Calendar ablation is exploratory; keep only on lower pooled WAPE on identical rows. Reusing these folds for selection is not an independent validation of the selected feature set."
        if openflights is None
        else "Festival features are disabled for both OpenFlights comparison arms.",
    }


def monthly_index(totals: pd.DataFrame) -> pd.Series:
    """Normalize complete non-COVID calendar years to annual-mean monthly totals, then average by month of year."""
    frame = totals.loc[~totals["month"].dt.year.isin([2020, 2021])].copy()
    frame["year"] = frame["month"].dt.year
    counts = frame.groupby("year")["month"].nunique()
    frame = frame.loc[frame["year"].isin(counts.index[counts.eq(12)])]
    if frame.empty:
        raise ValueError("Seasonality requires a complete non-COVID year")
    frame["index"] = frame["passengers"] / frame.groupby("year")["passengers"].transform("mean")
    result = frame.groupby(frame["month"].dt.month)["index"].mean().reindex(range(1, 13))
    return result / result.mean()


def twin_comparison(totals: pd.DataFrame) -> dict[str, object]:
    """Compare real monthly passenger indices with small-preset domestic flight expected demand, without editing parameters."""
    from optivoyage.config import load_preset
    from optivoyage.domain.time import weeks_between
    from optivoyage.twin.catalog import build_catalog
    from optivoyage.twin.demand import build_demand, generate_shocks, product_parameters
    from optivoyage.utils.rng import make_rng, spawn

    config = load_preset("small")
    catalog = build_catalog(config)
    weeks = weeks_between(config.history_start, config.horizon_end)
    streams = spawn(make_rng(config.seed), 11)
    parameters = product_parameters(catalog, streams[10])
    shocks = generate_shocks(config, catalog.destinations, weeks, streams[0])
    surface = build_demand(catalog, weeks, parameters, shocks, streams[1])
    destinations = catalog.destinations.set_index("destination_id")
    domestic = ~catalog.products["destination_id"].map(destinations["is_international"])
    flight = catalog.products["kind"].eq("flight_block") & domestic
    if not flight.any():
        raise ValueError("Small preset has no domestic flight products")
    # Split each week's expected passengers into seven equal day shares, then
    # retain only whole years, matching the real monthly-total normalization.
    days = pd.DatetimeIndex(np.repeat(weeks.to_numpy(), 7)) + pd.to_timedelta(
        np.tile(np.arange(7), len(weeks)), unit="D"
    )
    twin = pd.DataFrame(
        {
            "month": days.to_period("M").to_timestamp(),
            "passengers": np.repeat(surface.expected[flight.to_numpy()].sum(axis=0) / 7, 7),
        }
    )
    twin = (
        twin.loc[twin["month"].dt.year.isin([2024, 2025, 2026])]
        .groupby("month", as_index=False)["passengers"]
        .sum()
    )
    real_index, twin_index = monthly_index(totals), monthly_index(twin)
    ratio = real_index / twin_index
    return {
        "correlation": float(np.corrcoef(real_index, twin_index)[0, 1]),
        "mean_absolute_deviation": float(np.abs(real_index - twin_index).mean()),
        "real_index": real_index.tolist(),
        "twin_index": twin_index.tolist(),
        "proposed_monthly_multiplier": ratio.tolist(),
        "proposal": "Introduce a domestic-flight-only month-of-year demand multiplier, applied to surface.expected after destination seasonality/events; use real_index/twin_index (January through December) as the first calibration candidate. Do not change shared hotel/destination profiles. This in-sample descriptive correction would match the aggregate index before new interactions; validate on independent years and matched destinations before adoption.",
        "twin_scope": {
            "preset": "small",
            "seed": config.seed,
            "products": int(flight.sum()),
            "years": [2024, 2025, 2026],
            "demand": "expected pre-capacity units, not realized bookings; weekly mass split uniformly over seven days",
        },
        "real_years": sorted(
            totals.loc[~totals["month"].dt.year.isin([2020, 2021])]
            .groupby(totals["month"].dt.year)
            .filter(lambda g: len(g) == 12)["month"]
            .dt.year.unique()
            .tolist()
        ),
        "caveat": "National scheduled passenger counts versus a selected leisure-heavy route portfolio; association is descriptive, not evidence to force all destination shapes to match national demand.",
    }


def evaluate(
    canonical: Path, output: Path, options: EvaluationOptions = EvaluationOptions()
) -> dict[str, object]:
    """Write scored monthly predictions, ablation metrics and unchanged-twin seasonality diagnostics."""
    panel = pd.read_parquet(canonical / "city_pairs.parquet")
    totals = pd.read_parquet(canonical / "domestic_totals.parquet")
    examples = monthly_examples(panel, pd.read_csv(CALENDAR))
    predictions, report = rolling_evaluate(examples, options)
    report["twin"] = twin_comparison(totals)
    report["quality"] = json.loads((canonical / "quality.json").read_text(encoding="utf-8"))
    metrics = cast(dict[str, dict[str, object]], report["metrics"])
    report["keep_festivals"] = float(str(metrics["lightgbm_festivals"]["wape"])) < float(
        str(metrics["lightgbm"]["wape"])
    )
    report["scoring_scope"] = scoring_scope(
        predictions, panel, cast(list[dict[str, object]], report["origins"])
    )
    report["optional_import"] = (
        "Skipped: weekly pickup, fares, capacity and supplier terms would predominantly be synthetic despite real monthly city-pair totals."
    )
    output.mkdir(parents=True, exist_ok=True)
    predictions.to_parquet(output / "predictions.parquet", index=False)
    (output / "evaluation.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    return report


def scoring_scope(
    predictions: pd.DataFrame, panel: pd.DataFrame, origins: list[dict[str, object]]
) -> dict[str, object]:
    """Measure how many prospective candidates have published targets and their share of real passenger volume."""
    scored = predictions.loc[predictions["model"].eq("lightgbm") & predictions["actual"].notna()]
    target_months = scored["month"].unique()
    all_target_rows = panel.loc[panel["month"].isin(target_months)]
    return {
        "target_months": len(target_months),
        "candidate_rows": sum(int(str(a["candidate_rows"])) for a in origins),
        "scored_rows": len(scored),
        "directional_series": int(scored["series"].nunique()),
        "passenger_share_of_city_pair_reports": float(
            scored["actual"].sum() / all_target_rows["passengers"].sum()
        ),
        "excluded": "Unseen routes, historical label changes and routes absent from a later report are not zero-filled. Score only published target rows for candidates known at the origin; this can understate route-closure error.",
    }


def evaluate_openflights(
    canonical: Path,
    catalog_root: Path,
    output: Path,
    options: EvaluationOptions = EvaluationOptions(),
) -> dict[str, object]:
    """Refit the original and enriched monthly models and write the paired comparison."""
    panel_path = canonical / "city_pairs.parquet"
    panel = pd.read_parquet(panel_path)
    catalog = load_catalog(catalog_root)
    features = dgca_route_features(panel, catalog)
    examples = monthly_examples(panel, pd.read_csv(CALENDAR))
    predictions, report = rolling_evaluate(examples, options, openflights=features)
    scored = predictions.loc[predictions["model"].eq("lightgbm") & predictions["actual"].notna()]
    metrics = cast(dict[str, dict[str, float | None]], report["metrics"])
    baseline_wape = metrics["lightgbm"]["wape"]
    new_wape = metrics["lightgbm_openflights"]["wape"]
    coverage = metrics["lightgbm_openflights"]["coverage_p10_p90"]
    if baseline_wape is None or new_wape is None or coverage is None:
        raise ValueError("OpenFlights selection requires scored passenger volume and coverage")
    report["openflights"] = {
        "catalog_sources": {
            name: source_fingerprint(catalog_root / name) for name in OPENFLIGHTS_SOURCE_FILES
        },
        "dgca_source": {"file": panel_path.name, **source_fingerprint(panel_path)},
        "indian_airports": len(catalog.airports),
        "indian_airports_with_iata": int(catalog.airports["iata"].notna().sum()),
        "domestic_directional_nonstop_pairs": len(catalog.routes),
        "features": OPENFLIGHTS_FEATURES,
        "all_routes": features.match_report(),
        "scored_routes": features.match_report(pd.Index(scored["series"].unique())),
        "cold_start": "Fewer than 12 observed non-COVID months known at the decision, on scored rows.",
        "bias": "Sum of predicted median minus actual passengers divided by total actual passengers.",
        "wape_improvement_percentage_points": (baseline_wape - new_wape) * 100,
        "minimum_wape_improvement_percentage_points": 0.3,
        "coverage_band": [0.76, 0.84],
        "keep_openflights": new_wape <= baseline_wape - 0.003 and 0.76 <= coverage <= 0.84,
    }
    catalog.airports.to_csv(catalog_root / "indian_airports.csv", index=False)
    catalog.routes.to_csv(catalog_root / "domestic_routes.csv", index=False)
    features.frame.to_csv(catalog_root / "dgca_route_features.csv", index=False)
    predictions.to_parquet(catalog_root / "predictions.parquet", index=False)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return report


@app.command()
def main(
    raw: Path = Path("artifacts/public-data/raw/dgca"),
    canonical: Path = Path("artifacts/public-data/canonical/dgca"),
    output: Path = Path("artifacts/public-data/reports/dgca"),
    download_on: str | None = None,
    openflights: bool = False,
) -> None:
    """Prepare/evaluate DGCA, or opt into an OpenFlights comparison using the existing panel."""
    from datetime import date

    from rich.console import Console

    from optivoyage.data.public.dgca import prepare
    from optivoyage.data.public.dgca_sources import download, record_availability

    if openflights:
        if download_on:
            download_openflights(OPENFLIGHTS_ROOT, downloaded_on=date.fromisoformat(download_on))
        result = evaluate_openflights(canonical, OPENFLIGHTS_ROOT, OPENFLIGHTS_REPORT)
        Console().print(result["openflights"])
        return

    if download_on:
        download(raw, downloaded_on=date.fromisoformat(download_on))
        record_availability(raw)
    prepare(raw, canonical)
    result = evaluate(canonical, output)
    Console().print(result["metrics"])


if __name__ == "__main__":
    app()
