"""Mapped observable datasets, contract diagnostics and atomic named publication."""

import hashlib
import json
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from glob import glob
from io import BytesIO
from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd
import pandera.errors
import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from optivoyage import __version__
from optivoyage.config import SimulationConfig, config_hash, load_preset
from optivoyage.contracts import CONTRACTS, check_references
from optivoyage.data.store import CATALOG_TABLES, DatasetStore
from optivoyage.domain.time import week_start
from optivoyage.twin.simulator import EVENT_WEEKS

PUBLIC_TABLES = (*CATALOG_TABLES, *EVENT_WEEKS)
REQUIRED_TABLES = {
    "destinations",
    "suppliers",
    "products",
    "bookings",
    "rate_quotes",
    "allotment_offers",
}
type Scalar = str | int | float | bool | None


class TableMapping(BaseModel):
    """One CSV/Parquet glob, transformed in rename/fill/map/date/scale order."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    source: str
    rename: dict[str, str] = Field(default_factory=dict)
    constants: dict[str, Scalar] = Field(default_factory=dict)
    date_formats: dict[str, str] = Field(default_factory=dict)
    scale: dict[str, float] = Field(default_factory=dict)
    value_maps: dict[str, dict[str, Scalar]] = Field(default_factory=dict)


class ImportMapping(BaseModel):
    """Explicit dataset clock and reproducible mappings; no simulation is performed."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    version: Literal[1] = 1
    as_of: date
    history_start: date
    horizon_end: date
    seed: int = Field(default=7, ge=0)
    max_lead_weeks: int = Field(default=26, ge=1)
    tables: dict[str, TableMapping]

    @model_validator(mode="after")
    def chronology(self) -> "ImportMapping":
        """Require an explicit past, observation cutoff and future planning horizon."""
        if not self.history_start < self.as_of < self.horizon_end:
            raise ValueError("Dates must satisfy history_start < as_of < horizon_end")
        unknown = self.tables.keys() - set(PUBLIC_TABLES)
        if unknown:
            raise ValueError(
                f"Unknown public tables: {sorted(unknown)}; hidden tables are not imported"
            )
        return self


@dataclass(frozen=True, slots=True)
class Issue:
    """A stable diagnostic category, table and actionable message."""

    severity: Literal["error", "warning"]
    table: str
    code: str
    message: str
    rows: tuple[int, ...] = ()
    """Up to five example data rows, numbered from 1 across the table's sources in file order."""


ROW_SAMPLES = 5


def _rows(mask: "pd.Series[bool]") -> tuple[int, ...]:
    """Return the first sample rows of a boolean mask over a source-ordered frame."""
    return tuple(int(index) + 1 for index in mask[mask.fillna(False)].index[:ROW_SAMPLES])


@dataclass(slots=True)
class ValidationReport:
    """Diagnostics, per-product coverage and validated frames ready for publication."""

    mapping: ImportMapping | None = None
    issues: list[Issue] = field(default_factory=list)
    tables: dict[str, pd.DataFrame] = field(default_factory=dict, repr=False)
    coverage: list[dict[str, object]] = field(default_factory=list)
    history_weeks: int = 0
    sources: dict[str, list[dict[str, str]]] = field(default_factory=dict)

    @property
    def valid(self) -> bool:
        """Return true when warnings are the only diagnostics."""
        return not any(issue.severity == "error" for issue in self.issues)

    def add(
        self,
        table: str,
        code: str,
        message: str,
        *,
        warning: bool = False,
        rows: tuple[int, ...] = (),
    ) -> None:
        """Append an error or nonblocking warning; rows are positions, never source values."""
        self.issues.append(Issue("warning" if warning else "error", table, code, message, rows))


def validate_name(name: str) -> str:
    """Validate a non-reserved dataset slug suitable for one directory component."""
    if (
        not re.fullmatch(r"[a-z0-9]+(?:[-_][a-z0-9]+)*", name)
        or name in {"tiny", "small", "full"}
        or re.fullmatch(r"[0-9a-f]{12}", name)
    ):
        raise ValueError(
            "Choose a lowercase dataset name using letters, digits, - or _; presets and 12-digit hashes are reserved"
        )
    return name


