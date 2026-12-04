"""Portable build-time planning inputs for the tiny demo, without runtime model loading."""

import argparse
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
from pydantic import BaseModel

from optivoyage import __version__
from optivoyage.data import DatasetStore
from optivoyage.demand.baseline import SeasonalNaiveForecaster
from optivoyage.demand.booking_remaining import has_visible_search_history
from optivoyage.demand.remaining import PickupProfile
from optivoyage.features.modeling import FeatureTable
from optivoyage.optimize.purchase import purchase_distributions
from optivoyage.optimize.reasons import ReasonCode
from optivoyage.pipeline.planning import ModelMetadata, PlanningContext

FRAMES = (
    "items",
    "destinations",
    "products",
    "suppliers",
    "forecast_frame",
    "horizon_features",
    "history_frame",
    "calendar",
)


class SnapshotManifest(BaseModel):
    """Dataset/model identity and lossless scalar state accompanying float64 Parquet frames."""

    engine_version: str
    dataset_hash: str
    model_info: ModelMetadata
    pickup_profiles: dict[str, PickupProfile]
    reasons: tuple[tuple[ReasonCode, ...], ...]
    feature_columns: tuple[str, ...]
    categorical_columns: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class SnapshotContext(PlanningContext):
    """Use precomputed forecast inputs with the unchanged purchasing and scenario algorithms."""

    metadata: ModelMetadata = field(kw_only=True)

    def model_info(self) -> ModelMetadata:
        """Return the original registered forecaster identity without importing its training stack."""
        return self.metadata.copy()


def verify_snapshot(root: Path) -> None:
    """Fail before startup when planning inputs or the baked demo reports are missing."""
    required = [root / "free-backtest.json", root / "planning" / "manifest.json"]
    required += [root / "demo" / "manifest.json", root / "demo" / "frontier.json"]
    required += [root / "planning" / f"{name}.parquet" for name in (*FRAMES, "features")]
    if not all(path.is_file() for path in required):
        raise RuntimeError(
            "Free hosting requires baked planning inputs, explanations, frontier and backtest report; rebuild with OPTIVOYAGE_BAKE_PRESET=tiny and OPTIVOYAGE_PROFILE=free."
        )


def save_snapshot(context: PlanningContext, root: Path) -> None:
    """Persist the tiny planning universe losslessly, excluding models and unused training rows."""
    if context.store.config.name != "tiny":
        raise ValueError("Free hosting snapshots require the tiny preset")
    target = root / "planning"
    target.mkdir(exist_ok=True, parents=True)
    for name in FRAMES:
        getattr(context, name).to_parquet(target / f"{name}.parquet", index=True)
    context.features.frame.iloc[:0].to_parquet(target / "features.parquet", index=True)
    manifest = SnapshotManifest(
        engine_version=__version__,
        dataset_hash=context.store.path.name,
        model_info=context.model_info(),
        pickup_profiles=context.pickup_profiles,
        reasons=context.reasons,
        feature_columns=context.features.feature_columns,
        categorical_columns=context.features.categorical_columns,
    )
    (target / "manifest.json").write_text(manifest.model_dump_json(), encoding="utf-8")


def load_snapshot(store: DatasetStore, root: Path) -> SnapshotContext:
    """Read validated tiny forecast inputs without training, feature construction or tree imports."""
    verify_snapshot(root)
    target = root / "planning"
    manifest = SnapshotManifest.model_validate_json(
        (target / "manifest.json").read_text(encoding="utf-8")
    )
    if manifest.engine_version != __version__ or manifest.dataset_hash != store.path.name:
        raise RuntimeError(
            "Baked planning inputs do not match this engine/dataset; rebuild the image"
        )
    frames = {name: pd.read_parquet(target / f"{name}.parquet") for name in (*FRAMES, "features")}
    return SnapshotContext(
        store=store,
        features=FeatureTable(
            frames["features"], manifest.feature_columns, manifest.categorical_columns
        ),
        # Runtime endpoints never predict new demand from this placeholder; they use the baked forecasts.
        forecaster=SeasonalNaiveForecaster(),
        items=frames["items"],
        distributions=purchase_distributions(frames["items"]),
        destinations=frames["destinations"],
        products=frames["products"],
        suppliers=frames["suppliers"],
        reasons=manifest.reasons,
        forecast_frame=frames["forecast_frame"],
        horizon_features=frames["horizon_features"],
        history_frame=frames["history_frame"],
        calendar=frames["calendar"],
        pickup_profiles=manifest.pickup_profiles,
        searches_available=has_visible_search_history(store),
        metadata=manifest.model_info,
    )


def main() -> None:
    """Bake planning inputs after registering the tiny model and exporting its backtest report."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    store = DatasetStore.open(args.root, "tiny")
    save_snapshot(PlanningContext.build(store, forecaster="lightgbm"), args.root)


if __name__ == "__main__":
    main()
