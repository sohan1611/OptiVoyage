"""Bounded operations cache with transactional copy-on-write durable state."""

from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from threading import RLock
from typing import TypeVar, cast

from pydantic import BaseModel, TypeAdapter
from sqlalchemy import Engine, func, or_, select, update
from sqlalchemy.orm import Session

from optivoyage.data.store import DatasetStore
from optivoyage.ops.models import (
    AdvanceRequest,
    PickupSeries,
    Record,
    SimActionRequest,
    SimAlert,
    SimEvent,
    SimSessionRequest,
    monday,
)
from optivoyage.ops.session import OpsSession
from optivoyage.pipeline.planning import PlanLine
from optivoyage.pricing.response import DEFAULT_PRICE_EXTRAPOLATION, PriceExtrapolation
from optivoyage_api.db.models import Plan
from optivoyage_api.db.models import SimSession as SessionRecord
from optivoyage_api.errors import ProblemError
from optivoyage_api.schemas.m4 import InventoryLedger, SimActionResult, SimSession
from optivoyage_api.security.identity import current, visible
from optivoyage_api.services import audit
from optivoyage_api.services.jobs import request_fingerprint
from optivoyage_api.services.plans import PlanCache

T = TypeVar("T")
Mutation = TypeVar("Mutation", bound=BaseModel)


@dataclass(frozen=True, slots=True)
class _Replay:
    fingerprint: str
    result: dict[str, object]


