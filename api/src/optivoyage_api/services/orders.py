"""Supplier-specific procurement orders with threshold approval and an audit trail."""

import hashlib
from collections.abc import Callable
from datetime import UTC, datetime
from typing import cast
from uuid import uuid4

from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from optivoyage.data.store import DatasetStore
from optivoyage.domain.time import deadline_status, week_start
from optivoyage_api.db.models import Order
from optivoyage_api.errors import ProblemError
from optivoyage_api.schemas.models import PlanResponse
from optivoyage_api.schemas.orders import (
    SUBMISSION_DISABLED,
    OrderLine,
    OrderState,
    OrderTransition,
    PurchaseOrder,
)
from optivoyage_api.security.identity import current
from optivoyage_api.services import audit
from optivoyage_api.services.jobs import request_fingerprint

NOT_MODELED = [
    "Payment schedule and deposit due dates",
    "Supplier cancellation penalties beyond the recorded refund share",
    "Taxes, fees and currency conversion",
]
OPEN = {OrderState.DRAFT, OrderState.PENDING_APPROVAL}


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


class OrderStore:
    """Draft, submit, approve, reject and cancel orders within the caller's tenant."""

    def __init__(self, engine: Engine, store: DatasetStore, threshold: float) -> None:
        self.engine = engine
        self.threshold = threshold
        self.as_of = store.config.as_of
        self.as_of_week = week_start(self.as_of).date()
        suppliers = store.table("suppliers")
        self._terms = {str(row.supplier_id): row for row in suppliers.itertuples(index=False)}

    def _model(self, record: Order) -> PurchaseOrder:
        payload = record.payload
        lines = [OrderLine.model_validate(line) for line in cast(list[object], payload["lines"])]
        # Quote validity is re-evaluated against the dataset clock on every read.
        lines = [
            line.model_copy(
                update={
                    "quote_valid": line.buy_by >= self.as_of_week,
                    "deadline_status": deadline_status(line.order_deadline, self.as_of),
                }
            )
            for line in lines
        ]
        return PurchaseOrder(
            order_id=record.order_id,
            plan_id=record.plan_id,
            supplier_id=record.supplier_id,
            supplier_name=str(payload["supplier_name"]),
            state=OrderState(record.state),
            version=record.version,
            total_inr=record.total,
            approval_threshold_inr=float(cast(float, payload["threshold"])),
            requires_approval=record.total >= float(cast(float, payload["threshold"])),
            lines=lines,
            payment_terms=cast(str | None, payload.get("payment_terms")),
            release_days=cast(int | None, payload.get("release_days")),
            refund_share=cast(float | None, payload.get("refund_share")),
            not_modeled=NOT_MODELED,
            created_by=record.created_by,
            created_at=_utc(record.created_at),
            updated_at=_utc(record.updated_at),
            submitted_by=cast(str | None, payload.get("submitted_by")),
            decided_by=cast(str | None, payload.get("decided_by")),
            decision_note=cast(str | None, payload.get("decision_note")),
            supplier_submission=SUBMISSION_DISABLED,
        )

    def _owned(self, session: Session, order_id: str) -> Order:
        record = session.get(Order, order_id)
        if record is None or record.tenant_id != current().tenant:
            raise ProblemError(404, "Not Found", f"Unknown order: {order_id}")
        return record

    def draft(self, plan: PlanResponse, key: str | None) -> tuple[list[PurchaseOrder], bool]:
        """Create one draft per supplier; a repeated Idempotency-Key replays the drafts."""
        if not plan.lines:
            raise ProblemError(422, "Empty plan", "The plan has no buy lines to order.")
        tenant = current().tenant
        request_hash = hashlib.sha256(plan.plan_id.encode()).hexdigest()
        with audit.transaction(self.engine) as session:
            if key is not None:
                existing = list(
                    session.scalars(
                        select(Order)
                        .where(Order.tenant_id == tenant, Order.idempotency_key == key)
                        .order_by(Order.supplier_id)
                    )
                )
                if existing:
                    if any(record.request_hash != request_hash for record in existing):
                        raise ProblemError(
                            409, "Conflict", "Idempotency-Key already used with a different plan"
                        )
                    return [self._model(record) for record in existing], True
            now = datetime.now(UTC)
            created: list[Order] = []
            for supplier_id in sorted({line.supplier_id for line in plan.lines}):
                lines = [
                    OrderLine(
                        line_id=line.line_id,
                        offer_id=line.offer_id,
                        product_id=line.product_id,
                        product_name=line.product_name,
                        kind=line.kind,
                        destination_id=line.destination_id,
                        travel_week=line.travel_week,
                        quantity=line.quantity,
                        unit_cost=line.unit_cost,
                        line_total=line.quantity * line.unit_cost,
                        buy_by=line.buy_by,
                        quote_valid=line.buy_by >= self.as_of_week,
                    )
                    for line in plan.lines
                    if line.supplier_id == supplier_id
                ]
                terms = self._terms.get(supplier_id)
                total = round(sum(line.line_total for line in lines), 2)
                record = Order(
                    order_id=str(uuid4()),
                    tenant_id=tenant,
                    plan_id=plan.plan_id,
                    supplier_id=supplier_id,
                    state=OrderState.DRAFT.value,
                    version=1,
                    total=total,
                    created_by=current().user,
                    created_at=now,
                    updated_at=now,
                    idempotency_key=key,
                    request_hash=request_hash,
                    payload={
                        "supplier_name": next(
                            line.supplier_name
                            for line in plan.lines
                            if line.supplier_id == supplier_id
                        ),
                        "threshold": self.threshold,
                        "lines": [
                            line.model_dump(
                                mode="json", exclude={"order_deadline", "deadline_status"}
                            )
                            for line in lines
                        ],
                        "payment_terms": str(terms.payment_terms) if terms is not None else None,
                        "release_days": int(terms.release_days) if terms is not None else None,
                        "refund_share": float(terms.refund_share) if terms is not None else None,
                    },
                )
                session.add(record)
                session.flush()
                audit.record(
                    session,
                    "draft",
                    "order",
                    record.order_id,
                    {"plan_id": plan.plan_id, "supplier_id": supplier_id, "total_inr": total},
                    at=now,
                )
                created.append(record)
            return [self._model(record) for record in created], False

    def list_orders(self, plan_id: str | None, state: OrderState | None) -> list[PurchaseOrder]:
        with Session(self.engine) as session:
            query = select(Order).where(Order.tenant_id == current().tenant)
            if plan_id:
                query = query.where(Order.plan_id == plan_id)
            if state:
                query = query.where(Order.state == state.value)
            records = session.scalars(query.order_by(Order.created_at.desc(), Order.supplier_id))
            return [self._model(record) for record in records]

    def get(self, order_id: str) -> PurchaseOrder:
        with Session(self.engine) as session:
            return self._model(self._owned(session, order_id))

    def _transition(
        self,
        order_id: str,
        body: OrderTransition,
        allowed: set[OrderState],
        action: str,
        decide: Callable[[Order, PurchaseOrder], tuple[OrderState, dict[str, object]]],
        key: str | None = None,
    ) -> PurchaseOrder:
        with audit.transaction(self.engine) as session:
            record = self._owned(session, order_id)
            order = self._model(record)
            replays = cast(dict[str, dict[str, object]], record.payload.get("transition_keys", {}))
            scope = f"{action}:{key}" if key is not None else None
            fingerprint = request_fingerprint([current().user, body.model_dump(mode="json")])
            if scope is not None and (replay := replays.get(scope)) is not None:
                if replay["fingerprint"] != fingerprint:
                    raise ProblemError(
                        409, "Conflict", "Idempotency-Key already used with a different request"
                    )
                response = PurchaseOrder.model_validate(replay["result"])
                return response.model_copy(update={"lines": order.lines})
            if body.expected_version is not None and body.expected_version != record.version:
                raise ProblemError(
                    409, "Conflict", "expected_version is stale; reload the order and retry"
                )
            if order.state not in allowed:
                raise ProblemError(
                    409, "Conflict", f"Cannot {action} an order that is {order.state.value}."
                )
            state, changes = decide(record, order)
            now = datetime.now(UTC)
            if scope is not None:
                result = order.model_copy(
                    update={
                        **changes,
                        "state": state,
                        "version": order.version + 1,
                        "updated_at": now,
                    }
                )
                snapshot = result.model_dump(mode="json", exclude={"lines"})
                snapshot["lines"] = record.payload["lines"]
                changes["transition_keys"] = {
                    **replays,
                    scope: {"fingerprint": fingerprint, "result": snapshot},
                }
            updated = session.execute(
                update(Order)
                .where(Order.order_id == order_id, Order.version == record.version)
                .values(
                    state=state.value,
                    version=record.version + 1,
                    updated_at=now,
                    payload={**record.payload, **changes},
                )
                .returning(Order.order_id)
            ).scalar_one_or_none()
            if updated is None:
                raise ProblemError(409, "Conflict", "The order changed; reload it and retry")
            audit.record(
                session,
                action,
                "order",
                order_id,
                {"from": order.state.value, "to": state.value, "note": body.note},
                at=now,
            )
            session.flush()
            session.expire(record)
            return self._model(self._owned(session, order_id))

    def _require_valid_quotes(self, order: PurchaseOrder) -> None:
        expired = [line for line in order.lines if not line.quote_valid]
        if expired:
            raise ProblemError(
                409,
                "Quote expired",
                f"{len(expired)} line(s) have offers that expired before "
                f"{self.as_of_week.isoformat()}; draft again from a fresh plan.",
            )

    def submit(self, order_id: str, body: OrderTransition, key: str | None = None) -> PurchaseOrder:
        """Submit a draft: approved automatically below the threshold, else sent for approval."""

        def decide(record: Order, order: PurchaseOrder) -> tuple[OrderState, dict[str, object]]:
            self._require_valid_quotes(order)
            user = current().user
            if not order.requires_approval:
                return OrderState.APPROVED, {
                    "submitted_by": user,
                    "decided_by": "automatic (below approval threshold)",
                    "decision_note": body.note,
                }
            return OrderState.PENDING_APPROVAL, {"submitted_by": user, "decision_note": body.note}

        return self._transition(order_id, body, {OrderState.DRAFT}, "submit", decide, key)

    def approve(
        self, order_id: str, body: OrderTransition, key: str | None = None
    ) -> PurchaseOrder:
        """Approve a pending order; the drafter or submitter can never approve it."""

        def decide(record: Order, order: PurchaseOrder) -> tuple[OrderState, dict[str, object]]:
            user = current().user
            if user in {order.created_by, order.submitted_by}:
                raise ProblemError(
                    403,
                    "Separation of duties",
                    "The person who drafted or submitted an order cannot approve it.",
                )
            self._require_valid_quotes(order)
            return OrderState.APPROVED, {"decided_by": user, "decision_note": body.note}

        return self._transition(
            order_id, body, {OrderState.PENDING_APPROVAL}, "approve", decide, key
        )

    def reject(self, order_id: str, body: OrderTransition) -> PurchaseOrder:
        """Reject a pending order with a required reason."""
        if not (body.note and body.note.strip()):
            raise ProblemError(422, "Reason required", "Give a reason for rejecting the order.")

        def decide(record: Order, order: PurchaseOrder) -> tuple[OrderState, dict[str, object]]:
            return OrderState.REJECTED, {"decided_by": current().user, "decision_note": body.note}

        return self._transition(order_id, body, {OrderState.PENDING_APPROVAL}, "reject", decide)

    def cancel(self, order_id: str, body: OrderTransition) -> PurchaseOrder:
        """Withdraw a draft or pending order."""

        def decide(record: Order, order: PurchaseOrder) -> tuple[OrderState, dict[str, object]]:
            return OrderState.CANCELED, {"decision_note": body.note}

        return self._transition(order_id, body, OPEN, "cancel", decide)
