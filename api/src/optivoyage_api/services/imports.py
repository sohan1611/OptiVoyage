"""Server-managed staging for guided imports; uploads never name server paths."""

import json
import re
import tempfile
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from io import BytesIO
from pathlib import Path
from typing import Literal

import pandas as pd
import yaml
from fastapi import UploadFile

from optivoyage.config import SimulationConfig
from optivoyage.contracts import CONTRACTS
from optivoyage.data.importing import (
    PUBLIC_TABLES,
    REQUIRED_TABLES,
    ValidationReport,
    import_dataset,
    validate_mapping,
    validate_name,
)
from optivoyage.data.store import CATALOG_TABLES
from optivoyage_api.errors import ProblemError
from optivoyage_api.schemas.imports import (
    ImportColumn,
    ImportCoverage,
    ImportedDataset,
    ImportedDatasetList,
    ImportFilePreview,
    ImportIssue,
    ImportPlan,
    ImportPreview,
    ImportSchema,
    ImportSourceColumn,
    ImportSourceSummary,
    ImportTable,
    ImportTableMapping,
    ImportTableSummary,
    ImportValidation,
)
from optivoyage_api.schemas.models import Capability
from optivoyage_api.settings import Settings

EXTENSIONS = (".csv", ".parquet")
FILE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._()-]{0,119}")
SAMPLES = 3
CLOCK_RULES = [
    "history_start < as_of < horizon_end; weekly dates are ISO Mondays.",
    "Observations (bookings, searches, quotes, offers, cancellations) must be on or before as_of.",
    "At least 64 history weeks are needed to train and evaluate a forecaster.",
    "Money is INR; counts are whole units. Use scale to convert paise or thousands.",
]
PUBLISH_DISABLED = "This hosted demo validates imports but does not store datasets."
PUBLISH_ALTERNATIVE = "Run the API locally with the normal profile to publish an import."
_validation_slot = threading.BoundedSemaphore(1)


@dataclass(frozen=True, slots=True)
class Upload:
    """An uploaded file's validated display name and bytes."""

    name: str
    payload: bytes


def publish_capability(settings: Settings) -> Capability:
    """Publishing writes a dataset directory, which free hosting cannot keep."""
    free = settings.profile == "free"
    return Capability(
        available=not free,
        reason=PUBLISH_DISABLED if free else None,
        alternative=PUBLISH_ALTERNATIVE if free else None,
    )


def _column_type(dtype: str) -> Literal["text", "integer", "number", "date", "boolean"]:
    lowered = dtype.lower()
    if lowered.startswith("datetime64"):
        return "date"
    if lowered == "int64":
        return "integer"
    if lowered == "float64":
        return "number"
    if lowered in {"bool", "boolean"}:
        return "boolean"
    return "text"


def _unit(column: str, kind: str) -> str | None:
    if kind == "date":
        return "ISO Monday week" if column.endswith("_week") else "date"
    if kind == "number" and re.search(r"price|rate|cost|inr|fare|value", column):
        return "INR"
    if kind == "integer" and re.search(r"units|searches|capacity|size|lot|block", column):
        return "units"
    if column.endswith("_days"):
        return "days"
    return None


def _rule(name: str, statistics: dict[str, object]) -> str:
    if "allowed_values" in statistics:
        values = statistics["allowed_values"]
        if isinstance(values, (list, tuple, set)):
            labels = sorted(str(getattr(value, "value", value)) for value in values)
            return "One of: " + ", ".join(labels)
    if "pattern" in statistics:
        return "Lowercase identifier (letters, digits, - or _)"
    for key, label in (("min_value", "At least"), ("max_value", "At most")):
        if key in statistics:
            return f"{label} {statistics[key]}"
    return name.replace("_", " ").capitalize()


def import_schema(settings: Settings, clock: SimulationConfig) -> ImportSchema:
    """Describe every importable table from the engine's own contracts."""
    tables: list[ImportTable] = []
    for name in PUBLIC_TABLES:
        schema = CONTRACTS[name].to_schema()
        columns = []
        for column, contract in schema.columns.items():
            kind = _column_type(str(contract.dtype))
            columns.append(
                ImportColumn(
                    name=column,
                    type=kind,
                    required=not contract.nullable,
                    unique=bool(contract.unique),
                    unit=_unit(column, kind),
                    rules=[_rule(check.name, check.statistics or {}) for check in contract.checks],
                )
            )
        tables.append(
            ImportTable(
                name=name,
                required=name in REQUIRED_TABLES,
                group="catalog" if name in CATALOG_TABLES else "observed",
                keys=list(schema.unique or []),
                rules=[_rule(check.name, {}) for check in schema.checks],
                columns=columns,
            )
        )
    return ImportSchema(
        tables=tables,
        accepted_extensions=list(EXTENSIONS),
        max_files=settings.import_max_files,
        max_total_bytes=settings.import_max_bytes,
        clock_rules=CLOCK_RULES,
        publish=publish_capability(settings),
        template_plan=ImportPlan(
            history_start=clock.history_start,
            as_of=clock.as_of,
            horizon_end=clock.horizon_end,
            tables={name: ImportTableMapping(files=[f"{name}.csv"]) for name in PUBLIC_TABLES},
        ),
    )