@dataclass(slots=True)
class _StoredSession:
    engine: OpsSession
    replays: dict[str, _Replay] = field(default_factory=dict)

    def summary(self) -> SimSession:
        """Read the engine summary at the committed public revision."""
        return SimSession.model_validate(self.engine.summary().to_dict())

    def to_dict(self) -> dict[str, object]:
        """Persist the engine snapshot and mutation receipts together."""
        return {
            **self.engine.to_dict(),
            "replays": {
                key: {"fingerprint": replay.fingerprint, "result": replay.result}
                for key, replay in self.replays.items()
            },
        }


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
        self._cache: OrderedDict[str, _StoredSession] = OrderedDict()
        self._owners: dict[str, str | None] = {}
        self._lock = RLock()

    def _retain(self, value: _StoredSession, owner: str | None) -> None:
        identifier = value.engine.summary().session_id
        self._cache[identifier] = value
        self._owners[identifier] = owner
        self._cache.move_to_end(identifier)
        while len(self._cache) > self.capacity:
            evicted, _ = self._cache.popitem(last=False)
            self._owners.pop(evicted, None)

    def _load(self, identifier: str, *, fresh: bool = False) -> _StoredSession:
        unknown = ProblemError(404, "Not Found", f"Unknown simulation session: {identifier}")
        if not fresh and identifier in self._cache:
            if not visible(self._owners.get(identifier)):
                raise unknown
            self._cache.move_to_end(identifier)
            return self._cache[identifier]
        with Session(self.engine) as session:
            record = session.get(SessionRecord, identifier)
            if record is None or not visible(record.tenant_id):
                raise unknown
            owner = record.tenant_id
            state = record.state
            if state.get("plan_budget") is None:
                plan = session.get(Plan, record.plan_id)
                if plan is None:
                    raise RuntimeError("Session has no originating plan budget")
                state = {**state, "plan_budget": plan.budget}
            replays = cast(dict[str, dict[str, object]], state.get("replays", {}))
            value = _StoredSession(
                OpsSession.from_dict(state, self.store),
                {
                    key: _Replay(
                        str(receipt["fingerprint"]), cast(dict[str, object], receipt["result"])
                    )
                    for key, receipt in replays.items()
                },
            )
        self._retain(value, owner)
        return value

    def _persist(
        self, value: _StoredSession, action: str, previous_revision: int | None = None
    ) -> None:
        summary, now = value.summary(), datetime.now(UTC)
        with audit.transaction(self.engine) as session:
            if action == "create":
                session.add(
                    SessionRecord(
                        session_id=summary.session_id,
                        plan_id=summary.plan_id,
                        created_at=now,
                        state=value.to_dict(),
                        tenant_id=current().tenant,
                    )
                )
            else:
                persisted = session.execute(
                    update(SessionRecord)
                    .where(
                        SessionRecord.session_id == summary.session_id,
                        func.coalesce(SessionRecord.state["revision"].as_integer(), 0)
                        == previous_revision,
                    )
                    .values(state=value.to_dict())
                    .returning(SessionRecord.session_id)
                ).scalar_one_or_none()
                if persisted is None:
                    self._cache.pop(summary.session_id, None)
                    raise ProblemError(
                        409, "Conflict", "expected_version is stale; reload the session and retry"
                    )
            audit.record(
                session,
                action,
                "sim_session",
                summary.session_id,
                {"current_week": summary.current_week.isoformat()},
                at=now,
            )
        self._retain(value, current().tenant)

    def create(self, request: SimSessionRequest, plans: PlanCache) -> SimSession:
        """Create from durable plan lines; identical requests resume the existing session."""
        plan = plans.get(request.plan_id)
        if plan is None:
            raise ProblemError(404, "Not Found", f"Unknown plan: {request.plan_id}")
        lines = TypeAdapter(list[PlanLine]).validate_python(
            [line.model_dump(exclude={"order_deadline", "deadline_status"}) for line in plan.lines]
        )
        try:
            value = OpsSession(
                self.store,
                lines,
                request,
                price_extrapolation=self._price_extrapolation,
                plan_budget=plan.metrics.budget,
            )
        except ValueError as exc:
            raise ProblemError(422, "Invalid session", str(exc)) from exc
        with self._lock:
            stored = _StoredSession(value)
            identifier = value.summary().session_id
            with Session(self.engine) as session:
                exists = session.get(SessionRecord, identifier) is not None
            if exists:
                return self._load(identifier, fresh=True).summary()
            self._persist(stored, "create")
            return stored.summary()

    def _read(self, identifier: str, operation: Callable[[OpsSession], T]) -> T:
        with self._lock:
            return operation(self._load(identifier).engine)

    def _mutate(
        self,
        identifier: str,
        action: str,
        operation: Callable[[OpsSession], Record],
        result_model: type[Mutation],
        *,
        expected_version: int | None,
        key: str | None,
        payload: dict[str, object],
        dry_run: bool = False,
    ) -> Mutation:
        receipt_key = (
            request_fingerprint([action, key]) if key is not None and not dry_run else None
        )
        fingerprint = request_fingerprint(payload) if receipt_key is not None else None
        with self._lock:
            current = self._load(identifier, fresh=True)
            replay = current.replays.get(receipt_key) if receipt_key is not None else None
            if replay is not None:
                if replay.fingerprint != fingerprint:
                    raise ProblemError(
                        409, "Conflict", "Idempotency-Key already used with a different request"
                    )
                return result_model.model_validate(replay.result)
            if expected_version is not None and current.engine.revision != expected_version:
                raise ProblemError(
                    409,
                    "Conflict",
                    f"expected_version {expected_version} is stale; current version is {current.engine.revision}",
                )
            engine = OpsSession.from_dict(current.engine.to_dict(), self.store)
            result = result_model.model_validate(operation(engine).to_dict())
            if not dry_run:
                stored = _StoredSession(engine, current.replays.copy())
                if receipt_key is not None and fingerprint is not None:
                    stored.replays[receipt_key] = _Replay(
                        fingerprint, result.model_dump(mode="json")
                    )
                try:
                    self._persist(stored, action, current.engine.revision)
                except ProblemError:
                    latest = self._load(identifier, fresh=True)
                    replay = latest.replays.get(receipt_key) if receipt_key is not None else None
                    if replay is not None and replay.fingerprint == fingerprint:
                        return result_model.model_validate(replay.result)
                    raise
            return result

    def get(self, identifier: str) -> SimSession:
        """Return an immutable current summary in INR and ISO weeks."""
        with self._lock:
            return self._load(identifier, fresh=True).summary()

    def status_with_open_alerts(self, identifier: str) -> tuple[SimSession, list[SimAlert]]:
        """Read KPIs and priority-ordered open alerts from the same session version."""
        with self._lock:
            stored = self._load(identifier, fresh=True)
            return stored.summary(), [
                alert for alert in stored.engine.prioritized_alerts() if alert.status == "open"
            ]

    def advance(self, identifier: str, request: AdvanceRequest, key: str | None) -> SimSession:
        """Advance by validated weekly steps; reject attempts to advance a finished session."""

        def operation(value: OpsSession) -> Record:
            if value.summary().status == "finished":
                raise ProblemError(409, "Conflict", "Simulation session already finished")
            return value.advance(request)

        return self._mutate(
            identifier,
            "advance",
            operation,
            SimSession,
            expected_version=request.expected_version,
            key=key,
            payload=request.to_dict(),
        )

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
        """Return open signals ordered by priority, followed by closed alerts."""
        return self._read(identifier, lambda value: value.prioritized_alerts())

    def timeline(self, identifier: str) -> tuple[SimEvent, ...]:
        """Return immutable events in simulation creation order."""
        return self._read(identifier, lambda value: value.events)

    def ledger(self, identifier: str) -> InventoryLedger:
        """Read a fresh session revision and its append-only inventory movements atomically."""
        with self._lock:
            return InventoryLedger.model_validate(
                self._load(identifier, fresh=True).engine.ledger()
            )

    def plan_ledger(self, plan_id: str, as_of: date) -> tuple[InventoryLedger | None, str | None]:
        """Read the latest visible ledger snapshot with no revealed week beyond the cutoff."""
        linked = select(SessionRecord).where(
            SessionRecord.plan_id == plan_id,
            or_(SessionRecord.tenant_id.is_(None), SessionRecord.tenant_id == current().tenant),
        )
        with Session(self.engine) as session:
            record = session.scalar(
                linked.where(
                    SessionRecord.state["dataset"].as_string() == self.store.path.name,
                    SessionRecord.state["revealed_week"].as_string() <= as_of.isoformat(),
                )
                .order_by(SessionRecord.created_at.desc(), SessionRecord.session_id)
                .limit(1)
            )
            if record is None:
                exists = session.scalar(linked.with_only_columns(SessionRecord.session_id).limit(1))
                reason = (
                    "No linked ledger snapshot is available at the decision cutoff."
                    if exists
                    else "No visible live-ops session is linked to the plan."
                )
                return None, reason
            snapshot = record.state
        engine = OpsSession.from_dict(snapshot, self.store)
        return InventoryLedger.model_validate(engine.ledger()), None

    def apply(
        self,
        identifier: str,
        request: SimActionRequest,
        key: str | None,
    ) -> SimActionResult:
        """Validate alert state and translate rejected engine actions into problem responses."""

        def operation(value: OpsSession) -> Record:
            alert = next((a for a in value.alerts if a.alert_id == request.alert_id), None)
            if alert is None:
                raise ProblemError(404, "Not Found", f"Unknown alert: {request.alert_id}")
            if alert.status != "open" or alert.week != value.summary().current_week:
                raise ProblemError(
                    409, "Conflict", "Alert already resolved or from a previous week"
                )
            result = value.apply(request)
            if not (result.applied or result.dry_run):
                raise ProblemError(422, "Invalid action", result.message)
            return result

        return self._mutate(
            identifier,
            "action",
            operation,
            SimActionResult,
            expected_version=request.expected_version,
            key=key,
            dry_run=request.dry_run,
            payload={**request.to_dict(), "parameters": request.parameters or {}},
        )
