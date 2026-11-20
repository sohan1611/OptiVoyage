"""Thread-safe bounded storage for completed planning responses."""

from collections import OrderedDict
from datetime import UTC
from threading import Lock

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from optivoyage_api.db.models import AuditLog, Plan, PlanLine
from optivoyage_api.schemas.models import PlanResponse


class PlanCache:
    """Least-recently-used plan storage, isolated to one application lifespan."""

    def __init__(self, capacity: int = 50, engine: Engine | None = None) -> None:
        self.capacity = capacity
        self.engine = engine
        self._plans: OrderedDict[str, PlanResponse] = OrderedDict()
        self._lock = Lock()

    def put(self, plan: PlanResponse) -> None:
        """Commit a header, ordered lines and audit entry atomically, then cache the response."""
        if self.engine is not None:
            with Session(self.engine) as session, session.begin():
                session.add(
                    Plan(
                        plan_id=plan.plan_id,
                        created_at=plan.created_at,
                        method=plan.metrics.method,
                        budget=plan.metrics.budget,
                        spend=plan.metrics.spend,
                        expected_profit=plan.metrics.expected_profit,
                        request=plan.request.model_dump(mode="json"),
                        metrics=plan.metrics.model_dump(mode="json"),
                        allocation=plan.allocation.model_dump(mode="json"),
                    )
                )
                session.flush()
                session.add_all(
                    [
                        PlanLine(
                            plan_id=plan.plan_id, position=i, line=line.model_dump(mode="json")
                        )
                        for i, line in enumerate(plan.lines)
                    ]
                )
                session.add(
                    AuditLog(
                        at=plan.created_at,
                        action="create",
                        entity="plan",
                        entity_id=plan.plan_id,
                        payload={"method": plan.metrics.method, "lines": len(plan.lines)},
                    )
                )
        self._retain(plan)

    def _retain(self, plan: PlanResponse) -> None:
        with self._lock:
            self._plans[plan.plan_id] = plan
            self._plans.move_to_end(plan.plan_id)
            while len(self._plans) > self.capacity:
                self._plans.popitem(last=False)

    def get(self, plan_id: str) -> PlanResponse | None:
        """Read a response and refresh its recency, or return None for an unknown plan."""
        with self._lock:
            plan = self._plans.get(plan_id)
            if plan is not None:
                self._plans.move_to_end(plan_id)
                return plan
        if self.engine is None:
            return None
        with Session(self.engine) as session:
            header = session.get(Plan, plan_id)
            if header is None:
                return None
            created_at = header.created_at
            if created_at.tzinfo is None:
                created_at = created_at.replace(tzinfo=UTC)
            lines = session.scalars(
                select(PlanLine).where(PlanLine.plan_id == plan_id).order_by(PlanLine.position)
            )
            plan = PlanResponse.model_validate(
                {
                    "plan_id": header.plan_id,
                    "created_at": created_at,
                    "request": header.request,
                    "metrics": header.metrics,
                    "allocation": header.allocation,
                    "lines": [line.line for line in lines],
                }
            )
        self._retain(plan)
        return plan
