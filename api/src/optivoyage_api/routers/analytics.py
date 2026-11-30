"""Job, frontier, portfolio risk, pricing and purchase-timing endpoints."""

import json
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Path, Request, Response
from starlette.responses import StreamingResponse

from optivoyage.optimize.reasons import ReasonCode
from optivoyage.pipeline.planning import PlanLine as EnginePlanLine
from optivoyage.pipeline.planning import PlanningContext
from optivoyage.risk.stress import list_stress_tests
from optivoyage_api.dependencies import get_context, get_jobs, get_plan_cache
from optivoyage_api.errors import ProblemError, problem_responses
from optivoyage_api.schemas.analytics import (
    Frontier,
    FrontierRequest,
    Job,
    JobKind,
    PricingCurve,
    RiskReport,
    RiskRequest,
    StressTest,
    TimingAnalysis,
)
from optivoyage_api.schemas.models import IdempotencyKey, JobAccepted, Monday
from optivoyage_api.services.analytics import (
    ReadCache,
    validate_destination_ids,
    validate_offer_controls,
)
from optivoyage_api.services.baked import BakedStore, frontier_key
from optivoyage_api.services.free_profile import compute, restriction_detail
from optivoyage_api.services.frontiers import compute_frontier, frontier_parameters
from optivoyage_api.services.jobs import Commit, JobManager, Progress
from optivoyage_api.services.plans import PlanCache

