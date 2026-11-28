"""Bounded operations cache with transactional copy-on-write durable state."""

from collections import OrderedDict
from collections.abc import Callable
from datetime import UTC, date, datetime
from threading import RLock
from typing import TypeVar

from pydantic import TypeAdapter
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from optivoyage.data.store import DatasetStore
from optivoyage.ops.models import (
    AdvanceRequest,
    PickupSeries,
    SimActionRequest,
    SimActionResult,
    SimAlert,
    SimEvent,
    SimSession,
    SimSessionRequest,
    monday,
)
from optivoyage.ops.session import OpsSession
from optivoyage.pipeline.planning import PlanLine
from optivoyage.pricing.response import DEFAULT_PRICE_EXTRAPOLATION, PriceExtrapolation
from optivoyage_api.db.models import AuditLog
from optivoyage_api.db.models import SimSession as SessionRecord
from optivoyage_api.errors import ProblemError
from optivoyage_api.services.plans import PlanCache

T = TypeVar("T")


class SessionStore:
    """Serialize mutations within one application; cache only successfully committed state."""

    def __init__(
        self,
        engine: Engine,
        store: DatasetStore,
        capacity: int = 50,
        *,
        price_extrapolation: PriceExtrapolation = DEFAULT_PRICE_EXTRAPOLATION,
    ) -> None:
        self.engine, self.store, self.capacity = engine, store, capacity
        self._price_extrapolation = price_extrapolation
        self._cache: OrderedDict[str, OpsSession] = OrderedDict()
        self._lock = RLock()

    def _retain(self, value: OpsSession) -> None:
        identifier = value.summary().session_id
        self._cache[identifier] = value
        self._cache.move_to_end(identifier)
        while len(self._cache) > self.capacity:
            self._cache.popitem(last=False)

    def _load(self, identifier: str) -> OpsSession:
        if identifier in self._cache:
            self._cache.move_to_end(identifier)
            return self._cache[identifier]
        with Session(self.engine) as session:
            record = session.get(SessionRecord, identifier)
            if record is None:
                raise ProblemError(404, "Not Found", f"Unknown simulation session: {identifier}")
            value = OpsSession.from_dict(record.state, self.store)
        self._retain(value)
        return value

    def _persist(self, value: OpsSession, action: str) -> None:
        summary, now = value.summary(), datetime.now(UTC)
        with Session(self.engine) as session, session.begin():
            record = session.get(SessionRecord, summary.session_id)
            if record is None:
                session.add(
                    SessionRecord(
                        session_id=summary.session_id,
                        plan_id=summary.plan_id,
                        created_at=now,
                        state=value.to_dict(),
                    )
                )
            else:
                record.state = value.to_dict()
            session.add(
                AuditLog(
                    at=now,
                    action=action,
                    entity="sim_session",
                    entity_id=summary.session_id,
                    payload={"current_week": summary.current_week.isoformat()},
                )
            )
        self._retain(value)

    def create(self, request: SimSessionRequest, plans: PlanCache) -> SimSession:
        """Create from durable plan lines; identical requests resume the existing session."""
        plan = plans.get(request.plan_id)
        if plan is None:
            raise ProblemError(404, "Not Found", f"Unknown plan: {request.plan_id}")
        lines = TypeAdapter(list[PlanLine]).validate_python(
            [line.model_dump() for line in plan.lines]
        )
        try:
            value = OpsSession(
                self.store, lines, request, price_extrapolation=self._price_extrapolation
            )
        except ValueError as exc:
            raise ProblemError(422, "Invalid session", str(exc)) from exc
        with self._lock:
            identifier = value.summary().session_id
            with Session(self.engine) as session:
                exists = session.get(SessionRecord, identifier) is not None
            if exists:
                return self._load(identifier).summary()
            self._persist(value, "create")
            return value.summary()

    def _read(self, identifier: str, operation: Callable[[OpsSession], T]) -> T:
        with self._lock:
            return operation(self._load(identifier))

    def _mutate(self, identifier: str, action: str, operation: Callable[[OpsSession], T]) -> T:
        with self._lock:
            value = OpsSession.from_dict(self._load(identifier).to_dict(), self.store)
            result = operation(value)
            self._persist(value, action)
            return result

    def get(self, identifier: str) -> SimSession:
        """Return an immutable current summary in INR and ISO weeks."""
        return self._read(identifier, lambda value: value.summary())

    def advance(self, identifier: str, request: AdvanceRequest) -> SimSession:
        """Advance by validated weekly steps; reject attempts to advance a finished session."""

        def operation(value: OpsSession) -> SimSession:
            if value.summary().status == "finished":
                raise ProblemError(409, "Conflict", "Simulation session already finished")
            return value.advance(request)

        return self._mutate(identifier, "advance", operation)

    def pickup(self, identifier: str, product_id: str, travel_week: date) -> PickupSeries:
        """Select the exact product/travel-week line and return its revealed observations."""
        try:
            monday(travel_week)
        except ValueError as exc:
            raise ProblemError(422, "Invalid travel week", str(exc)) from exc

        def operation(value: OpsSession) -> PickupSeries:
            for state in value.line_states:
                if (state.plan.product_id, state.plan.travel_week) == (product_id, travel_week):
                    return value.pickup(state.plan.line_id)
            raise ProblemError(404, "Not Found", "Unknown product or travel week in session")

        return self._read(identifier, operation)

    def alerts(self, identifier: str) -> tuple[SimAlert, ...]:
        """Return immutable current and historical operational signals."""
        return self._read(identifier, lambda value: value.alerts)

    def timeline(self, identifier: str) -> tuple[SimEvent, ...]:
        """Return immutable events in simulation creation order."""
        return self._read(identifier, lambda value: value.events)

    def apply(self, identifier: str, request: SimActionRequest) -> SimActionResult:
        """Validate alert state and translate rejected engine actions into problem responses."""

        def operation(value: OpsSession) -> SimActionResult:
            alert = next((a for a in value.alerts if a.alert_id == request.alert_id), None)
            if alert is None:
                raise ProblemError(404, "Not Found", f"Unknown alert: {request.alert_id}")
            if alert.status != "open" or alert.week != value.summary().current_week:
                raise ProblemError(
                    409, "Conflict", "Alert already resolved or from a previous week"
                )
            result = value.apply(request)
            if not result.applied:
                raise ProblemError(422, "Invalid action", result.message)
            return result

        return self._mutate(identifier, "action", operation)
