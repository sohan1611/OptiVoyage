"""Observed-only demand exploration and persisted model evaluation endpoints."""

from typing import Annotated, cast

from fastapi import APIRouter, Query, Request

from optivoyage_api.errors import ProblemError, problem_responses
from optivoyage_api.routers.planning import Context
from optivoyage_api.schemas.intelligence import (
    DemandHeatmap,
    ItemForecast,
    ModelMetrics,
    OpportunityPage,
)
from optivoyage_api.schemas.models import Monday, ProductKind
from optivoyage_api.services.analytics import validate_destination_ids
from optivoyage_api.services.baked import BakedStore
from optivoyage_api.services.intelligence import IntelligenceCache

router = APIRouter()


@router.get("/forecasts/heatmap", response_model=DemandHeatmap, operation_id="getDemandHeatmap")
def heatmap(context: Context, request: Request) -> DemandHeatmap:
    """Return a cached destination-week grid with approximate summed tail bounds."""
    cache = cast(IntelligenceCache, request.app.state.intelligence_cache)
    return cache.get(
        "heatmap",
        context.model_info()["version"],
        lambda: DemandHeatmap.model_validate(context.heatmap()),
    )


@router.get(
    "/forecasts/items/{product_id}",
    response_model=ItemForecast,
    operation_id="getItemForecast",
    responses=problem_responses(404, 422, 503),
)
def item_forecast(
    product_id: str, context: Context, request: Request, driver_week: Monday | None = None
) -> ItemForecast:
    """Return observed history and the selected horizon week's local model explanation."""
    if product_id not in set(context.products["product_id"]):
        raise ProblemError(404, "Not Found", f"Unknown product_id: {product_id}")
    if request.app.state.settings.profile == "free":
        return cast(BakedStore, request.app.state.baked_store).item(product_id, driver_week)
    try:
        result = context.item_forecast(product_id, driver_week)
    except KeyError as exc:
        raise ProblemError(404, "Not Found", f"Unknown product: {product_id}") from exc
    except ValueError as exc:
        raise ProblemError(422, "Unprocessable Entity", str(exc)) from exc
    return ItemForecast.model_validate(result)


@router.get(
    "/opportunities",
    response_model=OpportunityPage,
    operation_id="listOpportunities",
    responses=problem_responses(422),
)
def opportunities(
    context: Context,
    destination_id: str | None = None,
    kind: ProductKind | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    item_ids: Annotated[list[str] | None, Query()] = None,
    offer_ids: Annotated[list[str] | None, Query()] = None,
) -> OpportunityPage:
    """Page ranked open offers using the engine's shared economics and reasons."""
    if destination_id is not None:
        validate_destination_ids(context, [destination_id], "destination_id")
    return OpportunityPage.model_validate(
        context.opportunities(
            destination_id, kind, limit, offset, item_ids=item_ids, offer_ids=offer_ids
        )
    )


@router.get(
    "/models/metrics",
    response_model=ModelMetrics,
    operation_id="getModelMetrics",
    responses=problem_responses(503),
)
def model_metrics(context: Context, request: Request) -> ModelMetrics:
    """Serve evaluated bundle metrics without opening hidden data or recomputing backtests."""
    cache = cast(IntelligenceCache, request.app.state.intelligence_cache)
    try:
        return cache.get(
            "metrics",
            context.model_info()["version"],
            lambda: ModelMetrics.model_validate(context.model_metrics()),
        )
    except ValueError as exc:
        raise ProblemError(503, "Service Unavailable", str(exc)) from exc
