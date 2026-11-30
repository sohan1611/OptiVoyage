"""Persist a default seasonal comparison for a prepared dataset."""

import argparse
from pathlib import Path

from optivoyage.backtest.models import BacktestReport as EngineReport
from optivoyage.backtest.models import BacktestRequest as EngineRequest
from optivoyage.data import DatasetStore, ensure_dataset
from optivoyage.demand.baseline import Forecaster
from optivoyage_api.db.session import open_database
from optivoyage_api.schemas.m4 import BacktestReport, BacktestRequest
from optivoyage_api.services.backtests import BacktestStore, effective_request
from optivoyage_api.settings import Settings


def run_backtest(store: DatasetStore, request: EngineRequest) -> EngineReport:
    """Import the historical evaluation runner only for explicit report preparation."""
    from optivoyage.backtest.runner import run_backtest as run

    return run(store, request)


def load_latest(store: DatasetStore) -> Forecaster | None:
    """Load tree dependencies only when validating an imported model bundle."""
    from optivoyage.demand.registry import load_latest as load

    return load(store)


def open_selected_dataset(settings: Settings) -> DatasetStore:
    """Resolve a preset or imported store; never generate imported data or train models."""
    if settings.profile == "free":
        return DatasetStore.open(settings.artifacts_dir, "tiny")
    if settings.dataset is None:
        return ensure_dataset(settings.preset, settings.artifacts_dir)
    try:
        store = DatasetStore.open(settings.artifacts_dir, settings.dataset)
    except (FileNotFoundError, ValueError) as exc:
        raise RuntimeError(
            f"Imported dataset {settings.dataset!r} is missing or incomplete; run optivoyage data import first"
        ) from exc
    if store.manifest.get("dataset_type") != "imported":
        raise RuntimeError("OPTIVOYAGE_DATASET must select an imported dataset")
    if settings.forecaster != "baseline" and load_latest(store) is None:
        raise RuntimeError(
            f"No registered forecaster for {settings.dataset!r}; run optivoyage bootstrap --dataset {settings.dataset}"
        )
    return store


def main() -> None:
    """Write a default report into the configured API database, defaulting beneath --root."""
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--preset")
    selection.add_argument("--dataset")
    parser.add_argument("--root", type=Path, default=Path("artifacts"))
    parser.add_argument("--report-path", type=Path)
    args = parser.parse_args()
    settings = (
        Settings(artifacts_dir=args.root, dataset=args.dataset)
        if args.dataset is not None
        else Settings(artifacts_dir=args.root, preset=args.preset or "small")
    )
    database_url = settings.database_url
    if database_url == Settings.model_fields["database_url"].default:
        database_url = f"sqlite:///{args.root / 'optivoyage.db'}"
    store = settings.open_dataset()
    request = effective_request(
        BacktestRequest(budget=50_000_000, seed=settings.seed),
        store,
        sale_price_calibration=settings.sale_price_calibration,
    )
    report = BacktestReport.model_validate(run_backtest(store, request).to_dict())
    if args.report_path is not None:
        args.report_path.write_text(report.model_dump_json(), encoding="utf-8")
    database = open_database(database_url)
    try:
        BacktestStore(database).put(report, shared=True)
    finally:
        database.dispose()


if __name__ == "__main__":
    main()
