"""Transport adapters for engine computation and bounded analytical read caches."""

import json
from collections import OrderedDict
from collections.abc import Sequence
from datetime import UTC, date, datetime
from threading import Lock
from uuid import uuid4

from optivoyage.optimize.reasons import ReasonCode
from optivoyage.pipeline.planning import PlanLine as EnginePlanLine
from optivoyage.pipeline.planning import PlanningContext, PlanParameters, PlanResult
from optivoyage.risk.models import StressTest
from optivoyage_api.errors import ProblemError
from optivoyage_api.schemas.analytics import RiskReport, RiskRequest
from optivoyage_api.schemas.models import (
    ConstraintDiagnostic,
    ExcludedOffer,
    PlanAllocation,
    PlanLine,
    PlanMetrics,
    PlanRequest,
    PlanResponse,
    SolverInfo,
)


class ReadCache:
    """Bounded thread-safe cache for immutable analytical payloads, keyed by model version."""

    def __init__(self, capacity: int = 64) -> None:
        self._values: OrderedDict[str, dict[str, object]] = OrderedDict()
        self._lock = Lock()
        self._capacity = capacity

    def get(self, key: str) -> dict[str, object] | None:
        """Return cached JSON-compatible data and refresh its recency."""
        with self._lock:
            result = self._values.get(key)
            if result is not None:
                self._values.move_to_end(key)
            return result

    def put(self, key: str, value: dict[str, object]) -> None:
        """Retain one computed response within the bounded capacity."""
        with self._lock:
            self._values[key] = value
            self._values.move_to_end(key)
            while len(self._values) > self._capacity:
                self._values.popitem(last=False)


def plan_risk(
    body: RiskRequest,
    context: PlanningContext,
    plan: PlanResponse,
    cache: ReadCache,
    stresses: Sequence[StressTest] = (),
) -> RiskReport:
    """Read or simulate INR portfolio risk for a saved plan and fixed simulation inputs."""
    key = json.dumps(
        [
            "risk",
            body.plan_id,
            body.n_scenarios,
            body.seed,
            [stress.stress_id for stress in stresses],
        ]
    )
    result = cache.get(key)
    if result is None:
        lines = [
            EnginePlanLine(
                **line.model_dump(exclude={"reasons", "order_deadline", "deadline_status"}),
                reasons=tuple(ReasonCode(reason.code, reason.label) for reason in line.reasons),
            )
            for line in plan.lines
        ]
        result = context.simulate_risk(
            lines,
            plan_id=plan.plan_id,
            n_scenarios=body.n_scenarios,
            seed=body.seed,
            stresses=stresses,
        )
        cache.put(key, result)
    return RiskReport.model_validate(result)


def validate_destination_ids(context: PlanningContext, ids: list[str] | None, field: str) -> None:
    """Reject input filters containing IDs absent from the active catalog."""
    unknown = set(ids or ()) - set(context.destinations["destination_id"])
    if unknown:
        raise ProblemError(
            422,
            "Invalid destination filter",
            f"{field} contains unknown destination: {min(unknown)}",
        )


def normalized_filters(payload: dict[str, object]) -> dict[str, object]:
    """Canonicalize set-valued filters for equivalent job requests."""
    if payload.get("include_offer_ids") is None:
        payload.pop("include_offer_ids", None)
    for name in ("exclude_offer_ids", "locked_quantities"):
        if not payload.get(name):
            payload.pop(name, None)
    for name in ("destination_ids", "kinds", "include_offer_ids", "exclude_offer_ids"):
        values = payload.get(name)
        if isinstance(values, list):
            payload[name] = sorted(set(values))
    return payload


def parameters(body: PlanRequest) -> PlanParameters:
    """Map validated transport filters to transport-independent INR planning inputs."""
    return PlanParameters(
        budget=body.budget,
        mode=body.mode,
        risk_aversion=body.risk_aversion,
        alpha=body.alpha,
        max_destination_share=body.max_destination_share,
        max_supplier_share=body.max_supplier_share,
        destination_ids=tuple(body.destination_ids) if body.destination_ids is not None else None,
        kinds=tuple(body.kinds) if body.kinds is not None else None,
        horizon_start=body.horizon_start,
        horizon_end=body.horizon_end,
        include_offer_ids=tuple(body.include_offer_ids)
        if body.include_offer_ids is not None
        else None,
        exclude_offer_ids=tuple(body.exclude_offer_ids)
        if body.exclude_offer_ids is not None
        else None,
        locked_quantities=body.locked_quantities,
    )


def validate_offer_controls(
    context: PlanningContext, params: PlanParameters, budget_multipliers: Sequence[float] = (1,)
) -> None:
    """Translate engine validation failures before a job or plan is written."""
    try:
        context.validate_offer_controls(params, budget_multipliers=budget_multipliers)
    except ValueError as exc:
        raise ProblemError(422, "Invalid offer controls", str(exc)) from exc


def plan_response(body: PlanRequest, result: PlanResult, as_of: date) -> PlanResponse:
    """Attach resource identity and UTC creation time to a completed engine plan."""
    return PlanResponse(
        plan_id=str(uuid4()),
        created_at=datetime.now(UTC),
        as_of=as_of,
        status_as_of=as_of,
        request=body,
        metrics=PlanMetrics.model_validate(result.metrics),
        allocation=PlanAllocation.model_validate(result.allocation),
        lines=[PlanLine.model_validate(line) for line in result.lines],
        solver=SolverInfo.model_validate(result.solver),
        empty_reason=result.empty_reason,
        constraints=[ConstraintDiagnostic.model_validate(row) for row in result.constraints],
        excluded=[ExcludedOffer.model_validate(row) for row in result.excluded],
    )
