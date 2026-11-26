"""Atomic Parquet datasets with an explicit boundary around hidden simulation facts."""

import json
import re
import shutil
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from typing import TYPE_CHECKING, Self

import pandas as pd

from optivoyage import __version__
from optivoyage.config import SimulationConfig, config_hash, dataset_config, load_preset
from optivoyage.contracts import validate as validate_table
from optivoyage.twin.catalog import Catalog
from optivoyage.twin.simulator import EVENT_WEEKS, TwinOutput, simulate

if TYPE_CHECKING:
    import duckdb

CATALOG_TABLES = ("destinations", "suppliers", "products", "calendar_events")
HIDDEN_TABLES = {"ground_truth_demand", "shocks", "availability", "product_params"} | {
    f"future_{name}" for name in EVENT_WEEKS
}


class HiddenDataError(PermissionError):
    """Hidden data requires an explicit evaluation-only opt-in."""


def _complete(path: Path) -> bool:
    if not (path / "manifest.json").is_file():
        return False
    manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    counts = manifest.get("row_counts", {})
    required = {
        "catalog": set(CATALOG_TABLES),
        "observed": set(EVENT_WEEKS),
    }
    if manifest.get("dataset_type") != "imported":
        required["hidden"] = HIDDEN_TABLES
    return all(
        set(counts.get(group, {})) == names
        and all((path / group / f"{name}.parquet").is_file() for name in names)
        for group, names in required.items()
    )