def read_uploads(files: Sequence[UploadFile], settings: Settings) -> list[Upload]:
    """Accept bounded CSV/Parquet uploads by display name only."""
    if not files:
        raise ProblemError(422, "No files", "Upload at least one CSV or Parquet file.")
    if len(files) > settings.import_max_files:
        raise ProblemError(
            413, "Too many files", f"Upload at most {settings.import_max_files} files at once."
        )
    uploads: list[Upload] = []
    seen: set[str] = set()
    total = 0
    for file in files:
        name = file.filename or ""
        if not FILE_NAME.fullmatch(name) or ".." in name:
            raise ProblemError(
                422,
                "Invalid file name",
                "Use plain file names (letters, digits, spaces, . _ - and brackets), not paths.",
            )
        if not name.lower().endswith(EXTENSIONS):
            raise ProblemError(415, "Unsupported file type", "Upload CSV or Parquet files.")
        if name.lower() in seen:
            raise ProblemError(422, "Duplicate file name", f"{name} was uploaded twice.")
        seen.add(name.lower())
        payload = file.file.read(settings.import_max_bytes - total + 1)
        total += len(payload)
        if total > settings.import_max_bytes:
            raise ProblemError(
                413,
                "Upload too large",
                f"Uploads may total at most {settings.import_max_bytes // 1_000_000} MB.",
            )
        uploads.append(Upload(name, payload))
    return uploads


def _frame(upload: Upload) -> pd.DataFrame:
    try:
        if upload.name.lower().endswith(".csv"):
            return pd.read_csv(
                BytesIO(upload.payload), dtype=str, keep_default_na=False, na_values=[""]
            )
        return pd.read_parquet(BytesIO(upload.payload))
    except (ValueError, OSError, UnicodeDecodeError) as exc:
        raise ProblemError(
            422, "Unreadable file", f"{upload.name} could not be read as CSV or Parquet."
        ) from exc