def _empty(name: str) -> pd.DataFrame:
    schema = CONTRACTS[name].to_schema()
    return CONTRACTS[name].validate(pd.DataFrame({c: [] for c in schema.columns}))


def _read_sources(base: Path, spec: TableMapping) -> tuple[pd.DataFrame, list[dict[str, str]]]:
    pattern = str(base / spec.source)
    paths = sorted(Path(p) for p in glob(pattern) if Path(p).is_file())
    if not paths:
        raise ValueError("Source file/glob matched no files")
    frames: list[pd.DataFrame] = []
    provenance: list[dict[str, str]] = []
    for path in paths:
        # Parse exactly the bytes fingerprinted below, even if a source changes during import.
        payload = path.read_bytes()
        if path.suffix.lower() == ".csv":
            frame = pd.read_csv(BytesIO(payload), dtype=str, keep_default_na=False, na_values=[""])
        elif path.suffix.lower() == ".parquet":
            frame = pd.read_parquet(BytesIO(payload))
        else:
            raise ValueError("Sources must be CSV or Parquet files")
        frames.append(frame)
        provenance.append(
            {
                "file": str(path.resolve()),
                "sha256": hashlib.sha256(payload).hexdigest(),
                "rows": str(len(frame)),
            }
        )
    return pd.concat(frames, ignore_index=True), provenance


def _transform(
    name: str, frame: pd.DataFrame, spec: TableMapping, report: ValidationReport
) -> pd.DataFrame:
    schema = CONTRACTS[name].to_schema()
    expected = set(schema.columns)
    configured = (
        set(spec.constants)
        | set(spec.date_formats)
        | set(spec.scale)
        | set(spec.value_maps)
        | set(spec.rename.values())
    )
    if configured - expected:
        report.add(name, "mapping", f"Unknown canonical columns: {sorted(configured - expected)}")
    for column in spec.date_formats:
        if column in schema.columns and not str(schema.columns[column].dtype).startswith(
            "datetime64"
        ):
            report.add(name, "mapping", f"{column}: date_formats requires a date column")
    for column in spec.scale:
        if column in schema.columns and str(schema.columns[column].dtype).lower() not in {
            "int64",
            "float64",
        }:
            report.add(name, "mapping", f"{column}: scale requires a numeric column")
    missing_sources = spec.rename.keys() - set(frame.columns)
    if missing_sources:
        report.add(name, "missing_columns", f"Rename sources missing: {sorted(missing_sources)}")
    frame = frame.rename(columns=spec.rename)
    if frame.columns.duplicated().any():
        report.add(name, "duplicate_columns", "Renames produce duplicate canonical columns")
        return frame
    for column, value in spec.constants.items():
        if column not in frame:
            frame[column] = value
        elif value is not None:
            frame[column] = frame[column].fillna(value)
    missing = expected - set(frame.columns)
    if missing:
        report.add(name, "missing_columns", f"Missing columns: {sorted(missing)}")
    extra = set(frame.columns) - expected
    if extra:
        report.add(name, "extra_columns", f"Ignoring extra columns: {sorted(extra)}", warning=True)
        frame = frame.drop(columns=sorted(extra))
    for column, mapping in spec.value_maps.items():
        if column in frame:
            frame[column] = frame[column].map(
                lambda value, m=mapping: m.get(str(value), value) if pd.notna(value) else value
            )
    for column, contract in schema.columns.items():
        if column not in frame:
            continue
        values = frame[column]
        dtype = str(contract.dtype)
        if dtype.startswith("datetime64"):
            try:
                converted = pd.to_datetime(
                    values, format=spec.date_formats.get(column, "ISO8601"), errors="coerce"
                ).astype("datetime64[ns]")
            except (ValueError, TypeError):
                report.add(
                    name,
                    "type_errors",
                    f"{column}: dates must be timezone-naive and match the date format",
                )
                frame[column] = pd.Series(pd.NaT, index=frame.index, dtype="datetime64[ns]")
                continue
            invalid = values.notna() & converted.isna()
            frame[column] = converted
        elif dtype.lower() in {"int64", "float64"}:
            converted = pd.to_numeric(values, errors="coerce")
            scale = spec.scale.get(column, 1.0)
            if not np.isfinite(scale) or scale <= 0:
                report.add(name, "mapping", f"{column}: scale must be positive and finite")
                scale = 1.0
            if scale != 1.0:
                converted = converted * scale
            invalid = values.notna() & (converted.isna() | ~np.isfinite(converted))
            if dtype.lower() == "int64":
                invalid |= converted.notna() & (
                    (converted % 1 != 0) | (converted >= 2**63) | (converted < -(2**63))
                )
            frame[column] = converted
            if (converted < 0).any() and (
                column
                in {
                    "units",
                    "searches",
                    "sold_out_searches",
                    "capacity",
                    "lot_size",
                    "min_units",
                    "block_size",
                    "available_units",
                    "release_days",
                    "base_rate",
                    "avg_price",
                    "unit_cost",
                    "market_rate",
                    "inr_per_unit",
                    "index",
                }
            ):
                report.add(
                    name,
                    "negative_values",
                    f"{column}: negative quantities/prices are forbidden",
                    rows=_rows(converted < 0),
                )
        elif dtype == "bool":
            converted = (
                values.astype("str")
                .str.lower()
                .map({"true": True, "false": False, "1": True, "0": False})
            )
            invalid = values.notna() & converted.isna()
            frame[column] = converted
        else:
            invalid = pd.Series(False, index=values.index)
        if invalid.any():
            report.add(
                name,
                "type_errors",
                f"{column}: {int(invalid.sum())} invalid {dtype} values",
                rows=_rows(invalid),
            )
        if not contract.nullable and frame[column].isna().any():
            report.add(
                name,
                "required_nulls",
                f"{column}: {int(frame[column].isna().sum())} nulls in required field",
                rows=_rows(frame[column].isna()),
            )
        if contract.unique and frame[column].duplicated().any():
            report.add(
                name,
                "duplicate_keys",
                f"Duplicate key: {column}",
                rows=_rows(frame[column].duplicated(keep=False)),
            )
    keys = schema.unique
    if keys and set(keys) <= set(frame.columns) and frame.duplicated(subset=keys).any():
        report.add(
            name,
            "duplicate_keys",
            f"Duplicate key: {keys}",
            rows=_rows(frame.duplicated(subset=keys, keep=False)),
        )
    return frame


