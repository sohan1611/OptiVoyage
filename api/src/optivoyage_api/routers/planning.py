"""Versioned metadata, catalog and purchasing endpoints."""

import re
from datetime import UTC, datetime
from os import getenv
from typing import Annotated, Literal

import pandas as pd
from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session
from starlette.responses import JSONResponse, Response

from optivoyage import __version__ as engine_version
from optivoyage.domain.time import week_start
from optivoyage.pipeline.planning import PlanningContext
from optivoyage_api import __version__ as api_version
from optivoyage_api.dependencies import get_context, get_jobs, get_plan_cache
from optivoyage_api.errors import ProblemError, problem_responses
from optivoyage_api.schemas.analytics import JobKind
from optivoyage_api.schemas.models import (
    AccountsCapability,
    BuildInfo,
    CatalogCounts,
    DatasetInfo,
    Destination,
    DestinationList,
    IdempotencyKey,
    JobAccepted,
    MetaResponse,
    PlanRequest,
    PlanResponse,
    Product,
    ProductKind,
    ProductPage,
)
from optivoyage_api.security.identity import allow
from optivoyage_api.services.analytics import (
    normalized_filters,
    parameters,
    plan_response,
    validate_destination_ids,
    validate_offer_controls,
)
from optivoyage_api.services.assistant.chat import assistant_capability
from optivoyage_api.services.free_profile import capabilities, compute, planning_progress
from optivoyage_api.services.imports import publish_capability
from optivoyage_api.services.jobs import DurableCommit, JobManager, Progress
from optivoyage_api.services.plans import PlanCache, SavedPlan
from optivoyage_api.services.reporting.data import ReportProvenance
from optivoyage_api.services.reporting.pdf import build_pdf
from optivoyage_api.services.reporting.xlsx import build_xlsx
from optivoyage_api.settings import Settings

router = APIRouter()
Context = Annotated[PlanningContext, Depends(get_context)]
Cache = Annotated[PlanCache, Depends(get_plan_cache)]
Jobs = Annotated[JobManager, Depends(get_jobs)]
PDF = "application/pdf"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@router.get(
    "/meta",
    response_model=MetaResponse,
    operation_id="getMeta",
    responses=problem_responses(401, 503),
)
def meta(context: Context, request: Request) -> MetaResponse:
    """Report dataset provenance and the active candidate universe."""
    config, manifest = context.store.config, context.store.manifest
    settings: Settings = request.app.state.settings
    accounts_enabled = settings.auth_mode == "accounts"
    google_client_id = settings.accounts_google_client_id
    simulated = manifest.get("dataset_type") != "imported"
    return MetaResponse(
        dataset=DatasetInfo(
            preset=config.name,
            config_hash=str(manifest["config_hash"]),
            seed=config.seed,
            as_of=config.as_of,
            history_start=config.history_start,
            horizon_start=(week_start(config.as_of) + pd.Timedelta(weeks=1)).date(),
            horizon_end=week_start(config.horizon_end).date(),
            generated_at=datetime.fromisoformat(str(manifest["generated_at"])),
            simulated=simulated,
            source="OptiVoyage inventory and demand simulator"
            if simulated
            else "Imported inventory and booking tables",
        ),
        counts=CatalogCounts(
            destinations=len(context.destinations),
            suppliers=len(context.suppliers),
            hotel_products=int((context.products["kind"] == "hotel_room").sum()),
            flight_products=int((context.products["kind"] == "flight_block").sum()),
            open_offers=len(context.items),
        ),
        currency="INR",
        engine_version=engine_version,
        default_budget=50_000_000,
        capabilities={
            **capabilities(request),
            "accounts": AccountsCapability(
                available=accounts_enabled,
                signup_available=accounts_enabled and settings.allow_signup,
                google_client_id=google_client_id,
                google_available=google_client_id is not None,
                reason=None if accounts_enabled else "Account sign-in is disabled.",
                alternative=None,
            ),
            "assistant": assistant_capability(settings),
            "import_publish": publish_capability(settings),
        },
        build=BuildInfo(
            api_version=api_version,
            engine_version=engine_version,
            git_sha=getenv("RENDER_GIT_COMMIT") or getenv("OPTIVOYAGE_BUILD_SHA") or None,
            built_at=settings.built_at,
            profile=settings.profile,
            compute_mode="baked" if settings.profile == "free" else "live",
        ),
    )


@router.get(
    "/catalog/destinations", response_model=DestinationList, operation_id="listDestinations"
)
def destinations(context: Context) -> DestinationList:
    """List destinations and counts of products and current candidate offers."""
    frame = context.destinations.copy()
    frame["product_count"] = (
        frame["destination_id"].map(context.products.groupby("destination_id").size()).fillna(0)
    )
    frame["open_offer_count"] = (
        frame["destination_id"].map(context.items.groupby("destination_id").size()).fillna(0)
    )
    return DestinationList(
        items=[Destination.model_validate(row) for row in frame.to_dict("records")]
    )


