"""Access application-scoped observed-data planning services."""

from typing import cast

from fastapi import Request

from optivoyage.pipeline.planning import PlanningContext
from optivoyage_api.errors import ProblemError
from optivoyage_api.services.jobs import JobManager
from optivoyage_api.services.plans import PlanCache


def get_context(request: Request) -> PlanningContext:
    """Return the context initialized by lifespan, or a service-unavailable problem."""
    context = getattr(request.app.state, "planning_context", None)
    if context is None:
        raise ProblemError(503, "Service Unavailable", "No dataset has been bootstrapped yet")
    return cast(PlanningContext, context)


def get_plan_cache(request: Request) -> PlanCache:
    """Return the lifespan's isolated, bounded response store."""
    return cast(PlanCache, request.app.state.plan_cache)


def get_jobs(request: Request) -> JobManager:
    """Return the bounded worker service for the current application lifespan."""
    return cast(JobManager, request.app.state.jobs)