router = APIRouter()
Context = Annotated[PlanningContext, Depends(get_context)]
Cache = Annotated[PlanCache, Depends(get_plan_cache)]
Jobs = Annotated[JobManager, Depends(get_jobs)]
ResourceId = Annotated[
    str, Path(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
]
ProductId = Annotated[
    str, Path(min_length=1, max_length=200, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
]


@router.get(
    "/jobs/{job_id}",
    response_model=Job,
    operation_id="getJob",
    responses=problem_responses(404, 422),
)
def get_job(job_id: ResourceId, jobs: Jobs) -> Job:
    """Return a retained job's status and durable result reference."""
    return jobs.get(job_id)


@router.delete(
    "/jobs/{job_id}",
    status_code=204,
    operation_id="cancelJob",
    responses=problem_responses(404, 409, 422),
)
def cancel_job(job_id: ResourceId, jobs: Jobs) -> Response:
    """Cooperatively cancel unfinished computation and discard its result."""
    jobs.cancel(job_id)
    return Response(status_code=204)


@router.get(
    "/jobs/{job_id}/events",
    operation_id="getJobEvents",
    response_class=StreamingResponse,
    responses={
        200: {
            "content": {
                "text/event-stream": {
                    "schema": {
                        "type": "string",
                        "x-event-schema": {"$ref": "#/components/schemas/JobEvent"},
                    }
                }
            }
        },
        **problem_responses(404, 422),
    },
)
def job_events(job_id: ResourceId, jobs: Jobs) -> StreamingResponse:
    """Replay the current job state and stream phase events through termination."""
    return StreamingResponse(
        jobs.events(job_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post(
    "/plans/frontier",
    status_code=202,
    response_model=JobAccepted,
    operation_id="createFrontier",
    responses={200: {"model": JobAccepted}, **problem_responses(409, 422, 503)},
)
def create_frontier(
    body: FrontierRequest,
    context: Context,
    cache: Cache,
    jobs: Jobs,
    request: Request,
    response: Response,
    idempotency_key: IdempotencyKey = None,
) -> JobAccepted:
    """Queue risk/budget points after validating destination filters against the catalog."""
    validate_destination_ids(context, body.destination_ids, "destination_ids")
    validate_offer_controls(context, frontier_parameters(body), body.budget_multipliers or (1,))
    baked = (
        cast(BakedStore, request.app.state.baked_store)
        if request.app.state.settings.profile == "free"
        else None
    )
    if baked is not None:
        baked.require_frontier(body)
    seed = request.app.state.settings.seed

    def work(progress: Progress) -> Commit:
        with compute(request):
            if baked is not None:
                progress(0.1, "Reading baked demo frontier")
                bundle = baked.frontier()
            else:
                bundle = compute_frontier(context, body, seed, progress)
        progress(0.95, "Persisting")

        def commit() -> tuple[str, str]:
            cache.put_frontier(bundle.frontier, bundle.plans)
            return "frontier", bundle.frontier.frontier_id

        return commit

    accepted, reused = jobs.submit_request(
        JobKind.FRONTIER, work, [seed, frontier_key(body)], idempotency_key
    )
    if reused:
        response.status_code = 200
    return accepted


@router.get(
    "/plans/frontier/{frontier_id}",
    response_model=Frontier,
    operation_id="getFrontier",
    responses=problem_responses(404, 422),
)
def get_frontier(frontier_id: ResourceId, cache: Cache) -> Frontier:
    """Read a frontier and its plan references from durable storage."""
    response = cache.get_frontier(frontier_id)
    if response is None:
        raise ProblemError(404, "Not Found", f"Unknown frontier: {frontier_id}")
    return response


@router.post(
    "/risk/simulate",
    response_model=RiskReport,
    operation_id="simulateRisk",
    responses=problem_responses(404, 422, 503),
)
def simulate_risk(
    body: RiskRequest, context: Context, cache: Cache, request: Request
) -> RiskReport:
    """Simulate saved plan lines with an explicit seed, cached by all simulation inputs."""
    catalogue = {stress.stress_id: stress for stress in list_stress_tests()}
    ids = sorted(set(body.stress_ids or []))
    for stress_id in ids:
        if stress_id not in catalogue:
            raise ProblemError(
                422,
                "Invalid stress selection",
                f"stress_ids contains unknown stress test: {stress_id}",
            )
    if request.app.state.settings.profile == "free" and (
        body.n_scenarios > 10_000 or body.stress_ids
    ):
        raise ProblemError(
            503,
            "Free demo limit",
            restriction_detail("stress_tests" if ids else "oversized_risk"),
        )
    with compute(request):
        plan = cache.get(body.plan_id)
        if plan is None:
            raise ProblemError(404, "Not Found", f"Unknown plan: {body.plan_id}")
        read_cache = cast(ReadCache, request.app.state.analytics_cache)
        key = json.dumps(["risk", body.plan_id, body.n_scenarios, body.seed, ids])
        result = read_cache.get(key)
        if result is None:
            lines = [
                EnginePlanLine(
                    **line.model_dump(exclude={"reasons"}),
                    reasons=tuple(ReasonCode(reason.code, reason.label) for reason in line.reasons),
                )
                for line in plan.lines
            ]
            result = context.simulate_risk(
                lines,
                plan_id=plan.plan_id,
                n_scenarios=body.n_scenarios,
                seed=body.seed,
                stresses=[catalogue[key] for key in ids],
            )
            read_cache.put(key, result)
        return RiskReport.model_validate(result)


@router.get(
    "/risk/stress-tests",
    response_model=list[StressTest],
    operation_id="listStressTests",
    responses=problem_responses(422),
)
def stress_tests() -> list[StressTest]:
    """Return the named, parameterized stress catalogue from the risk engine."""
    return [StressTest.model_validate(stress.to_dict()) for stress in list_stress_tests()]


def _product_analysis(
    product_id: str, travel_week: Monday, context: PlanningContext, request: Request, kind: str
) -> dict[str, object]:
    read_cache = cast(ReadCache, request.app.state.analytics_cache)
    key = f"{context.model_info()['version']}:{kind}:{product_id}:{travel_week}"
    result = read_cache.get(key)
    if result is None:
        try:
            result = (
                context.pricing_curve(product_id, travel_week)
                if kind == "pricing"
                else context.timing_analysis(product_id, travel_week)
            )
        except (KeyError, ValueError) as exc:
            raise ProblemError(404, "Not Found", "Unknown product or travel week") from exc
        read_cache.put(key, result)
    return result


@router.get(
    "/pricing/{product_id}",
    response_model=PricingCurve,
    operation_id="getPricingCurve",
    responses=problem_responses(404, 422),
)
def pricing(
    product_id: ProductId, travel_week: Monday, context: Context, request: Request
) -> PricingCurve:
    """Return model-version-cached price recommendations for a horizon Monday."""
    return PricingCurve.model_validate(
        _product_analysis(product_id, travel_week, context, request, "pricing")
    )


@router.get(
    "/timing/{product_id}",
    response_model=TimingAnalysis,
    operation_id="getTimingAnalysis",
    responses=problem_responses(404, 422),
)
def timing(
    product_id: ProductId, travel_week: Monday, context: Context, request: Request
) -> TimingAnalysis:
    """Return model-version-cached purchase timing for a horizon Monday."""
    return TimingAnalysis.model_validate(
        _product_analysis(product_id, travel_week, context, request, "timing")
    )
