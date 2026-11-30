"""Guided data import: templates, previews, dry runs and publication of named datasets."""

from typing import Annotated, cast

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from pydantic import ValidationError

from optivoyage_api.errors import ProblemError, problem_responses
from optivoyage_api.routers.planning import Context
from optivoyage_api.schemas.imports import (
    ImportedDataset,
    ImportedDatasetList,
    ImportPlan,
    ImportPreview,
    ImportSchema,
    ImportValidation,
)
from optivoyage_api.security.identity import allow
from optivoyage_api.services.imports import (
    import_schema,
    list_imported,
    preview_uploads,
    publish_import,
    read_uploads,
    validate_import,
)
from optivoyage_api.settings import Settings

router = APIRouter(tags=["imports"])
Files = Annotated[list[UploadFile], File(description="CSV or Parquet files, by file name.")]
PlanField = Annotated[str, Form(description="ImportPlan as JSON.")]


def _settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def _plan(value: str) -> ImportPlan:
    try:
        return ImportPlan.model_validate_json(value)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in error['loc']) or 'plan'}: {error['msg']}"
            for error in exc.errors(include_url=False)[:5]
        )
        raise ProblemError(422, "Invalid import plan", problems) from exc


@router.get(
    "/imports/schema",
    response_model=ImportSchema,
    operation_id="getImportSchema",
    responses=problem_responses(503),
)
def get_import_schema(request: Request, context: Context) -> ImportSchema:
    """Describe importable tables, columns, rules, limits and whether publishing is available."""
    return import_schema(_settings(request), context.store.config)


@router.post(
    "/imports/preview",
    response_model=ImportPreview,
    operation_id="previewImport",
    dependencies=[Depends(allow("plan:write"))],
    responses=problem_responses(413, 415, 422, 429),
)
def preview_import(request: Request, files: Files) -> ImportPreview:
    """Detect columns in uploaded files and suggest their table and column mapping."""
    return preview_uploads(read_uploads(files, _settings(request)))


@router.post(
    "/imports/validate",
    response_model=ImportValidation,
    operation_id="validateImport",
    dependencies=[Depends(allow("plan:write"))],
    responses=problem_responses(413, 415, 422, 429),
)
def validate_import_files(request: Request, plan: PlanField, files: Files) -> ImportValidation:
    """Dry run: check mapped files against the data contract without storing anything."""
    return validate_import(_plan(plan), read_uploads(files, _settings(request)))


@router.post(
    "/imports",
    response_model=ImportedDataset,
    status_code=201,
    operation_id="publishImport",
    dependencies=[Depends(allow("data:publish"))],
    responses=problem_responses(403, 409, 413, 415, 422, 429),
)
def publish_import_files(
    request: Request,
    context: Context,
    plan: PlanField,
    name: Annotated[str, Form(description="Lowercase dataset name.")],
    files: Files,
) -> ImportedDataset:
    """Validate and atomically store a named dataset; invalid imports store nothing."""
    settings = _settings(request)
    return publish_import(
        _plan(plan), read_uploads(files, settings), name, settings, context.store.config.name
    )


@router.get(
    "/imports/datasets",
    response_model=ImportedDatasetList,
    operation_id="listImportedDatasets",
    responses=problem_responses(503),
)
def list_imported_datasets(request: Request, context: Context) -> ImportedDatasetList:
    """List published imports and the dataset this server is planning on."""
    return list_imported(_settings(request), context.store.config.name)
