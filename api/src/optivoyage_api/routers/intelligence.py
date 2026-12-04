"""Observed-only demand exploration and persisted model evaluation endpoints."""

from typing import Annotated, cast

from fastapi import APIRouter, Query, Request

from optivoyage.opportunity.suppliers import supplier_plan_exposure, supplier_scorecards
from optivoyage_api.errors import ProblemError, problem_responses
from optivoyage_api.routers.planning import Cache, Context, get_plan
from optivoyage_api.schemas.intelligence import (
    DemandHeatmap,
    ItemForecast,
    ModelMetrics,
    Opportunity,
    OpportunityPage,
    SupplierPlanExposure,
    SupplierScorecard,
)
from optivoyage_api.schemas.models import Monday, ProductKind
from optivoyage_api.services.analytics import validate_destination_ids
from optivoyage_api.services.baked import BakedStore
from optivoyage_api.services.intelligence import IntelligenceCache

router = APIRouter()


def _supplier_results(
    context: Context,
    cache: Cache,
    plan_id: str | None,
    *,
    supplier_id: str | None = None,
    destination_id: str | None = None,
    kind: ProductKind | None = None,
) -> list[SupplierScorecard]:
    suppliers = context.suppliers
    if supplier_id is not None:
        suppliers = suppliers.loc[suppliers["supplier_id"] == supplier_id]
        if suppliers.empty:
            raise ProblemError(404, "Not Found", f"Unknown supplier: {supplier_id}")
    if destination_id is not None:
        validate_destination_ids(context, [destination_id], "destination_id")
    plan = get_plan(plan_id, cache) if plan_id is not None else None
    exposure = (
        supplier_plan_exposure(
            ((line.supplier_id, line.spend) for line in plan.lines), plan.metrics.spend
        )
        if plan is not None
        else {}
    )
    default_share = 0.0 if plan is not None and plan.metrics.spend > 0 else None
    result = []
    for row in supplier_scorecards(
        context.store, suppliers, context.products, destination_id=destination_id, kind=kind
    ):
        count, share = exposure.get(str(row["supplier_id"]), (0, default_share))
        row["plan_exposure"] = (
            SupplierPlanExposure(
                plan_id=plan_id,
                line_count=count,
                spend_share=share,
                spend_share_reason="The plan has zero spend." if share is None else None,
            )
            if plan_id is not None
            else None
        )
        row["plan_exposure_reason"] = "No plan_id was supplied." if plan_id is None else None
        result.append(SupplierScorecard.model_validate(row))
    return result


@router.get(
    "/suppliers",
    response_model=list[SupplierScorecard],
    operation_id="listSuppliers",
    responses=problem_responses(404, 422),
)
def list_suppliers(
    context: Context,
    cache: Cache,
    destination_id: str | None = None,
    kind: ProductKind | None = None,
    plan_id: str | None = None,
) -> list[SupplierScorecard]:
    """List visible supplier scorecards with optional catalog filters and plan concentration."""
    return _supplier_results(context, cache, plan_id, destination_id=destination_id, kind=kind)


@router.get(
    "/suppliers/{supplier_id}",
    response_model=SupplierScorecard,
    operation_id="getSupplier",
    responses=problem_responses(404, 422),
)
def get_supplier(
    supplier_id: str,
    context: Context,
    cache: Cache,
    plan_id: str | None = None,
) -> SupplierScorecard:
    """Return one catalog supplier's scorecard across all their products and open offers."""
    return _supplier_results(context, cache, plan_id, supplier_id=supplier_id)[0]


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
        baked = cast(BakedStore, request.app.state.baked_store)
        try:
            return baked.item(product_id, driver_week)
        except ProblemError as exc:
            try:
                result = context.item_forecast(product_id, driver_week, explain=False)
            except ValueError:
                raise exc from None
        return ItemForecast.model_validate(result)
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
    page = context.opportunities(
        destination_id, kind, limit, offset, item_ids=item_ids, offer_ids=offer_ids
    )
    return OpportunityPage(
        items=[Opportunity.at(row, context.store.config.as_of) for row in page.items],
        total=page.total,
        limit=page.limit,
        offset=page.offset,
    )


@router.get(
    "/models/metrics",
    response_model=ModelMetrics,
    operation_id="getModelMetrics",
    responses=problem_responses(503),
)
def model_metrics(context: Context, request: Request) -> ModelMetrics:
    """Serve registered bundle metrics without opening hidden data or recomputing backtests."""
    cache = cast(IntelligenceCache, request.app.state.intelligence_cache)
    try:
        return cache.get(
            "metrics",
            context.model_info()["version"],
            lambda: ModelMetrics.model_validate(context.model_metrics()),
        )
    except ValueError as exc:
        raise ProblemError(503, "Service Unavailable", str(exc)) from exc