def _coverage(report: ValidationReport) -> None:
    mapping = report.mapping
    assert mapping is not None
    as_of = week_start(mapping.as_of)
    start, end = week_start(mapping.history_start), week_start(mapping.horizon_end)
    weeks = (as_of - start).days // 7 + 1
    report.history_weeks = weeks
    if weeks < 64:
        report.add(
            "dataset",
            "history_length",
            f"{weeks} history weeks; bootstrap requires >=64 for six origins with >=20 training weeks at the earliest origin",
        )
    products = report.tables.get("products")
    if products is None or "product_id" not in products:
        return
    for name, event in EVENT_WEEKS.items():
        frame = report.tables.get(name)
        if (
            frame is None
            or event not in frame
            or not pd.api.types.is_datetime64_any_dtype(frame[event])
        ):
            continue
        if (frame[event] > as_of).any():
            report.add(name, "date_coverage", f"{event}: observations after as_of are forbidden")
        if name in {"fx_rates", "trend_index"}:
            continue
        travel = "travel_week" if name == "allotment_offers" else "stay_week"
        if travel not in frame or not pd.api.types.is_datetime64_any_dtype(frame[travel]):
            continue
        if ((frame[travel] < start) | (frame[travel] > end)).any():
            report.add(
                name, "date_coverage", f"{travel}: dates must be within history_start..horizon_end"
            )
        if (frame[travel] - frame[event]).dt.days.gt(mapping.max_lead_weeks * 7).any():
            report.add(
                name,
                "lead_coverage",
                "Observed lead exceeds max_lead_weeks; increase the mapping limit",
            )
        if "product_id" not in frame:
            continue
        grouped = frame.groupby("product_id").agg(
            event_start=(event, "min"),
            event_end=(event, "max"),
            stay_start=(travel, "min"),
            stay_end=(travel, "max"),
        )
        completed_count = frame.loc[frame[travel] <= as_of].groupby("product_id")[travel].nunique()
        for product in products["product_id"]:
            row = grouped.loc[product].to_dict() if product in grouped.index else {}
            report.coverage.append(
                {
                    "table": name,
                    "product_id": product,
                    "completed_stay_weeks": int(completed_count.get(product, 0)),
                    **{key: str(value.date()) for key, value in row.items()},
                }
            )
        if name == "bookings":
            completed = frame.loc[frame[travel] <= as_of]
            count = (
                completed.groupby("product_id")[travel]
                .nunique()
                .reindex(products["product_id"], fill_value=0)
            )
            short = count.loc[count < 64]
            if not short.empty:
                report.add(
                    name,
                    "history_length",
                    f"{len(short)} products have fewer than 64 observed completed stay weeks; absent rows mean zero arrivals, not evidence of complete reporting",
                    warning=True,
                )
        missing = set(products["product_id"]) - set(frame["product_id"])
        if missing:
            report.add(
                name, "date_coverage", f"No observations for {len(missing)} products", warning=True
            )


