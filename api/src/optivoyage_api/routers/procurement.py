"""Read-only procurement calendar and saved-plan financial projections."""

from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from optivoyage.domain.enums import PaymentTerms
from optivoyage.domain.time import week_start
from optivoyage.pipeline.planning import PlanningContext
from optivoyage_api.dependencies import get_context, get_plan_cache
from optivoyage_api.errors import ProblemError, problem_responses
from optivoyage_api.routers.m4 import Sessions
from optivoyage_api.schemas.models import Monday
from optivoyage_api.schemas.procurement import CalendarKind, PlanFinancials, ProcurementCalendar
from optivoyage_api.services.calendar import CalendarQuery, build_calendar
from optivoyage_api.services.financials import build_financials
from optivoyage_api.services.plans import PlanCache, SavedPlan
from optivoyage_api.services.reporting.data import ReportProvenance
from optivoyage_api.settings import Settings

router = APIRouter(tags=["procurement"])
Context = Annotated[PlanningContext, Depends(get_context)]
Cache = Annotated[PlanCache, Depends(get_plan_cache)]


def _saved_plan(cache: PlanCache, plan_id: str) -> SavedPlan:
    saved = cache.get_with_provenance(plan_id)
    if saved is None:
        raise ProblemError(404, "Not Found", f"Unknown plan: {plan_id}")
    return saved


def _cutoff(context: PlanningContext, provenance: ReportProvenance | None) -> tuple[date, bool]:
    store = context.store
    if provenance is None:
        return week_start(store.config.as_of).date(), True
    same_dataset = (
        provenance.dataset == store.config.name
        and provenance.as_of == store.config.as_of
        and (
            provenance.dataset_hash == store.path.name
            if provenance.dataset_hash is not None
            else provenance.dataset_generated_at
            == datetime.fromisoformat(str(store.manifest["generated_at"]))
        )
    )
    return week_start(provenance.as_of).date(), same_dataset


@router.get(
    "/calendar",
    operation_id="getProcurementCalendar",
    response_model=ProcurementCalendar,
    responses=problem_responses(404, 422),
)
def get_calendar(
    context: Context,
    cache: Cache,
    request: Request,
    plan_id: str | None = None,
    destination_id: str | None = None,
    supplier_id: str | None = None,
    from_week: Annotated[Monday | None, Query(alias="from")] = None,
    to_week: Annotated[Monday | None, Query(alias="to")] = None,
    kinds: Annotated[list[CalendarKind] | None, Query()] = None,
) -> ProcurementCalendar:
    """Read procurement milestones and demand projections within an inclusive Monday window."""
    plan, provenance = _saved_plan(cache, plan_id) if plan_id is not None else (None, None)
    as_of, catalog_matches = _cutoff(context, provenance)
    if catalog_matches:
        horizon_end = week_start(context.store.config.horizon_end).date()
    else:
        assert plan is not None
        assert provenance is not None
        horizon_end = (
            week_start(provenance.horizon_end).date()
            if provenance.horizon_end is not None
            else plan.request.horizon_end
            or max((line.travel_week for line in plan.lines), default=as_of)
        )
    start, end = from_week or as_of, to_week or horizon_end
    if start > end:
        raise ProblemError(422, "Invalid calendar window", "'from' must be on or before 'to'.")
    settings: Settings = request.app.state.settings
    return build_calendar(
        context,
        CalendarQuery(
            as_of,
            start,
            end,
            frozenset(kinds or CalendarKind),
            destination_id,
            supplier_id,
            context.store.config.as_of,
        ),
        settings.timezone,
        plan,
        catalog_matches=catalog_matches,
    )


@router.get(
    "/plans/{plan_id}/financials",
    operation_id="getPlanFinancials",
    response_model=PlanFinancials,
    responses=problem_responses(404),
)
def get_plan_financials(
    plan_id: str, cache: Cache, context: Context, sessions: Sessions
) -> PlanFinancials:
    """Read reconciled INR projections and a compatible point-in-time session ledger."""
    plan, provenance = _saved_plan(cache, plan_id)
    as_of, catalog_matches = _cutoff(context, provenance)
    terms = (
        {
            str(row.supplier_id): PaymentTerms(row.payment_terms)
            for row in context.suppliers.itertuples(index=False)
        }
        if catalog_matches
        else {}
    )
    ledger, reason = (
        sessions.plan_ledger(plan_id, as_of)
        if catalog_matches
        else (
            None,
            "The original plan dataset is unavailable for reading a linked session.",
        )
    )
    return build_financials(plan, as_of, terms, ledger, reason)
