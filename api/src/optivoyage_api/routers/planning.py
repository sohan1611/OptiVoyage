"""Versioned metadata, catalog and purchasing endpoints."""

from datetime import datetime
from typing import Annotated

import pandas as pd
from fastapi import APIRouter, Depends, Query, Request
from starlette.responses import JSONResponse

from optivoyage import __version__ as engine_version
from optivoyage.domain.time import week_start
from optivoyage.pipeline.planning import PlanningContext
from optivoyage_api.dependencies import get_context, get_jobs, get_plan_cache
from optivoyage_api.errors import ProblemError, problem_responses
from optivoyage_api.schemas.analytics import JobKind
from optivoyage_api.schemas.models import (
    CatalogCounts,
    DatasetInfo,
    Destination,
    DestinationList,
    JobAccepted,
    MetaResponse,
    PlanRequest,
    PlanResponse,
    Product,
    ProductKind,
    ProductPage,
)
from optivoyage_api.services.analytics import parameters, plan_response
from optivoyage_api.services.free_profile import compute, planning_progress
from optivoyage_api.services.jobs import Commit, JobManager, Progress
from optivoyage_api.services.plans import PlanCache

router = APIRouter()
Context = Annotated[PlanningContext, Depends(get_context)]
Cache = Annotated[PlanCache, Depends(get_plan_cache)]
Jobs = Annotated[JobManager, Depends(get_jobs)]


@router.get(
    "/meta", response_model=MetaResponse, operation_id="getMeta", responses=problem_responses(503)
)
def meta(context: Context) -> MetaResponse:
    """Report dataset provenance and the active candidate universe."""
    config, manifest = context.store.config, context.store.manifest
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
    responses={202: {"model": JobAccepted}, **problem_responses(422, 501, 503)},
)
def create_plan(
    body: PlanRequest, context: Context, cache: Cache, jobs: Jobs, request: Request
) -> PlanResponse | JSONResponse:
    """Persist a fast plan synchronously or queue exact risk-aware computation."""
    if body.mode == "exact":
        seed = request.app.state.settings.seed

        def work(progress: Progress) -> Commit:
            with compute(request):
                result = context.make_exact_plan(
                    parameters(body), seed=seed, progress=planning_progress(request, progress)
                )
            response = plan_response(body, result)
            progress(0.95, "Persisting")

            def commit() -> tuple[str, str]:
                cache.put(response)
                return "plan", response.plan_id

            return commit

        accepted = jobs.submit(JobKind.EXACT_PLAN, work)
        return JSONResponse(status_code=202, content=accepted.model_dump(mode="json"))
    with compute(request):
        response = plan_response(body, context.make_plan(parameters(body)))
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
    response = cache.get(plan_id)
    if response is None:
        raise ProblemError(404, "Not Found", f"Unknown plan: {plan_id}")
    return response
