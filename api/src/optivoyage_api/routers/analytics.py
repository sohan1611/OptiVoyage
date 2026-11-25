"""Job, frontier, portfolio risk, pricing and purchase-timing endpoints."""

import json
from dataclasses import asdict
from datetime import date
from typing import Annotated, cast
from uuid import uuid4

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
    FrontierPoint,
    FrontierRequest,
    Job,
    JobKind,
    PricingCurve,
    RiskReport,
    RiskRequest,
    StressTest,
    TimingAnalysis,
)
from optivoyage_api.schemas.models import JobAccepted, PlanRequest
from optivoyage_api.services.analytics import ReadCache, parameters, plan_response
from optivoyage_api.services.free_profile import compute, require_paid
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
    responses=problem_responses(404, 422, 503),
)
def create_frontier(
    body: FrontierRequest, context: Context, cache: Cache, jobs: Jobs, request: Request
) -> JobAccepted:
    """Queue risk/budget points after validating destination filters against the catalog."""
    require_paid(request, "Portfolio frontiers", "Run one exact plan at a time instead.")
    if body.destination_ids is not None:
        unknown = set(body.destination_ids) - set(context.destinations["destination_id"])
        if unknown:
            raise ProblemError(404, "Not Found", f"Unknown destination: {sorted(unknown)[0]}")
    base = PlanRequest.model_validate(
        {**body.model_dump(exclude={"risk_aversions", "budget_multipliers"}), "mode": "exact"}
    )
    seed = request.app.state.settings.seed

    def work(progress: Progress) -> Commit:
        points, knee = context.frontier(
            parameters(base),
            risk_aversions=tuple(body.risk_aversions),
            budget_multipliers=tuple(body.budget_multipliers)
            if body.budget_multipliers is not None
            else (1,),
            seed=seed,
            progress=progress,
        )
        plans = [
            plan_response(PlanRequest.model_validate(asdict(params)), result)
            for params, result in points
        ]
        response = Frontier(
            frontier_id=str(uuid4()),
            knee_index=knee,
            points=[
                FrontierPoint(
                    risk_aversion=plan.request.risk_aversion,
                    budget=plan.metrics.budget,
                    spend=plan.metrics.spend,
                    expected_profit=plan.metrics.expected_profit,
                    var_95=cast(float, plan.metrics.var_95),
                    cvar_95=cast(float, plan.metrics.cvar_95),
                    prob_loss=cast(float, plan.metrics.prob_loss),
                    plan_id=plan.plan_id,
                )
                for plan in plans
            ],
        )
        progress(0.95, "Persisting")

        def commit() -> tuple[str, str]:
            cache.put_frontier(response, plans)
            return "frontier", response.frontier_id

        return commit

    return jobs.submit(JobKind.FRONTIER, work)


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
    if request.app.state.settings.profile == "free" and (
        body.n_scenarios > 10_000 or body.stress_ids
    ):
        raise ProblemError(
            503,
            "Free demo limit",
            "Risk simulations support at most 10,000 scenarios without stress overlays on free hosting.",
        )
    with compute(request):
        plan = cache.get(body.plan_id)
        if plan is None:
            raise ProblemError(404, "Not Found", f"Unknown plan: {body.plan_id}")
        catalogue = {stress.stress_id: stress for stress in list_stress_tests()}
        ids = sorted(set(body.stress_ids or []))
        for stress_id in ids:
            if stress_id not in catalogue:
                raise ProblemError(404, "Not Found", f"Unknown stress test: {stress_id}")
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
    product_id: str, travel_week: date, context: PlanningContext, request: Request, kind: str
) -> dict[str, object]:
    if travel_week.weekday() != 0:
        raise ProblemError(422, "Unprocessable Entity", "travel_week must be a Monday")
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
    product_id: ProductId, travel_week: date, context: Context, request: Request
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
    product_id: ProductId, travel_week: date, context: Context, request: Request
) -> TimingAnalysis:
    """Return model-version-cached purchase timing for a horizon Monday."""
    return TimingAnalysis.model_validate(
        _product_analysis(product_id, travel_week, context, request, "timing")
    )
