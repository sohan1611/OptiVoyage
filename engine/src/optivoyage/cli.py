"""Command-line diagnostics for the engine workspace."""

import importlib
import logging
import os
import platform
from importlib.metadata import version as package_version
from pathlib import Path
from time import perf_counter
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from optivoyage import __version__

app = typer.Typer(help="OptiVoyage inventory optimization engine.")
logger = logging.getLogger(__name__)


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
) -> None:
    """Print completed-stay demand recovery; generated datasets use temporary storage."""
    from tempfile import TemporaryDirectory

    from optivoyage.data import DatasetStore, ensure_dataset
    from optivoyage.demand.evaluation import evaluate_unconstraining

    if method not in {"auto", "search", "em"}:
        raise typer.BadParameter("Choose auto, search or em", param_hint="--method")
    with TemporaryDirectory(prefix="ov-unconstrain-") as directory:
        root = Path(directory)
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


data_app = typer.Typer(help="Generate and inspect persisted Market Twin datasets.")
features_app = typer.Typer(help="Build observed-only point-in-time modeling features.")
app.add_typer(data_app, name="data")
app.add_typer(features_app, name="features")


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