def _normalized(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


def preview_uploads(uploads: Sequence[Upload]) -> ImportPreview:
    """Show detected columns and suggest the matching table and column mapping."""
    canonical = {
        name: {_normalized(column): column for column in CONTRACTS[name].to_schema().columns}
        for name in PUBLIC_TABLES
    }
    previews: list[ImportFilePreview] = []
    for upload in uploads:
        frame = _frame(upload)
        columns = [
            ImportSourceColumn(
                name=str(column),
                samples=[str(value)[:40] for value in frame[column].dropna().head(SAMPLES)],
            )
            for column in frame.columns
        ]
        stem = _normalized(Path(upload.name).stem)
        best: tuple[int, str] | None = None
        for table, targets in canonical.items():
            matched = sum(_normalized(str(column)) in targets for column in frame.columns)
            score = matched + (100 if _normalized(table) in stem else 0)
            if score and (best is None or score > best[0]):
                best = (score, table)
        suggested = best[1] if best else None
        rename = (
            {
                str(column): canonical[suggested][_normalized(str(column))]
                for column in frame.columns
                if _normalized(str(column)) in canonical[suggested]
            }
            if suggested
            else {}
        )
        previews.append(
            ImportFilePreview(
                file=upload.name,
                rows=len(frame),
                columns=columns,
                suggested_table=suggested,
                suggested_rename=rename,
            )
        )
    return ImportPreview(files=previews)


@contextmanager
def _staged(plan: ImportPlan, uploads: Sequence[Upload]) -> Iterator[Path]:
    """Write each table's files into its own folder; the engine reads only that folder."""
    by_name = {upload.name: upload for upload in uploads}
    unknown = {file for spec in plan.tables.values() for file in spec.files if file not in by_name}
    if unknown:
        raise ProblemError(
            422, "Missing upload", f"Mapped files were not uploaded: {sorted(unknown)}"
        )
    with tempfile.TemporaryDirectory(prefix="optivoyage-import-") as directory:
        root = Path(directory)
        tables: dict[str, object] = {}
        for index, (table, spec) in enumerate(plan.tables.items()):
            folder = root / f"t{index}"
            folder.mkdir()
            for file in spec.files:
                (folder / file).write_bytes(by_name[file].payload)
            tables[table] = {
                "source": f"t{index}/*",
                **spec.model_dump(mode="json", exclude={"files"}),
            }
        mapping = {
            "version": 1,
            "history_start": plan.history_start.isoformat(),
            "as_of": plan.as_of.isoformat(),
            "horizon_end": plan.horizon_end.isoformat(),
            "max_lead_weeks": plan.max_lead_weeks,
            "tables": tables,
        }
        path = root / "mapping.yaml"
        path.write_text(yaml.safe_dump(mapping, sort_keys=False), encoding="utf-8")
        yield path


@contextmanager
def _exclusive() -> Iterator[None]:
    """Validate one import at a time to bound memory on small instances."""
    if not _validation_slot.acquire(blocking=False):
        raise ProblemError(429, "Import busy", "Another import is being checked; retry shortly.")
    try:
        yield
    finally:
        _validation_slot.release()


def _sources(sources: dict[str, list[dict[str, str]]]) -> list[ImportSourceSummary]:
    return [
        ImportSourceSummary(
            table=table,
            file=Path(source["file"]).name,
            rows=int(source.get("rows", 0)),
            sha256=source["sha256"],
        )
        for table, items in sources.items()
        for source in items
    ]


def _validation(report: ValidationReport) -> ImportValidation:
    supplied = set(report.mapping.tables) if report.mapping else set()
    errors = sum(issue.severity == "error" for issue in report.issues)
    return ImportValidation(
        valid=report.valid,
        errors=errors,
        warnings=len(report.issues) - errors,
        history_weeks=report.history_weeks,
        issues=[
            ImportIssue(
                severity=issue.severity,
                table=issue.table,
                code=issue.code,
                message=issue.message,
                rows=list(issue.rows),
            )
            for issue in report.issues
        ],
        tables=[
            ImportTableSummary(table=name, supplied=name in supplied, rows=len(frame))
            for name, frame in report.tables.items()
        ],
        sources=_sources(report.sources),
        coverage=[ImportCoverage.model_validate(row) for row in report.coverage],
    )


def validate_import(plan: ImportPlan, uploads: Sequence[Upload]) -> ImportValidation:
    """Dry run: validate in a private temporary folder that is always removed."""
    with _exclusive(), _staged(plan, uploads) as mapping:
        return _validation(validate_mapping(mapping))


def _dataset(manifest: dict[str, object], active: str) -> ImportedDataset:
    counts = manifest.get("row_counts") or {}
    rows = {
        table: int(count)
        for group in (counts.values() if isinstance(counts, dict) else [])
        if isinstance(group, dict)
        for table, count in group.items()
    }
    provenance = manifest.get("provenance") or {}
    sources = provenance.get("sources", {}) if isinstance(provenance, dict) else {}
    name = str(manifest["name"])
    return ImportedDataset(
        name=name,
        as_of=date.fromisoformat(str(manifest["as_of"])),
        history_start=date.fromisoformat(str(manifest["history_start"])),
        horizon_end=date.fromisoformat(str(manifest["horizon_end"])),
        created_at=str(manifest["generated_at"]) if manifest.get("generated_at") else None,
        content_hash=str(manifest["content_hash"]),
        rows=rows,
        sources=_sources(sources if isinstance(sources, dict) else {}),
        active=name == active,
        activation=(
            "This server is planning on this dataset."
            if name == active
            else f"Set OPTIVOYAGE_DATASET={name} and restart the API to plan on it."
        ),
    )


def publish_import(
    plan: ImportPlan, uploads: Sequence[Upload], name: str, settings: Settings, active: str
) -> ImportedDataset:
    """Validate and atomically publish a named dataset; invalid imports store nothing."""
    if settings.profile == "free":
        raise ProblemError(403, "Publishing disabled", f"{PUBLISH_DISABLED} {PUBLISH_ALTERNATIVE}")
    try:
        validate_name(name)
    except ValueError as exc:
        raise ProblemError(422, "Invalid dataset name", str(exc)) from exc
    with _exclusive(), _staged(plan, uploads) as mapping:
        try:
            store = import_dataset(mapping, name, settings.artifacts_dir)
        except FileExistsError as exc:
            raise ProblemError(409, "Dataset exists", str(exc)) from exc
        except ValueError as exc:
            raise ProblemError(
                422,
                "Import is not valid",
                "Fix the errors shown by the dry run, then publish again.",
            ) from exc
    return _dataset(store.manifest, active)


def list_imported(settings: Settings, active: str) -> ImportedDatasetList:
    """List complete imported datasets without exposing their directories."""
    items: list[ImportedDataset] = []
    for path in (settings.artifacts_dir / "datasets").glob("*/manifest.json"):
        if path.parent.name.startswith("."):
            continue
        try:
            manifest = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if manifest.get("dataset_type") == "imported":
            items.append(_dataset(manifest, active))
    items.sort(key=lambda item: item.created_at or "", reverse=True)
    return ImportedDatasetList(active_dataset=active, items=items)
