"""Procurement orders, approvals, the tenant's audit trail and the caller's identity."""

from typing import Annotated, cast

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from optivoyage_api.db.models import AuditLog
from optivoyage_api.errors import ProblemError, problem_responses
from optivoyage_api.routers.planning import Cache
from optivoyage_api.schemas.models import IdempotencyKey
from optivoyage_api.schemas.orders import (
    AuditEvent,
    AuditTrail,
    Me,
    OrderDraftRequest,
    OrderList,
    OrderState,
    OrderTransition,
    PurchaseOrder,
)
from optivoyage_api.security.identity import allow, current
from optivoyage_api.services import audit
from optivoyage_api.services.orders import OrderStore
from optivoyage_api.settings import Settings

router = APIRouter(tags=["orders"])


def _orders(request: Request) -> OrderStore:
    store = getattr(request.app.state, "orders", None)
    if store is None:
        raise ProblemError(503, "Service Unavailable", "No dataset has been bootstrapped yet")
    return cast(OrderStore, store)


Orders = Annotated[OrderStore, Depends(_orders)]
Draft = Depends(allow("order:draft"))
Approve = Depends(allow("order:approve"))
OrderErrors = problem_responses(403, 404, 409, 422)


@router.get("/me", response_model=Me, operation_id="getMe", responses=problem_responses(401))
def get_me(request: Request) -> Me:
    """Return the caller's sign-in state, permissions and the approval threshold."""
    settings = cast(Settings, request.app.state.settings)
    principal = current()
    return Me(
        tenant=principal.tenant,
        user=principal.user,
        role=principal.role,
        permissions=sorted(principal.permissions),
        auth_mode=settings.auth_mode,
        signed_in=principal.mode != "off",
        sign_in_methods=principal.sign_in_methods,
        email=principal.email,
        demo_identity=principal.mode == "off",
        approval_threshold_inr=settings.approval_threshold_inr,
    )


@router.post(
    "/orders",
    response_model=OrderList,
    status_code=201,
    operation_id="draftOrders",
    dependencies=[Draft],
    responses=OrderErrors,
)
def draft_orders(
    body: OrderDraftRequest,
    orders: Orders,
    cache: Cache,
    response: Response,
    idempotency_key: IdempotencyKey = None,
) -> OrderList:
    """Draft one order per supplier from a saved plan; replaying a key returns the drafts."""
    plan = cache.get(body.plan_id)
    if plan is None:
        raise ProblemError(404, "Not Found", f"Unknown plan: {body.plan_id}")
    items, replayed = orders.draft(plan, idempotency_key)
    if replayed:
        response.status_code = 200
    return OrderList(items=items)


@router.get("/orders", response_model=OrderList, operation_id="listOrders")
def list_orders(
    orders: Orders, plan_id: str | None = None, state: OrderState | None = None
) -> OrderList:
    """List the tenant's orders, optionally for one plan or state."""
    return OrderList(items=orders.list_orders(plan_id, state))


@router.get(
    "/orders/{order_id}",
    response_model=PurchaseOrder,
    operation_id="getOrder",
    responses=problem_responses(404),
)
def get_order(order_id: str, orders: Orders) -> PurchaseOrder:
    """Return one of the tenant's orders."""
    return orders.get(order_id)


@router.post(
    "/orders/{order_id}/submit",
    response_model=PurchaseOrder,
    operation_id="submitOrder",
    dependencies=[Draft],
    responses=OrderErrors,
)
def submit_order(
    order_id: str, body: OrderTransition, orders: Orders, idempotency_key: IdempotencyKey = None
) -> PurchaseOrder:
    """Submit a draft; below the threshold it is approved automatically."""
    return orders.submit(order_id, body, idempotency_key)


@router.post(
    "/orders/{order_id}/approve",
    response_model=PurchaseOrder,
    operation_id="approveOrder",
    dependencies=[Approve],
    responses=OrderErrors,
)
def approve_order(
    order_id: str, body: OrderTransition, orders: Orders, idempotency_key: IdempotencyKey = None
) -> PurchaseOrder:
    """Approve a pending order (never by its drafter or submitter)."""
    return orders.approve(order_id, body, idempotency_key)


@router.post(
    "/orders/{order_id}/reject",
    response_model=PurchaseOrder,
    operation_id="rejectOrder",
    dependencies=[Approve],
    responses=OrderErrors,
)
def reject_order(order_id: str, body: OrderTransition, orders: Orders) -> PurchaseOrder:
    """Reject a pending order with a reason."""
    return orders.reject(order_id, body)


@router.post(
    "/orders/{order_id}/cancel",
    response_model=PurchaseOrder,
    operation_id="cancelOrder",
    dependencies=[Draft],
    responses=OrderErrors,
)
def cancel_order(order_id: str, body: OrderTransition, orders: Orders) -> PurchaseOrder:
    """Withdraw a draft or pending order."""
    return orders.cancel(order_id, body)


@router.get(
    "/audit",
    response_model=AuditTrail,
    operation_id="getAuditTrail",
    dependencies=[Depends(allow("audit:read"))],
    responses=problem_responses(403),
)
def get_audit_trail(
    request: Request,
    entity: str | None = None,
    entity_id: str | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> AuditTrail:
    """The tenant's newest entries and whether the whole append-only chain verifies."""
    engine = cast(Engine, request.app.state.database)
    with Session(engine) as session:
        verified, legacy = audit.verify(audit.chain(session))
        query = select(AuditLog).where(AuditLog.tenant_id == current().tenant)
        if entity:
            query = query.where(AuditLog.entity == entity)
        if entity_id:
            query = query.where(AuditLog.entity_id == entity_id)
        rows = session.scalars(query.order_by(AuditLog.id.desc()).limit(limit))
        items = [
            AuditEvent(
                id=row.id,
                at=row.at,
                action=row.action,
                entity=row.entity,
                entity_id=row.entity_id,
                actor=row.actor,
                role=row.role,
                payload=row.payload,
                hash=row.hash,
            )
            for row in rows
        ]
    return AuditTrail(verified=verified, legacy_entries=legacy, items=items)
