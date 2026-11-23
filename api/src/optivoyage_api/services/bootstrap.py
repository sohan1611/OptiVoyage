"""Persist a default seasonal comparison for a prepared dataset."""

import argparse
from pathlib import Path

from optivoyage.backtest import run_backtest
from optivoyage.data import ensure_dataset
from optivoyage_api.db.session import open_database
from optivoyage_api.schemas.m4 import BacktestReport, BacktestRequest
from optivoyage_api.services.backtests import BacktestStore, effective_request
from optivoyage_api.settings import Settings


def main() -> None:
    """Write a default report into the configured API database, defaulting beneath --root."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preset", default="small")
    parser.add_argument("--root", type=Path, default=Path("artifacts"))
    args = parser.parse_args()
    settings = Settings(artifacts_dir=args.root, preset=args.preset)
    database_url = settings.database_url
    if database_url == Settings.model_fields["database_url"].default:
        database_url = f"sqlite:///{args.root / 'optivoyage.db'}"
    store = ensure_dataset(settings.preset, settings.artifacts_dir)
    request = effective_request(BacktestRequest(budget=50_000_000, seed=settings.seed), store)
    report = BacktestReport.model_validate(run_backtest(store, request).to_dict())
    database = open_database(database_url)
    try:
        BacktestStore(database).put(report)
    finally:
        database.dispose()


if __name__ == "__main__":
    main()