def write_dataset(
    output: TwinOutput,
    root: Path = Path("artifacts"),
    *,
    overwrite: bool = False,
    generation_seconds: float | None = None,
) -> Path:
    """Persist one twin in datasets/hash; reuse complete outputs unless overwrite is requested.

    A sibling staging directory is renamed only after all tables and the manifest exist.
    Generation seconds may be supplied by the simulator caller; standalone writes record
    null because TwinOutput does not carry simulation timing.
    """
    key = config_hash(output.config)
    parent = root / "datasets"
    parent.mkdir(parents=True, exist_ok=True)
    target = parent / key
    if not overwrite and _complete(target):
        return target
    stage = Path(tempfile.mkdtemp(prefix=f".{key}-", dir=parent))
    backup: Path | None = None
    try:
        groups = {
            "catalog": {name: getattr(output.catalog, name) for name in CATALOG_TABLES},
            "observed": output.observed,
            "hidden": output.hidden,
        }
        counts: dict[str, dict[str, int]] = {}
        for group, tables in groups.items():
            (stage / group).mkdir()
            counts[group] = {}
            for name, frame in tables.items():
                if not re.fullmatch(r"[a-z_]+", name):
                    raise ValueError(f"Invalid dataset table name: {name!r}")
                frame.to_parquet(stage / group / f"{name}.parquet", index=False)
                counts[group][name] = len(frame)
        config = output.config
        manifest = {
            "preset": config.name,
            "config": dataset_config(config),
            "config_hash": key,
            "seed": config.seed,
            "as_of": config.as_of.isoformat(),
            "history_start": config.history_start.isoformat(),
            "horizon_end": config.horizon_end.isoformat(),
            "engine_version": __version__,
            "generated_at": datetime.now(UTC).isoformat(),
            "row_counts": counts,
            "generation_seconds": generation_seconds,
        }
        (stage / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        if not _complete(stage):
            raise ValueError("TwinOutput is missing required dataset tables")
        if target.exists():
            backup = Path(tempfile.mkdtemp(prefix=f".{key}-old-", dir=parent))
            backup.rmdir()
            target.rename(backup)
        try:
            stage.rename(target)
        except OSError:
            if backup is not None:
                backup.rename(target)
            elif not overwrite and _complete(target):
                return target  # Another writer published the same complete dataset.
            raise
        if backup is not None:
            shutil.rmtree(backup)
    finally:
        if stage.exists():
            shutil.rmtree(stage)
    return target


@dataclass(frozen=True, slots=True)
class DatasetStore:
    """A dataset directory; hidden access is disabled by default, including SQL views."""

    path: Path
    manifest: dict[str, object]
    config: SimulationConfig
    allow_hidden: bool = False
    validate: bool = True

    @classmethod
    def open(
        cls, root: Path, key: str, *, allow_hidden: bool = False, validate: bool = True
    ) -> Self:
        """Open a complete dataset below root/datasets by preset, hash or imported name."""
        if not re.fullmatch(r"[a-z0-9]+(?:[-_][a-z0-9]+)*", key):
            raise ValueError("Dataset must be a name containing lowercase letters, digits, - or _")
        resolved = config_hash(load_preset(key)) if key in {"tiny", "small", "full"} else key
        path = root / "datasets" / resolved
        if not _complete(path):
            raise FileNotFoundError(f"Dataset {resolved} is missing or incomplete at {path}")
        manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
        config = SimulationConfig.model_validate(manifest["config"])
        imported = manifest.get("dataset_type") == "imported"
        if imported and (
            manifest.get("name") != resolved or manifest["config_hash"] != config_hash(config)
        ):
            raise ValueError(f"Imported dataset manifest does not match directory {resolved}")
        if not imported and (
            config_hash(config) != resolved or manifest["config_hash"] != resolved
        ):
            raise ValueError(f"Dataset manifest config hash does not match directory {resolved}")
        return cls(path, manifest, config, allow_hidden, validate)

    def _read(self, group: str, name: str) -> pd.DataFrame:
        frame = pd.read_parquet(self.path / group / f"{name}.parquet")
        return validate_table(name, frame) if self.validate else frame

    def table(self, name: str) -> pd.DataFrame:
        """Read a contract-validated public dimension or observed fact table."""
        if name in HIDDEN_TABLES or name.startswith("hidden."):
            raise HiddenDataError("Hidden tables require store.hidden(name) and allow_hidden=True")
        if name in CATALOG_TABLES:
            return self._read("catalog", name)
        if name in EVENT_WEEKS:
            return self._read("observed", name)
        raise ValueError(f"Unknown public table {name!r}")

    def hidden(self, name: str) -> pd.DataFrame:
        """Read a hidden evaluation table only after explicit allow_hidden=True opt-in."""
        if not self.allow_hidden:
            raise HiddenDataError("Open with allow_hidden=True for evaluation-only hidden data")
        if name not in HIDDEN_TABLES:
            raise ValueError(f"Unknown hidden table {name!r}")
        if self.manifest.get("dataset_type") == "imported":
            raise HiddenDataError(
                "Imported datasets have no hidden simulation facts; live market simulation is synthetic-only"
            )
        return self._read("hidden", name)

    def catalog(self) -> Catalog:
        """Return the four public dimension tables as a validated Catalog."""
        return Catalog(config=self.config, **{name: self.table(name) for name in CATALOG_TABLES})

    def duckdb(self) -> "duckdb.DuckDBPyConnection":
        """Return an in-memory SQL connection with namespaced, file-backed Parquet views.

        Hidden views are registered only with explicit opt-in. This is an accidental
        leakage guard, not a security sandbox against arbitrary user-authored SQL.
        """
        import duckdb

        connection = duckdb.connect(":memory:")
        groups = {"catalog": CATALOG_TABLES, "observed": tuple(EVENT_WEEKS)}
        if self.allow_hidden and self.manifest.get("dataset_type") != "imported":
            groups["hidden"] = tuple(sorted(HIDDEN_TABLES))
        try:
            for group, names in groups.items():
                connection.execute(f'CREATE SCHEMA "{group}"')
                for name in names:
                    if self.validate:
                        self._read(group, name)
                    source = str(self.path / group / f"{name}.parquet").replace("'", "''")
                    connection.execute(
                        f'CREATE VIEW "{group}"."{name}" AS SELECT * FROM read_parquet(\'{source}\')'
                    )
        except Exception:
            connection.close()
            raise
        return connection


def ensure_dataset(
    preset_or_config: str | SimulationConfig, root: Path = Path("artifacts")
) -> DatasetStore:
    """Reuse a complete preset/config dataset, otherwise simulate and atomically persist it."""
    config = (
        load_preset(preset_or_config) if isinstance(preset_or_config, str) else preset_or_config
    )
    key = config_hash(config)
    if not _complete(root / "datasets" / key):
        started = perf_counter()
        output = simulate(config)
        write_dataset(output, root, generation_seconds=perf_counter() - started)
    return DatasetStore.open(root, key)
