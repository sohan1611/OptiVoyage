"""Command-line diagnostics for the engine workspace."""

import importlib
import json
import logging
import os
import platform
import subprocess
import sys
from importlib.metadata import version as package_version
from pathlib import Path
from time import perf_counter
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from optivoyage import __version__
from optivoyage.backtest.models import DEFAULT_DECISION_LEAD_WEEKS
from optivoyage.demand.remaining import DEFAULT_LONG_LEAD_PICKUP
from optivoyage.optimize.sale_price import DEFAULT_SALE_PRICE_CALIBRATION

app = typer.Typer(help="OptiVoyage inventory optimization engine.")
logger = logging.getLogger(__name__)


@app.command()
def bootstrap(
    preset: str | None = typer.Option(
        None, help="Dataset preset: tiny, small or full; defaults to small."
    ),
    dataset: str | None = typer.Option(
        None, help="Imported dataset name; mutually exclusive with --preset."
    ),
    root: Annotated[Path, typer.Option()] = Path("artifacts"),
    with_backtest: bool = typer.Option(
        False,
        help="Persist a default seasonal comparison in the API database (requires the API package).",
    ),
) -> None:
    """Ensure data, register a current forecaster and warm planning before starting the API.

    Reuses a valid registered model instead of retraining. --with-backtest seeds
    /backtests/latest in OPTIVOYAGE_DATABASE_URL, defaulting to ROOT/optivoyage.db.
    """
    from optivoyage.data import DatasetStore, ensure_dataset
    from optivoyage.demand.registry import load_latest, train_and_save
    from optivoyage.pipeline.planning import PlanningContext

    console = Console()
    if dataset is not None and preset is not None:
        raise typer.BadParameter("Use only one of --dataset and --preset")
    selected = dataset or preset or "small"
    try:
        store = (
            DatasetStore.open(root, selected)
            if dataset is not None
            else ensure_dataset(selected, root)
        )
    except (FileNotFoundError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    if dataset is not None and store.manifest.get("dataset_type") != "imported":
        raise typer.BadParameter("--dataset must name an imported dataset")
    model = load_latest(store)
    if model is None:
        model = train_and_save(store)
        console.print(f"Registered forecaster: {model.version}")
    else:
        console.print(f"Reusing forecaster: {model.version}")
    context = PlanningContext.build(store, forecaster="lightgbm")
    console.print(f"Planning ready: {len(context.items)} candidates")
    if with_backtest:
        subprocess.run(
            [
                sys.executable,
                "-m",
                "optivoyage_api.services.bootstrap",
                "--dataset" if dataset is not None else "--preset",
                selected,
                "--root",
                str(root),
            ],
            check=True,
        )
        console.print("Default backtest saved to the API database")


@app.command()
def version() -> None:
    """Print the installed engine version."""
    Console().print(__version__)


@app.command()
def doctor() -> None:
    """Show runtime, library versions, and optional dependency import availability."""
    table = Table("Component", "Version / status", title=f"OptiVoyage {__version__}")
    table.add_row("Python", platform.python_version())
    table.add_row("Platform", platform.platform())
    table.add_row("CPU count", str(os.cpu_count()))
    for name in ("numpy", "pandas", "scipy", "lightgbm", "duckdb", "pandera", "shap"):
        table.add_row(name, package_version(name))
    for name in ("prophet", "ortools"):
        try:
            importlib.import_module(name)
        except Exception as exc:
            logger.warning("Optional package %s could not import: %s", name, exc)
            table.add_row(name, "missing")
        else:
            table.add_row(name, "available")
    Console().print(table)


demand_app = typer.Typer(help="Reconstruct demand and validate against twin ground truth.")
app.add_typer(demand_app, name="demand")


@demand_app.command("unconstrain")
def demand_unconstrain(
    preset: str = typer.Option("small"),
    method: str = typer.Option("auto", help="auto, search or em."),
    root: Annotated[Path, typer.Option()] = Path("artifacts"),
) -> None:
    """Print completed-stay demand recovery using a dataset under the selected root."""
    from optivoyage.data import DatasetStore, ensure_dataset
    from optivoyage.demand.evaluation import evaluate_unconstraining

    if method not in {"auto", "search", "em"}:
        raise typer.BadParameter("Choose auto, search or em", param_hint="--method")
    observed = ensure_dataset(preset, root)
    store = DatasetStore.open(root, observed.path.name, allow_hidden=True)
    report = evaluate_unconstraining(store)
    table = Table("Metric", title=f"Demand recovery — {preset} (completed stays)")
    methods = {"search": report.search, "em": report.em}
    selected = [
        name
        for name, value in methods.items()
        if value is not None and (method == "auto" or method == name)
    ]
    results = [methods[name] for name in selected]
    results.append(report.raw_bookings)
    for name in [*selected, "raw bookings"]:
        table.add_column(name)
    for name, attribute in (
        ("Censored recovery", "recovery_ratio"),
        ("Censored WAPE", "wape"),
        ("Censored median APE", "median_absolute_percentage_error"),
        ("Overall WAPE", "overall_wape"),
    ):
        table.add_row(name, *(f"{getattr(result, attribute):.2%}" for result in results))
    console = Console()
    console.print(table)
    console.print(f"Fitted log-price slope: {report.log_price_slope:.4f}")


@app.command()
def catalog(
    preset: str = typer.Option("tiny", help="Simulation preset: tiny, small or full."),
) -> None:
    """Print validated destination, supplier, product and event counts plus the config hash."""
    from optivoyage.config import config_hash, load_preset
    from optivoyage.twin.catalog import build_catalog

    try:
        config = load_preset(preset)
    except ValueError as exc:
        raise typer.BadParameter(str(exc), param_hint="--preset") from exc
    inventory = build_catalog(config)
    table = Table("Metric", "Value", title=f"OptiVoyage catalog — {config.name}")
    for name, count in inventory.summary().items():
        table.add_row(name.replace("_", " ").title(), str(count))
    table.add_row("Config hash", config_hash(config))
    Console().print(table)


forecast_app = typer.Typer(
    help="Train calibrated demand forecasts and audit rolling-origin accuracy."
)
app.add_typer(forecast_app, name="forecast")


def _forecast_run(preset: str, root: Path, backend: str, n_jobs: int) -> None:
    from typing import cast

    from optivoyage.data import DatasetStore, ensure_dataset
    from optivoyage.demand.backtest import run_backtest
    from optivoyage.demand.evaluation import evaluate_forecast
    from optivoyage.demand.lgbm import ForecasterOptions
    from optivoyage.demand.registry import train_and_save
    from optivoyage.demand.seasonality import Backend
    from optivoyage.features.modeling import build_modeling_table

    if backend not in {"auto", "prophet", "fourier"}:
        raise typer.BadParameter("Choose auto, prophet or fourier", param_hint="--backend")
    options: ForecasterOptions = {"backend": cast(Backend, backend), "n_jobs": n_jobs}
    console = Console()
    started = perf_counter()
    store = ensure_dataset(preset, root)
    console.print(f"Dataset ready: {perf_counter() - started:.2f}s")
    features = build_modeling_table(store)
    console.print(f"Features ready: {perf_counter() - started:.2f}s")
    report = run_backtest(store, features, model_options=options)
    console.print(f"Backtest complete: {report.seconds:.2f}s")
    evaluation_store = DatasetStore.open(root, store.path.name, allow_hidden=True)
    report = evaluate_forecast(evaluation_store, report)
    model = train_and_save(store, features, report=report, model_options=options)
    metrics = {
        "LightGBM": report.metrics,
        "Seasonal naive": report.baselines["seasonal_naive"],
        "Moving average": report.baselines["moving_average"],
    }
    summary = Table("Model / segment", "WAPE", "Pinball", "Coverage p10-p90", "Bias")
    for name, value in metrics.items():
        summary.add_row(
            name,
            f"{value.wape:.2%}",
            f"{value.pinball:.4f}",
            f"{value.coverage_p10_p90:.2%}",
            f"{value.bias:.2%}",
        )
        for segment in (*value.by_lead, *value.by_dest_type):
            summary.add_row(
                f"  {name}: {segment.segment}",
                f"{segment.wape:.2%}",
                "",
                f"{segment.coverage_p10_p90:.2%}",
                "",
            )
    console.print(summary)
    calibration = Table("Nominal", *metrics, title="Calibration: P(demand <= quantile)")
    for index, point in enumerate(report.metrics.calibration):
        calibration.add_row(
            f"{point.nominal:.0%}",
            *(f"{m.calibration[index].empirical:.2%}" for m in metrics.values()),
        )
    console.print(calibration)
    console.print(f"Ground-truth WAPE: {report.ground_truth_wape:.2%}")
    console.print(f"Model: {model.version} at {store.path / 'models' / model.version}")
    console.print(
        f"Train: {model.training_seconds:.2f}s; backtest: {report.seconds:.2f}s; "
        f"total: {perf_counter() - started:.2f}s"
    )


@forecast_app.command("train")
def forecast_train(
    preset: str = typer.Option("small"),
    root: Annotated[Path, typer.Option()] = Path("artifacts"),
    backend: str = typer.Option("auto", help="auto, prophet or fourier seasonality."),
    n_jobs: int = typer.Option(-1, help="Training and destination fitting threads."),
) -> None:
    """Train and register seven calibrated quantile models with six-origin backtest evidence."""
    _forecast_run(preset, root, backend, n_jobs)


@forecast_app.command("backtest")
def forecast_backtest(
    preset: str = typer.Option("small"),
    root: Annotated[Path, typer.Option()] = Path("artifacts"),
    backend: str = typer.Option("auto", help="auto, prophet or fourier seasonality."),
    n_jobs: int = typer.Option(-1, help="Training and destination fitting threads."),
) -> None:
    """Print baseline, segment, calibration and ground-truth metrics; save models and PIT rows."""
    _forecast_run(preset, root, backend, n_jobs)


@app.command()
def twin(
    preset: str = typer.Option("tiny", help="Simulation preset: tiny, small or full."),
) -> None:
    """Simulate the Market Twin and display observed fractions, row counts and elapsed seconds."""
    from optivoyage.config import load_preset
    from optivoyage.twin import simulate

    try:
        config = load_preset(preset)
    except ValueError as exc:
        raise typer.BadParameter(str(exc), param_hint="--preset") from exc
    started = perf_counter()
    output = simulate(config)
    elapsed = perf_counter() - started
    table = Table("Metric", "Value", title=f"OptiVoyage Market Twin — {config.name}")
    ratios = {"look_to_book", "sell_out_share", "cancellation_rate", "mean_last_minute_premium"}
    for name, value in output.summary().items():
        table.add_row(
            name.replace("_", " ").title(), f"{value:.2%}" if name in ratios else f"{value:,.0f}"
        )
    table.add_row("Simulation time (s)", f"{elapsed:.3f}")
    Console().print(table)


data_app = typer.Typer(help="Generate, map, validate and import observable datasets.")
features_app = typer.Typer(help="Build observed-only point-in-time modeling features.")
app.add_typer(data_app, name="data")
app.add_typer(features_app, name="features")


@data_app.command("validate")
def data_validate(mapping: Annotated[Path, typer.Option(exists=True, dir_okay=False)]) -> None:
    """Report mapping diagnostics and per-product date coverage; exit 1 on errors."""
    from optivoyage.data.importing import validate_mapping

    report = validate_mapping(mapping)
    console = Console()
    table = Table("Severity", "Table", "Code", "Diagnostic")
    for issue in report.issues:
        table.add_row(issue.severity, issue.table, issue.code, issue.message)
    console.print(table)
    if report.mapping is not None:
        console.print(
            f"Declared history: {report.history_weeks} weeks; bootstrap requires 64; seasons require a full 52-week prior year and 26 weeks before decision."
        )
    coverage = Table(
        "Table",
        "Product",
        "First event",
        "Last event",
        "First stay",
        "Last stay",
        "Completed weeks",
    )
    for row in report.coverage:
        coverage.add_row(
            *(
                str(row.get(key, "none"))
                for key in (
                    "table",
                    "product_id",
                    "event_start",
                    "event_end",
                    "stay_start",
                    "stay_end",
                    "completed_stay_weeks",
                )
            )
        )
    console.print(coverage)
    console.print("Validation passed" if report.valid else "Validation failed")
    if not report.valid:
        raise typer.Exit(1)


@data_app.command("import")
def data_import(
    mapping: Annotated[Path, typer.Option(exists=True, dir_okay=False)],
    name: Annotated[str, typer.Option()],
    root: Annotated[Path, typer.Option()] = Path("artifacts"),
) -> None:
    """Validate and atomically persist a named observable dataset with provenance."""
    from optivoyage.data.importing import import_dataset

    try:
        store = import_dataset(mapping, name, root)
    except (OSError, ValueError) as exc:
        Console().print(str(exc), markup=False)
        raise typer.Exit(1) from exc
    Console().print(f"Dataset: {store.path}\nContent hash: {store.manifest['content_hash']}")


@data_app.command("list")
def data_list(root: Annotated[Path, typer.Option()] = Path("artifacts")) -> None:
    """Show available presets and imported datasets without generating data."""
    from optivoyage.data.importing import list_datasets

    table = Table("Name", "Kind", "Status", "Hash")
    for row in list_datasets(root):
        table.add_row(row["name"], row["kind"], row["status"], row["hash"])
    Console().print(table)


@data_app.command("generate")
def data_generate(
    preset: str = typer.Option("small"),
    root: Annotated[Path, typer.Option()] = Path("artifacts"),
    overwrite: bool = typer.Option(False),
) -> None:
    """Persist a preset dataset atomically, reusing an existing complete dataset."""
    from optivoyage.config import load_preset
    from optivoyage.data import ensure_dataset, write_dataset
    from optivoyage.twin import simulate

    config = load_preset(preset)
    if overwrite:
        started = perf_counter()
        output = simulate(config)
        path = write_dataset(
            output, root, overwrite=True, generation_seconds=perf_counter() - started
        )
    else:
        path = ensure_dataset(config, root).path
    Console().print(f"Dataset: {path}")


@data_app.command("info")
def data_info(
    preset: str = typer.Option("small"),
    root: Annotated[Path, typer.Option()] = Path("artifacts"),
) -> None:
    """Display stored manifest metadata and row counts without generating data."""
    from optivoyage.data import DatasetStore

    store = DatasetStore.open(root, preset)
    table = Table("Metric", "Value", title="Dataset manifest")
    for key, value in store.manifest.items():
        if key == "row_counts" and isinstance(value, dict):
            for group, counts in value.items():
                for name, count in counts.items():
                    table.add_row(f"{group}.{name}", str(count))
        elif key != "config":
            table.add_row(key, str(value))
    Console().print(table)


@features_app.command("build")
def features_build(
    preset: str = typer.Option("small"),
    root: Annotated[Path, typer.Option()] = Path("artifacts"),
) -> None:
    """Persist modeling features and report rows, train/predict split and elapsed seconds."""
    from optivoyage.data import ensure_dataset
    from optivoyage.features import build_modeling_table, write_features

    store = ensure_dataset(preset, root)
    started = perf_counter()
    features = build_modeling_table(store)
    write_features(features, store.path)
    train = int(features.frame["is_train"].sum())
    table = Table("Metric", "Value", title="Modeling features")
    for key, value in {
        "Rows": len(features.frame),
        "Features": len(features.feature_columns),
        "Train": train,
        "Predict": len(features.frame) - train,
        "Seconds": f"{perf_counter() - started:.3f}",
    }.items():
        table.add_row(key, str(value))
    Console().print(table)


backtest_app = typer.Typer(help="Compare buying strategies on simulated past seasons.")
app.add_typer(backtest_app, name="backtest")


@backtest_app.command("strategies")
def backtest_strategies(
    preset: str | None = typer.Option(None, help="Simulation preset; defaults to small."),
    dataset: str | None = typer.Option(
        None, help="Imported dataset name; exclusive with --preset."
    ),
    season: Annotated[
        list[str] | None,
        typer.Option(
            "--season", help="Repeat NAME:START:END with inclusive ISO Monday travel dates."
        ),
    ] = None,
    root: Annotated[Path, typer.Option()] = Path("artifacts"),
    budget: float = typer.Option(50_000_000, help="Maximum spend per strategy and season, INR."),
    risk_aversion: float = typer.Option(0.5),
    seed: int = typer.Option(7),
    decision_lead_weeks: int = typer.Option(
        DEFAULT_DECISION_LEAD_WEEKS,
        min=1,
        help="Weeks before the first travel Monday to make the decision.",
    ),
    sale_price_calibration: bool = typer.Option(
        DEFAULT_SALE_PRICE_CALIBRATION,
        "--sale-price-calibration/--no-sale-price-calibration",
        help="Learn the expected retail price from completed stays.",
    ),
    long_lead_pickup: bool = typer.Option(
        DEFAULT_LONG_LEAD_PICKUP,
        "--long-lead-pickup/--no-long-lead-pickup",
        help="Use the historical pickup blend at decision leads of 12 to 15 weeks.",
    ),
    output: Annotated[Path | None, typer.Option(help="Optional JSON report path.")] = None,
) -> None:
    """Run every supported season with point-in-time refits and print realized results."""
    from optivoyage.backtest import BacktestRequest, run_backtest, supported_seasons
    from optivoyage.backtest.models import StrategyId
    from optivoyage.backtest.seasons import parse_season
    from optivoyage.data import DatasetStore, ensure_dataset

    console = Console()
    if preset is not None and dataset is not None:
        raise typer.BadParameter("Use only one of --dataset and --preset")
    try:
        store = (
            DatasetStore.open(root, dataset) if dataset else ensure_dataset(preset or "small", root)
        )
        if dataset and store.manifest.get("dataset_type") != "imported":
            raise ValueError("--dataset must name an imported dataset")
        seasons = (
            tuple(parse_season(value) for value in season)
            if season
            else supported_seasons(store, decision_lead_weeks=decision_lead_weeks)
        )
    except (OSError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    if not seasons:
        raise typer.BadParameter(
            "This dataset has no completed season with a full prior year", param_hint="--season"
        )
    started = perf_counter()
    report = run_backtest(
        store,
        BacktestRequest(
            budget=budget,
            seed=seed,
            seasons=seasons,
            risk_aversion=risk_aversion,
            decision_lead_weeks=decision_lead_weeks,
            sale_price_calibration=sale_price_calibration,
            long_lead_pickup=long_lead_pickup,
        ),
        progress=lambda value, message: console.print(f"[dim]{value:5.0%} {message}[/dim]"),
    )
    oracle = {
        row.season.value: row.realized_profit
        for row in report.results
        if row.strategy is StrategyId.ORACLE
    }
    results = Table(
        "Season", "Strategy", "Spend (INR)", "Profit (INR)", "ROI", "Sell-through", "% oracle"
    )
    for row in report.results:
        results.add_row(
            row.season.value,
            row.strategy.value,
            f"{row.spend:,.0f}",
            f"{row.realized_profit:,.0f}",
            f"{row.realized_roi:.1%}" if row.realized_roi is not None else "-",
            f"{row.sell_through:.1%}",
            f"{row.realized_profit / oracle[row.season.value]:.1%}"
            if oracle[row.season.value] > 0
            else "n/a",
        )
    console.print(results)
    summary = Table("Strategy", "Total profit (INR)", "Mean ROI", "Worst season", "Share of oracle")
    for item in report.summary:
        summary.add_row(
            item.strategy.value,
            f"{item.total_realized_profit:,.0f}",
            f"{item.mean_roi:.1%}" if item.mean_roi is not None else "-",
            f"{item.worst_season_profit:,.0f}",
            f"{item.share_of_oracle:.1%}",
        )
    console.print(summary)
    console.print(
        f"Seasons: {', '.join(s.value for s in seasons)}; {perf_counter() - started:.1f}s"
    )
    if output is not None:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps(report.to_dict(), indent=2, allow_nan=False) + "\n", encoding="utf-8"
        )