def validate_mapping(path: Path) -> ValidationReport:
    """Validate CSV/Parquet sources, returning all contract errors and weekly coverage.

    Money must map to INR float64 and counts to whole int64 units. Optional tables
    become typed empty tables; no hidden simulation tables are loaded or synthesized.
    """
    report = ValidationReport()
    try:
        report.mapping = ImportMapping.model_validate(
            yaml.safe_load(path.read_text(encoding="utf-8"))
        )
    except (OSError, yaml.YAMLError, ValidationError) as exc:
        report.add("mapping", "mapping", str(exc))
        return report
    for name in PUBLIC_TABLES:
        spec = report.mapping.tables.get(name)
        if spec is None:
            if name in REQUIRED_TABLES:
                report.add(name, "missing_table", "Required table mapping is missing")
            else:
                report.add(
                    name,
                    "optional_table",
                    "Not supplied; storing a typed empty table",
                    warning=True,
                )
            report.tables[name] = _empty(name)
            continue
        try:
            frame, report.sources[name] = _read_sources(path.parent, spec)
            frame = _transform(name, frame, spec, report)
            if not frame.columns.duplicated().any():
                report.tables[name] = frame
                try:
                    report.tables[name] = CONTRACTS[name].validate(frame, lazy=True)
                except pandera.errors.SchemaErrors as exc:
                    failures = exc.failure_cases
                    for check, group in failures.groupby("check", dropna=False):
                        indexes = pd.to_numeric(group["index"], errors="coerce").dropna()
                        rows = tuple(sorted({int(i) + 1 for i in indexes}))[:ROW_SAMPLES]
                        report.add(
                            name, "contract", f"{check}: {len(group)} contract failures", rows=rows
                        )
            if name in REQUIRED_TABLES and frame.empty:
                report.add(name, "empty_table", "Required table must contain observations")
        except (OSError, ValueError, TypeError) as exc:
            report.add(name, "source", str(exc))
    for error in check_references(report.tables):
        report.add("references", "foreign_keys", error)
    events = report.tables.get("calendar_events")
    if events is not None and {"scope", "scope_value"} <= set(events):
        for scope, table, key in (
            ("destination", "destinations", "destination_id"),
            ("region", "destinations", "region"),
        ):
            target = report.tables.get(table)
            if target is not None and key in target:
                unknown = set(events.loc[events["scope"] == scope, "scope_value"].dropna()) - set(
                    target[key].dropna()
                )
                if unknown:
                    report.add(
                        "calendar_events",
                        "foreign_keys",
                        f"Unknown {scope} scope values: {sorted(unknown)}",
                    )
    _coverage(report)
    return report


def _configuration(mapping: ImportMapping, name: str) -> SimulationConfig:
    # The store's shared clock container retains its existing public type. Catalog
    # membership is unrestricted here: dimensions come exclusively from source tables.
    template = load_preset("tiny").model_dump()
    template.update(
        name=name,
        seed=mapping.seed,
        history_start=mapping.history_start,
        as_of=mapping.as_of,
        horizon_end=mapping.horizon_end,
        destinations="all",
    )
    dynamics = dict(template["dynamics"])
    dynamics["max_lead_weeks"] = mapping.max_lead_weeks
    dynamics["offer_leads"] = tuple(
        lead for lead in dynamics["offer_leads"] if lead <= mapping.max_lead_weeks
    )
    template["dynamics"] = dynamics
    return SimulationConfig.model_validate(template)


