"""Procurement orders, approvals, the audit trail and the caller's identity."""

from datetime import date, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field

from optivoyage.domain.time import DeadlineStatus, order_deadline
from optivoyage_api.schemas.models import ORDER_DEADLINE_DESCRIPTION, ProductKind
from optivoyage_api.security.identity import SignInMethod

SUBMISSION_DISABLED = (
    "Supplier submission is disabled: no authorized supplier integration is connected. "
    "Approved orders are decision records, not purchases."
)


class OrderState(StrEnum):
    """Draft → (submit) → pending_approval or approved → approved/rejected; cancel before."""

    DRAFT = "draft"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELED = "canceled"


class OrderLine(BaseModel):
    """One supplier offer quantity copied from a plan line, priced in INR."""

    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    line_id: str
    offer_id: str
    product_id: str
    product_name: str
    kind: ProductKind
    destination_id: str
    travel_week: date
    quantity: int
    unit_cost: float
    line_total: float
    buy_by: date
    quote_valid: bool = Field(description="False when the offer expired before the as-of week.")
    deadline_status: DeadlineStatus = "upcoming"

    @computed_field(description=ORDER_DEADLINE_DESCRIPTION)  # type: ignore[prop-decorator]
    @property
    def order_deadline(self) -> date:
        """Return the last calendar day on which this weekly quote is orderable."""
        return order_deadline(self.buy_by)


class PurchaseOrder(BaseModel):
    """A supplier-specific draft order with its approval state and contractual terms."""

    order_id: str
    plan_id: str
    supplier_id: str
    supplier_name: str
    state: OrderState
    version: int
    total_inr: float
    approval_threshold_inr: float
    requires_approval: bool
    lines: list[OrderLine]
    payment_terms: str | None
    release_days: int | None
    refund_share: float | None
    not_modeled: list[str]
    created_by: str
    created_at: datetime
    updated_at: datetime
    submitted_by: str | None
    decided_by: str | None
    decision_note: str | None
    supplier_submission: str


class OrderList(BaseModel):
    """Orders visible to the caller's tenant, newest first."""

    items: list[PurchaseOrder]


class OrderDraftRequest(BaseModel):
    """Create one draft order per supplier from a saved plan's lines."""

    plan_id: str = Field(min_length=1, max_length=64)


class OrderTransition(BaseModel):
    """Optimistic concurrency and an optional note (required to reject)."""

    expected_version: int | None = Field(None, ge=1)
    note: str | None = Field(None, max_length=500)


class AuditEvent(BaseModel):
    """One immutable audit entry."""

    id: int
    at: datetime
    action: str
    entity: str
    entity_id: str
    actor: str | None
    role: str | None
    payload: dict[str, object]
    hash: str | None


class AuditTrail(BaseModel):
    """The tenant's entries and whether the full append-only chain verifies."""

    verified: bool
    legacy_entries: int
    items: list[AuditEvent]


class Me(BaseModel):
    """The caller's sign-in state, tenant, role and permissions."""

    tenant: str
    user: str
    role: Literal["buyer", "analyst", "approver", "admin"]
    permissions: list[str]
    auth_mode: Literal["off", "token", "accounts"]
    signed_in: bool
    sign_in_methods: tuple[SignInMethod, ...]
    email: str | None
    demo_identity: bool
    approval_threshold_inr: float
