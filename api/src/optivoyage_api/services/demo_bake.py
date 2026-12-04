"""Build evaluated metrics, local explanations and the default tiny budget-risk frontier."""

import argparse
import logging
from pathlib import Path
from time import perf_counter
from typing import cast

import pandas as pd

from optivoyage import __version__
from optivoyage.data import DatasetStore
from optivoyage.pipeline.planning import PlanningContext
from optivoyage_api.schemas.analytics import FrontierRequest
from optivoyage_api.schemas.intelligence import ItemForecast
from optivoyage_api.services.baked import BakedItem, BakedManifest, item_filename
from optivoyage_api.services.frontiers import compute_frontier
from optivoyage_api.services.snapshot import save_snapshot

logger = logging.getLogger(__name__)
DEFAULT_FRONTIER = FrontierRequest(budget=50_000_000)


def evaluate_bundle(store: DatasetStore) -> None:
    """Enrich the existing registered trees with explicit hidden evaluation, only during baking."""
    from optivoyage.demand.backtest import run_backtest
    from optivoyage.demand.evaluation import evaluate_forecast
    from optivoyage.demand.lgbm import ForecasterOptions
    from optivoyage.demand.registry import load_latest, save_model

    model = load_latest(store)
    if model is None:
        raise RuntimeError("Register the tiny LightGBM model before baking demo responses")
    report = evaluate_forecast(
        DatasetStore.open(store.path.parent.parent, store.path.name, allow_hidden=True),
        run_backtest(store, model_options=cast(ForecasterOptions, model.hyperparameters)),
    )
    save_model(store, model, report)


def save_demo(context: PlanningContext, root: Path, *, seed: int = 7) -> BakedManifest:
    """Bake normal API responses for every product/week and the console's unfiltered INR default."""
    if context.store.config.name != "tiny":
        raise ValueError("Free demo responses require the tiny preset")
    started = perf_counter()
    target = root / "demo"
    (target / "items").mkdir(parents=True, exist_ok=True)
    explanations = 0
    products = 0
    for product_id, frame in context.forecast_frame.groupby("product_id", sort=True):
        forecasts = [
            ItemForecast.model_validate(
                context.item_forecast(str(product_id), pd.Timestamp(week).date())
            )
            for week in sorted(frame["stay_week"].unique())
        ]
        if any(not forecast.drivers for forecast in forecasts):
            raise RuntimeError(
                "Bake explanations with the registered LightGBM model, not a baseline"
            )
        item = BakedItem(
            forecast=forecasts[0].model_dump(
                mode="json",
                exclude={
                    "as_of",
                    "series",
                    "pickup_curve",
                    "drivers",
                    "driver_availability",
                    "model",
                },
            ),
            drivers={forecast.driver_week: forecast.drivers for forecast in forecasts},
        )
        (target / "items" / item_filename(str(product_id))).write_text(
            item.model_dump_json(), encoding="utf-8"
        )
        products += 1
        explanations += len(forecasts)
        # The build may have many product/week payloads; keep only the shared tree explainer.
        context._read_cache.clear()
    logger.info("Forecast explanations baked in %.2f seconds", perf_counter() - started)
    started = perf_counter()
    bundle = compute_frontier(context, DEFAULT_FRONTIER, seed, lambda value, message: None)
    logger.info("Default frontier baked in %.2f seconds", perf_counter() - started)
    (target / "frontier.json").write_text(
        bundle.model_dump_json(
            exclude={
                "plans": {
                    "__all__": {
                        "status_as_of": True,
                        "lines": {"__all__": {"deadline_status", "order_deadline"}},
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    manifest = BakedManifest(
        engine_version=__version__,
        dataset_hash=context.store.path.name,
        model_info=context.model_info(),
        seed=seed,
        frontier_request=DEFAULT_FRONTIER,
        products=products,
        explanations=explanations,
    )
    (target / "manifest.json").write_text(manifest.model_dump_json(), encoding="utf-8")
    return manifest


def main() -> None:
    """Prepare the evaluated model, snapshot and disk-backed demo payloads after bootstrap."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    started = perf_counter()
    store = DatasetStore.open(args.root, "tiny")
    evaluate_bundle(store)
    logger.info("Registered model evaluated in %.2f seconds", perf_counter() - started)
    context = PlanningContext.build(store, forecaster="lightgbm")
    # Fail the build if the registered bundle still cannot serve evaluated metrics.
    context.model_metrics()
    save_snapshot(context, args.root)
    manifest = save_demo(context, args.root)
    size = sum(path.stat().st_size for path in (args.root / "demo").rglob("*") if path.is_file())
    logger.info(
        "Demo bake complete: %s products, %s explanations, %s frontier points, %.3f MiB, %.2f seconds",
        manifest.products,
        manifest.explanations,
        len(DEFAULT_FRONTIER.risk_aversions),
        size / 1048576,
        perf_counter() - started,
    )


if __name__ == "__main__":
    main()
