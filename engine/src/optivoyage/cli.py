"""Command-line diagnostics for the engine workspace."""

import importlib
import logging
import os
import platform
from importlib.metadata import version as package_version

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
