"""Thread-safe bounded storage for completed planning responses."""

from collections import OrderedDict
from datetime import UTC, date, datetime
from threading import Lock
from typing import cast

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from optivoyage_api.db.models import Frontier as FrontierRecord
from optivoyage_api.db.models import Plan, PlanLine
from optivoyage_api.schemas.analytics import Frontier
from optivoyage_api.schemas.models import PlanResponse
from optivoyage_api.security.identity import current, visible
from optivoyage_api.services import audit
from optivoyage_api.services.frontiers import with_plan_diagnostics
from optivoyage_api.services.reporting.data import ReportProvenance

type SavedPlan = tuple[PlanResponse, ReportProvenance | None]


class PlanCache:
    """Least-recently-used plan storage, isolated to one application lifespan."""

    def __init__(
        self,
        capacity: int = 50,
        engine: Engine | None = None,
        *,
        status_as_of: date,
        provenance: ReportProvenance | None = None,
    ) -> None:
        self.capacity = capacity
        self.engine = engine
        self._provenance = provenance
        self._status_as_of = status_as_of
        self._plans: OrderedDict[str, SavedPlan] = OrderedDict()
        self._owners: dict[str, str | None] = {}
        self._lock = Lock()

    def put(self, plan: PlanResponse) -> None:
        """Commit a header, ordered lines and audit entry atomically, then cache the response."""
        if self.engine is not None:
            with audit.transaction(self.engine) as session:
                self.persist(session, plan)
        response = plan.model_copy(
            update={
                "as_of": self._provenance.as_of if self._provenance is not None else None,
                "status_as_of": self._status_as_of,
            }
        ).classify_deadlines()
        self._retain(response, current().tenant, self._provenance)

    def persist(self, session: Session, plan: PlanResponse) -> None:
        """Write the plan and its audit entry within the caller's transaction."""
        session.add(
            Plan(
                plan_id=plan.plan_id,
                created_at=plan.created_at,
                method=plan.metrics.method,
                budget=plan.metrics.budget,
                spend=plan.metrics.spend,
                expected_profit=plan.metrics.expected_profit,
                request=plan.request.model_dump(mode="json"),
                metrics={
                    **plan.metrics.model_dump(mode="json"),
                    "solver": plan.solver.model_dump(mode="json"),
                    "empty_reason": plan.empty_reason,
                    "constraints": [row.model_dump(mode="json") for row in plan.constraints],
                    "excluded": [row.model_dump(mode="json") for row in plan.excluded],
                    "report_provenance": self._provenance.model_dump(mode="json")
                    if self._provenance is not None
                    else None,
                },
                allocation=plan.allocation.model_dump(mode="json"),
                tenant_id=current().tenant,
            )
        )
        session.flush()
        session.add_all(
            [
                PlanLine(
                    plan_id=plan.plan_id,
                    position=i,
                    line=line.model_dump(
                        mode="json", exclude={"deadline_status", "order_deadline"}
                    ),
                )
                for i, line in enumerate(plan.lines)
            ]
        )
        audit.record(
            session,
            "create",
            "plan",
            plan.plan_id,
            {"method": plan.metrics.method, "lines": len(plan.lines)},
            at=plan.created_at,
        )

    def persist_frontier(
        self, session: Session, frontier: Frontier, plans: list[PlanResponse]
    ) -> None:
        """Write the frontier, its plans and audit entries in the caller's transaction."""
        for plan in plans:
            self.persist(session, plan)
        now = datetime.now(UTC)
        session.add(
            FrontierRecord(
                frontier_id=frontier.frontier_id,
                created_at=now,
                payload=frontier.model_dump(mode="json"),
                tenant_id=current().tenant,
            )
        )
        audit.record(
            session, "create", "frontier", frontier.frontier_id, {"points": len(plans)}, at=now
        )

    def get_frontier(self, frontier_id: str) -> Frontier | None:
        """Read a durable frontier independently of the process's job records."""
        if self.engine is None:
            return None
        with Session(self.engine) as session:
            record = session.get(FrontierRecord, frontier_id)
            if record is None or not visible(record.tenant_id):
                return None
            payload = record.payload
        points = cast(list[dict[str, str]], payload["points"])
        if any("solver" not in point for point in points):
            plans = {}
            for point in points:
                if "solver" not in point:
                    plan = self.get(point["plan_id"])
                    if plan is None:
                        raise ValueError("Saved frontier is missing its linked plan")
                    plans[plan.plan_id] = plan
            payload = with_plan_diagnostics(payload, plans)
        return Frontier.model_validate(payload)

    def _retain(
        self, plan: PlanResponse, owner: str | None, provenance: ReportProvenance | None
    ) -> None:
        with self._lock:
            self._plans[plan.plan_id] = (plan, provenance)
            self._owners[plan.plan_id] = owner
            self._plans.move_to_end(plan.plan_id)
            while len(self._plans) > self.capacity:
                evicted, _ = self._plans.popitem(last=False)
                self._owners.pop(evicted, None)

    def get(self, plan_id: str) -> PlanResponse | None:
        """Read a response and refresh its recency, or return None for an unknown plan."""
        saved = self.get_with_provenance(plan_id)
        return saved[0] if saved is not None else None

    def get_with_provenance(self, plan_id: str) -> SavedPlan | None:
        """Read a visible plan and its saved forecast cutoff, if the plan recorded it."""
        with self._lock:
            saved = self._plans.get(plan_id)
            if saved is not None:
                if not visible(self._owners.get(plan_id)):
                    return None
                self._plans.move_to_end(plan_id)
                return saved
        if self.engine is None:
            return None
        with Session(self.engine) as session:
            header = session.get(Plan, plan_id)
            if header is None or not visible(header.tenant_id):
                return None
            owner = header.tenant_id
            metadata = header.metrics.get("report_provenance")
            provenance = ReportProvenance.model_validate(metadata) if metadata is not None else None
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
                    "as_of": provenance.as_of if provenance is not None else None,
                    "status_as_of": self._status_as_of,
                    "request": header.request,
                    "metrics": header.metrics,
                    **{
                        key: header.metrics[key]
                        for key in ("solver", "empty_reason", "constraints", "excluded")
                        if key in header.metrics
                    },
                    "allocation": header.allocation,
                    "lines": [line.line for line in lines],
                }
            )
        self._retain(plan, owner, provenance)
        return plan, provenance
