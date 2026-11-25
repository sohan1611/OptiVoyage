"""Transport adapter shared by live and build-time frontier computation."""

from dataclasses import asdict
from typing import cast
from uuid import uuid4

from pydantic import BaseModel

from optivoyage.pipeline.planning import PlanningContext
from optivoyage_api.schemas.analytics import Frontier, FrontierPoint, FrontierRequest
from optivoyage_api.schemas.models import PlanRequest, PlanResponse
from optivoyage_api.services.analytics import parameters, plan_response
from optivoyage_api.services.jobs import Progress


class FrontierBundle(BaseModel):
    """A frontier and every retrievable plan referenced by its points."""

    frontier: Frontier
    plans: list[PlanResponse]


def compute_frontier(
    context: PlanningContext, body: FrontierRequest, seed: int, progress: Progress
) -> FrontierBundle:
    """Compute the requested INR budget/risk points with the normal engine and response mapping."""
    base = PlanRequest.model_validate(
        {**body.model_dump(exclude={"risk_aversions", "budget_multipliers"}), "mode": "exact"}
    )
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
    return FrontierBundle(
        frontier=Frontier(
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
        ),
        plans=plans,
    )