@router.get(
    "/catalog/products",
    response_model=ProductPage,
    operation_id="listProducts",
    responses=problem_responses(422),
)
def products(
    context: Context,
    destination_id: str | None = None,
    kind: ProductKind | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ProductPage:
    """Page products with optional destination and product-kind filters."""
    frame = context.products
    if destination_id is not None:
        validate_destination_ids(context, [destination_id], "destination_id")
        frame = frame.loc[frame["destination_id"] == destination_id]
    if kind is not None:
        frame = frame.loc[frame["kind"] == kind]
    total = len(frame)
    frame = (
        frame.sort_values("product_id")
        .iloc[offset : offset + limit]
        .merge(
            context.suppliers[["supplier_id", "name"]].rename(columns={"name": "supplier_name"}),
            on="supplier_id",
            validate="many_to_one",
        )
    )
    # Nullable Arrow/pandas dimensions must become JSON null, not NaN or pd.NA.
    frame = frame.astype(object).where(pd.notna(frame), None)
    return ProductPage(
        items=[Product.model_validate(row) for row in frame.to_dict("records")],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/plans",
    response_model=PlanResponse,
    status_code=201,
    operation_id="createPlan",
    dependencies=[Depends(allow("plan:write"))],
    responses={
        200: {"model": JobAccepted},
        202: {"model": JobAccepted},
        **problem_responses(409, 422, 503),
    },
)
def create_plan(
    body: PlanRequest,
    context: Context,
    cache: Cache,
    jobs: Jobs,
    request: Request,
    idempotency_key: IdempotencyKey = None,
) -> PlanResponse | JSONResponse:
    """Persist a fast plan synchronously or queue exact risk-aware computation."""
    validate_destination_ids(context, body.destination_ids, "destination_ids")
    params = parameters(body)
    validate_offer_controls(context, params)
    if body.mode == "exact":
        seed = request.app.state.settings.seed

        def work(progress: Progress) -> DurableCommit:
            with compute(request):
                result = context.make_exact_plan(
                    params, seed=seed, progress=planning_progress(request, progress)
                )
            response = plan_response(body, result, context.store.config.as_of)
            progress(0.95, "Persisting")

            def commit(session: Session) -> tuple[str, str]:
                cache.persist(session, response)
                return "plan", response.plan_id

            return commit

        accepted, reused = jobs.submit_request(
            JobKind.EXACT_PLAN,
            work,
            [seed, normalized_filters(body.model_dump(mode="json"))],
            idempotency_key,
        )
        return JSONResponse(
            status_code=200 if reused else 202, content=accepted.model_dump(mode="json")
        )
    with compute(request):
        response = plan_response(body, context.make_plan(params), context.store.config.as_of)
    cache.put(response)
    return response


@router.get(
    "/plans/{plan_id}",
    response_model=PlanResponse,
    operation_id="getPlan",
    responses=problem_responses(404),
)
def get_plan(plan_id: str, cache: Cache) -> PlanResponse:
    """Read a durable plan through the bounded response cache."""
    return _require_plan(plan_id, cache)[0]


def _require_plan(plan_id: str, cache: PlanCache) -> SavedPlan:
    saved = cache.get_with_provenance(plan_id)
    if saved is None:
        raise ProblemError(404, "Not Found", f"Unknown plan: {plan_id}")
    return saved


def _report_responses(media_type: str, description: str) -> dict[int | str, dict[str, object]]:
    return {
        200: {
            "description": description,
            "headers": {"Content-Disposition": {"schema": {"type": "string"}}},
            "content": {media_type: {"schema": {"type": "string", "format": "binary"}}},
        },
        **problem_responses(404),
    }


def _attachment(
    content: bytes,
    plan: PlanResponse,
    provenance: ReportProvenance | None,
    extension: Literal["pdf", "xlsx"],
) -> Response:
    safe_id = re.sub(r"[^A-Za-z0-9._-]", "_", plan.plan_id)[:96].strip("._-") or "plan"
    cutoff = provenance.as_of.isoformat() if provenance is not None else "unknown"
    filename = f"optivoyage-plan-{safe_id}-{cutoff}.{extension}"
    return Response(
        content,
        media_type=PDF if extension == "pdf" else XLSX,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/plans/{plan_id}/report.pdf",
    operation_id="getPlanReportPdf",
    response_class=Response,
    responses=_report_responses(PDF, "Executive plan report"),
)
def get_plan_report_pdf(plan_id: str, cache: Cache) -> Response:
    """Download the saved plan's executive report as an A4 PDF."""
    plan, provenance = _require_plan(plan_id, cache)
    return _attachment(build_pdf(plan, provenance), plan, provenance, "pdf")


@router.get(
    "/plans/{plan_id}/report.xlsx",
    operation_id="getPlanReportXlsx",
    response_class=Response,
    responses=_report_responses(XLSX, "Detailed plan workbook"),
)
def get_plan_report_xlsx(plan_id: str, cache: Cache) -> Response:
    """Download the saved plan's inventory lines and diagnostics as an Excel workbook."""
    plan, provenance = _require_plan(plan_id, cache)
    content = build_xlsx(plan, provenance, generated_at=datetime.now(UTC))
    return _attachment(content, plan, provenance, "xlsx")
