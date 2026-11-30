"""Guided CSV/Parquet import: table templates, file previews, dry runs and publication."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from optivoyage_api.schemas.models import Capability

type ImportScalar = str | int | float | bool | None


class ImportColumn(BaseModel):
    """One canonical column analysts map a source column or constant onto."""

    name: str
    type: Literal["text", "integer", "number", "date", "boolean"]
    required: bool = Field(description="False when blank values are allowed.")
    unique: bool
    unit: str | None = Field(description="INR, units or ISO Monday week where it applies.")
    rules: list[str] = Field(description="Allowed values, identifier pattern or minimums.")


class ImportTable(BaseModel):
    """One importable public table and the contract its rows must satisfy."""

    name: str
    required: bool
    group: Literal["catalog", "observed"]
    keys: list[str] = Field(description="Columns that must be unique together.")
    rules: list[str]
    columns: list[ImportColumn]


class ImportSourceColumn(BaseModel):
    """One column found in an uploaded file, with a few display samples."""

    name: str
    samples: list[str]


class ImportFilePreview(BaseModel):
    """Detected structure of one uploaded file and the best-matching target table."""

    file: str
    rows: int
    columns: list[ImportSourceColumn]
    suggested_table: str | None
    suggested_rename: dict[str, str] = Field(
        description="Source column to canonical column, matched by normalized name."
    )


class ImportPreview(BaseModel):
    """Previews for every uploaded file, in upload order."""

    files: list[ImportFilePreview]


class ImportTableMapping(BaseModel):
    """How one or more uploaded files become one canonical table."""

    model_config = ConfigDict(extra="forbid")

    files: list[str] = Field(min_length=1, description="Uploaded file names for this table.")
    rename: dict[str, str] = Field(default_factory=dict, description="Source to canonical column.")
    constants: dict[str, ImportScalar] = Field(default_factory=dict)
    date_formats: dict[str, str] = Field(default_factory=dict)
    scale: dict[str, float] = Field(default_factory=dict)
    value_maps: dict[str, dict[str, ImportScalar]] = Field(default_factory=dict)


class ImportPlan(BaseModel):
    """Dataset clock and table mappings for a dry run or publication."""

    model_config = ConfigDict(extra="forbid")

    history_start: date
    as_of: date
    horizon_end: date
    max_lead_weeks: int = Field(26, ge=1)
    tables: dict[str, ImportTableMapping]


class ImportSchema(BaseModel):
    """Everything a guided import needs before any file is uploaded."""

    tables: list[ImportTable]
    accepted_extensions: list[str]
    max_files: int
    max_total_bytes: int
    clock_rules: list[str]
    publish: Capability
    template_plan: ImportPlan = Field(
        description="Starting plan: one file named after each table and this server's dataset clock."
    )


class ImportIssue(BaseModel):
    """One diagnostic; rows are example data-row numbers, never source values."""

    severity: Literal["error", "warning"]
    table: str
    code: str
    message: str
    rows: list[int]


class ImportTableSummary(BaseModel):
    """Rows that would be stored for one public table."""

    table: str
    supplied: bool
    rows: int


class ImportSourceSummary(BaseModel):
    """Fingerprint of one uploaded file used by a table."""

    table: str
    file: str
    rows: int
    sha256: str


class ImportCoverage(BaseModel):
    """Observed date coverage for one product in one observed table."""

    table: str
    product_id: str
    completed_stay_weeks: int
    event_start: date | None = None
    event_end: date | None = None
    stay_start: date | None = None
    stay_end: date | None = None


class ImportValidation(BaseModel):
    """Dry-run result: nothing is stored, whether or not the import is valid."""

    valid: bool
    errors: int
    warnings: int
    history_weeks: int
    issues: list[ImportIssue]
    tables: list[ImportTableSummary]
    sources: list[ImportSourceSummary]
    coverage: list[ImportCoverage]


class ImportedDataset(BaseModel):
    """A published dataset; file names only, never server paths."""

    name: str
    as_of: date
    history_start: date
    horizon_end: date
    created_at: str | None
    content_hash: str
    rows: dict[str, int]
    sources: list[ImportSourceSummary]
    active: bool
    activation: str


class ImportedDatasetList(BaseModel):
    """Published datasets, newest first, and the dataset this server is planning on."""

    active_dataset: str
    items: list[ImportedDataset]
