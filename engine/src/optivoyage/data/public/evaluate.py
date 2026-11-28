"""Report registered forecasts and supported seasonal comparisons on imported public data."""

import json
import logging
from pathlib import Path
from typing import cast

import numpy as np
import pandas as pd
import typer
from rich.console import Console
from rich.table import Table

from optivoyage.backtest import BacktestRequest, run_backtest, supported_seasons
from optivoyage.backtest.models import DEFAULT_DECISION_LEAD_WEEKS, StrategyId
from optivoyage.data.public.sources import source_fingerprint
from optivoyage.data.store import DatasetStore

logger = logging.getLogger(__name__)
app = typer.Typer(help="Evaluate imported public observations without hidden simulation truth.")


def scaled_budget(store: DatasetStore) -> float:
    """Return INR budget: half of four median completed weeks' gross revenue at 25% margin."""
    bookings = store.table("bookings")
    completed = bookings.loc[
        (bookings["stay_week"] + pd.Timedelta(days=6)).le(pd.Timestamp(store.config.as_of))
    ].copy()
    completed["revenue"] = completed["units"] * completed["avg_price"]
    weekly = completed.groupby("stay_week")["revenue"].sum()
    if weekly.empty:
        raise ValueError("Budget scaling requires completed observed booking weeks")
    budget = round(float(weekly.median()) * 4 * 0.75 * 0.50, 2)
    if not np.isfinite(budget) or not 0 < budget <= 1e10:
        raise ValueError("Scaled budget is outside the supported positive INR range")
    return budget


def seasonal_comparison(store: DatasetStore, budget: float) -> dict[str, object]:
    """Run all five strategies on every supported original-date season, or explain no coverage."""
    seasons = supported_seasons(store)
    if not seasons:
        reason = (
            "No completed calendar or prior-year peak window satisfies the dataset's "
            "history, coverage and observation cutoff requirements. Source dates are preserved."
        )
        logger.warning(reason)
        return {
            "status": "unavailable",
            "reason": reason,
            "budget_inr": budget,
            "supported_seasons": [],
            "requested_strategies": [strategy.value for strategy in StrategyId],
            "results": [],
            "summary": [],
        }
    report = run_backtest(
        store, BacktestRequest(budget=budget, seed=store.config.seed, seasons=seasons)
    )
    oracle = {
        row.season.value: row.realized_profit
        for row in report.results
        if row.strategy is StrategyId.ORACLE
    }
    results = [
        {
            **row.to_dict(),
            "share_of_oracle": row.realized_profit / oracle[row.season.value]
            if oracle[row.season.value] > 0
            else None,
        }
        for row in report.results
    ]
    return {
        "status": "completed",
        "supported_seasons": [s.value for s in seasons],
        **report.to_dict(),
        "results": results,
        "budget_inr": budget,
        "season_rule": (
            "Imported calendar events; otherwise one four-week peak per destination/year, "
            "maximizing 52-week-earlier gross bookings; earliest tie; "
            f"decision {DEFAULT_DECISION_LEAD_WEEKS} weeks before the first travel Monday; "
            "completed travel and full prior-year coverage."
        ),
        "max_destination_share": 0.25,
        "max_supplier_share": 0.20,
        "remaining_demand_rule": "Booking-only inputs fit direct post-decision net arrivals with strictly earlier weekly features and reusable inventory; search-supported inputs retain censored pickup reconstruction and cohort retention.",
    }