def import_dataset(mapping_path: Path, name: str, root: Path = Path("artifacts")) -> DatasetStore:
    """Validate and atomically publish a named observable store with SHA-256 provenance.

    Existing identical imports are reused. Changed content requires a new name so
    a model can never be reused after replacing its training data in place.
    """
    validate_name(name)
    report = validate_mapping(mapping_path)
    if not report.valid:
        errors = [
            f"{issue.table}.{issue.code}: {issue.message}"
            for issue in report.issues
            if issue.severity == "error"
        ]
        raise ValueError("Dataset validation failed:\n" + "\n".join(errors))
    assert report.mapping is not None
    config = _configuration(report.mapping, name)
    digest = hashlib.sha256()
    digest.update(json.dumps(report.mapping.model_dump(mode="json"), sort_keys=True).encode())
    for table, sources in sorted(report.sources.items()):
        digest.update(table.encode())
        for source in sources:
            digest.update(source["sha256"].encode())
    for table, frame in sorted(report.tables.items()):
        digest.update(table.encode())
        digest.update(
            frame.to_json(
                orient="table", date_format="iso", double_precision=15, index=False
            ).encode()
        )
    content_hash = digest.hexdigest()
    parent = root / "datasets"
    parent.mkdir(parents=True, exist_ok=True)
    target = parent / name
    if target.exists():
        existing = DatasetStore.open(root, name)
        if existing.manifest.get("content_hash") == content_hash:
            return existing
        raise FileExistsError(
            f"Dataset {name!r} already contains different content; import with a new name"
        )
    stage = Path(tempfile.mkdtemp(prefix=f".{name}-", dir=parent))
    try:
        counts: dict[str, dict[str, int]] = {"catalog": {}, "observed": {}}
        for table, frame in report.tables.items():
            group = "catalog" if table in CATALOG_TABLES else "observed"
            folder = stage / group
            folder.mkdir(exist_ok=True)
            frame.to_parquet(folder / f"{table}.parquet", index=False)
            counts[group][table] = len(frame)
        manifest = {
            "dataset_type": "imported",
            "name": name,
            "preset": None,
            "config": config.model_dump(mode="json"),
            "config_hash": config_hash(config),
            "content_hash": content_hash,
            "seed": config.seed,
            "as_of": config.as_of.isoformat(),
            "history_start": config.history_start.isoformat(),
            "horizon_end": config.horizon_end.isoformat(),
            "engine_version": __version__,
            "generated_at": datetime.now(UTC).isoformat(),
            "generation_seconds": None,
            "row_counts": counts,
            "provenance": {
                "mapping": report.mapping.model_dump(mode="json"),
                "sources": report.sources,
            },
        }
        (stage / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        stage.rename(target)
    finally:
        if stage.exists():
            shutil.rmtree(stage)
    return DatasetStore.open(root, name)


def list_datasets(root: Path = Path("artifacts")) -> list[dict[str, str]]:
    """List packaged presets and named imports without generating or training anything."""
    rows: list[dict[str, str]] = []
    for name in ("tiny", "small", "full"):
        try:
            store = DatasetStore.open(root, name)
        except FileNotFoundError:
            rows.append(
                {
                    "name": name,
                    "kind": "preset",
                    "status": "not generated",
                    "hash": config_hash(load_preset(name)),
                }
            )
        else:
            rows.append(
                {"name": name, "kind": "preset", "status": "ready", "hash": store.path.name}
            )
    for path in sorted((root / "datasets").glob("*/manifest.json")):
        if path.parent.name.startswith("."):
            continue
        manifest = json.loads(path.read_text(encoding="utf-8"))
        if manifest.get("dataset_type") == "imported":
            try:
                DatasetStore.open(root, path.parent.name)
            except FileNotFoundError:
                status = "incomplete"
            else:
                status = "ready"
            rows.append(
                {
                    "name": path.parent.name,
                    "kind": "imported",
                    "status": status,
                    "hash": str(manifest["content_hash"]),
                }
            )
    return rows
