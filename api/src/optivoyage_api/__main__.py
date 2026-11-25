"""Launch the API with optional first-run artifact preparation."""

import argparse
import logging
import subprocess
import sys

import uvicorn

from optivoyage.config import config_hash, load_preset
from optivoyage.data import DatasetStore, ensure_dataset
from optivoyage.demand.baseline import Forecaster
from optivoyage_api.settings import Settings, get_settings

logger = logging.getLogger(__name__)


def load_latest(store: DatasetStore) -> Forecaster | None:
    """Import tree model loading only for the normal preparation path."""
    from optivoyage.demand.registry import load_latest as load

    return load(store)


def prepare_artifacts(settings: Settings) -> None:
    """Reuse the dataset and model under the configured root without warming planning twice.

    Unbaked images retain first-run CLI preparation; baked images require their original
    preset and valid artifacts so a deployment never unexpectedly starts training.
    """
    if settings.profile == "free":
        if settings.baked_preset != "tiny":
            raise RuntimeError("Free hosting requires a tiny baked image")
        from optivoyage_api.services.snapshot import verify_snapshot

        verify_snapshot(settings.artifacts_dir)
        return
    if settings.dataset is not None:
        if settings.baked_preset:
            raise RuntimeError("Baked preset images cannot select imported datasets")
        settings.open_dataset()
        return
    if settings.baked_preset:
        if settings.preset != settings.baked_preset:
            raise RuntimeError(
                "Preset differs from baked artifacts; rebuild with the desired preset"
            )
        store = DatasetStore.open(settings.artifacts_dir, config_hash(load_preset(settings.preset)))
    else:
        store = ensure_dataset(settings.preset, settings.artifacts_dir)
    if load_latest(store) is not None:
        logger.info("Reusing registered forecaster; skipping bootstrap warm-up")
        return
    if settings.baked_preset:
        raise RuntimeError("Baked forecaster is missing or invalid; rebuild the API image")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "optivoyage",
            "bootstrap",
            "--preset",
            settings.preset,
            "--root",
            str(settings.artifacts_dir),
        ],
        check=True,
    )


def main() -> None:
    """Run one API worker on PORT (default 8000), optionally preparing artifacts first."""
    parser = argparse.ArgumentParser(description="OptiVoyage API")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--bootstrap", action="store_true")
    args = parser.parse_args()
    settings = get_settings()
    if args.bootstrap:
        prepare_artifacts(settings)
    if settings.profile == "free":
        uvicorn.run(
            "optivoyage_api.main:create_app",
            factory=True,
            host=args.host,
            port=settings.port,
            workers=1,
        )
    else:
        uvicorn.run(
            "optivoyage_api.main:create_app", factory=True, host=args.host, port=settings.port
        )


if __name__ == "__main__":
    main()
