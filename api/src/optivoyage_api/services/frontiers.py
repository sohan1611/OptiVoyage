"""Transport adapter shared by live and build-time frontier computation."""

from dataclasses import asdict
from typing import cast
from uuid import uuid4

from pydantic import BaseModel, ValidationInfo, model_validator

from optivoyage.pipeline.planning import PlanningContext, PlanParameters
from optivoyage_api.schemas.analytics import Frontier, FrontierPoint, FrontierRequest
from optivoyage_api.schemas.models import PlanRequest, PlanResponse
from optivoyage_api.services.analytics import parameters, plan_response
from optivoyage_api.services.jobs import Progress


class FrontierBundle(BaseModel):
    """A frontier and every retrievable plan referenced by its points."""

    frontier: Frontier
    plans: list[PlanResponse]

    @model_validator(mode="before")
    @classmethod
    def legacy_points(cls, value: object, info: ValidationInfo) -> object:
        """Recover older baked frontier diagnostics from their linked plans."""
        if not isinstance(value, dict) or not isinstance(value.get("frontier"), dict):
            return value
        frontier = value["frontier"]
        if all("solver" in point for point in frontier.get("points", [])):
            return value
        plans = [PlanResponse.model_validate(row, context=info.context) for row in value["plans"]]
        return {**value, "frontier": with_plan_diagnostics(frontier, {p.plan_id: p for p in plans})}


def with_plan_diagnostics(
    frontier: dict[str, object], plans: dict[str, PlanResponse]
) -> dict[str, object]:
    """Fill missing legacy point diagnostics from saved and validated linked plans."""
    points = cast(list[dict[str, object]], frontier["points"])
    return {
        **frontier,
        "points": [
            point
            if "solver" in point
            else {
                **point,
                "solver": plans[str(point["plan_id"])].solver,
                "empty_reason": plans[str(point["plan_id"])].empty_reason,
            }
            for point in points
        ],
    }


def frontier_parameters(body: FrontierRequest) -> PlanParameters:
    """Translate the shared filters and offer controls for every frontier point."""
    base = PlanRequest.model_validate(
        {**body.model_dump(exclude={"risk_aversions", "budget_multipliers"}), "mode": "exact"}
    )
    return parameters(base)


def compute_frontier(
    context: PlanningContext, body: FrontierRequest, seed: int, progress: Progress
) -> FrontierBundle:
    """Compute the requested INR budget/risk points with the normal engine and response mapping."""
    points, knee = context.frontier(
        frontier_parameters(body),
        risk_aversions=tuple(body.risk_aversions),
        budget_multipliers=tuple(body.budget_multipliers)
        if body.budget_multipliers is not None
        else (1,),
        seed=seed,
        progress=progress,
    )
    plans = [
        plan_response(
            PlanRequest.model_validate(asdict(params)), result, context.store.config.as_of
        )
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
                    solver=plan.solver,
                    empty_reason=plan.empty_reason,
                )
                for plan in plans
            ],
        ),
        plans=plans,
    )