def evaluate(
    root: Path,
    dataset: str,
    canonical: Path,
    output: Path,
    *,
    train: bool = False,
) -> dict[str, object]:
    """Write forecast ratios, row counts, source provenance and honest seasonal availability.

    With train=True, fit/register the existing seven-quantile LightGBM model and
    six-origin evaluation using the portable Fourier backend and one CPU thread.
    Otherwise consume the bootstrap model's saved evaluation without retraining.
    """
    from optivoyage.demand.registry import load_latest, train_and_save

    store = DatasetStore.open(root, dataset)
    if store.manifest.get("dataset_type") != "imported":
        raise ValueError("Public evaluation requires an imported dataset")
    provenance = json.loads((canonical / "provenance.json").read_text(encoding="utf-8"))
    imported_provenance = cast(dict[str, object], store.manifest["provenance"])
    sources = cast(dict[str, list[dict[str, str]]], imported_provenance["sources"])
    for table, entries in sources.items():
        actual = source_fingerprint(canonical / f"{table}.parquet")["sha256"]
        if len(entries) != 1 or actual != entries[0]["sha256"]:
            raise ValueError(f"Canonical {table} bytes differ from imported provenance")
    # This sidecar is part of dataset provenance; the import manifest remains untouched.
    sidecar = store.path / "public-provenance.json"
    encoded = json.dumps(provenance, indent=2) + "\n"
    if sidecar.exists() and sidecar.read_text(encoding="utf-8") != encoded:
        raise FileExistsError("Imported public provenance differs; use a new dataset name")
    if not sidecar.exists():
        sidecar.write_text(encoded, encoding="utf-8")
    model = load_latest(store)
    if train and model is None:
        model = train_and_save(store, model_options={"backend": "fourier", "n_jobs": 1})
    if model is None:
        raise ValueError("No registered model; run bootstrap --dataset or evaluate with --train")
    forecast = json.loads(
        (store.path / "models" / model.version / "backtest.json").read_text(encoding="utf-8")
    )
    report: dict[str, object] = {
        "dataset": dataset,
        "content_hash": store.manifest["content_hash"],
        "row_counts": store.manifest["row_counts"],
        "provenance": provenance,
        "model_version": model.version,
        "forecast": forecast,
        "forecast_interval_diagnostics": forecast.get("interval_diagnostics"),
        "interval_diagnostics_scope": "Central P10/P50/P90 normalized pinball, width in room-nights, two tail miss rates, horizon, predicted-scale decade and target calendar quarter. Null for older saved reports; retrain in a fresh temporary dataset root to obtain diagnostics.",
        "evaluation_target": "Observable capacity-based reconstructed gross completed room-night demand; not hidden lost-demand truth.",
        "budget_rule": "0.50 * 4 * 0.75 * median gross completed-week observed INR revenue (full sample).",
        "strategy_backtest": seasonal_comparison(store, scaled_budget(store)),
    }
    if output.is_file():
        previous = json.loads(output.read_text(encoding="utf-8"))
        if previous.get("content_hash") == report["content_hash"]:
            report["strategy_backtest_before"] = previous.get(
                "strategy_backtest_before", previous.get("strategy_backtest")
            )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return report


@app.command()
def main(
    root: Path = Path("artifacts/public-data/complete-weeks"),
    dataset: str = "hotels-public",
    canonical: Path = Path("artifacts/public-data/canonical/hotels-complete"),
    output: Path = Path("artifacts/reports/public-hotels.json"),
    train: bool = False,
) -> None:
    """Export registered LightGBM/baseline metrics and every available seasonal strategy result."""
    report = evaluate(root, dataset, canonical, output, train=train)
    forecast = cast(dict[str, object], report["forecast"])
    baselines = cast(dict[str, dict[str, object]], forecast["baselines"])
    table = Table("Model", "WAPE", "P10-P90 coverage", "Rows")
    for name, metrics in (("LightGBM", forecast), *baselines.items()):
        table.add_row(
            name,
            f"{float(str(metrics['wape'])):.2%}",
            f"{float(str(metrics['coverage_p10_p90'])):.2%}",
            str(metrics["rows"]),
        )
    console = Console()
    console.print(table)
    comparison = cast(dict[str, object], report["strategy_backtest"])
    console.print(f"Seasonal comparison: {comparison['status']}")
    console.print(str(output))


if __name__ == "__main__":
    app()
