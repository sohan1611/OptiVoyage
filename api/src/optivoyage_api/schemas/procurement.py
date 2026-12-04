"""Point-in-time procurement calendar and financial projection contracts."""

import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field

from optivoyage.domain.enums import PaymentTerms
from optivoyage.domain.time import DeadlineStatus
from optivoyage_api.schemas.models import ORDER_DEADLINE_DESCRIPTION


class CalendarKind(StrEnum):
    """Sources of procurement calendar milestones."""

    PURCHASE_WINDOW = "purchase_window"
    QUOTE_EXPIRY = "quote_expiry"
    RELEASE_DEADLINE = "release_deadline"
    MARKDOWN = "markdown"
    EVENT = "event"
    DEMAND_PEAK = "demand_peak"


class CalendarItem(BaseModel):
    """A dated procurement milestone or weekly forecast signal."""

    id: str
    kind: CalendarKind
    week: datetime.date
    date: datetime.date | None
    title: str
    detail: str
    destination_id: str | None = None
    supplier_id: str | None = None
    product_id: str | None = None
    plan_id: str | None = None
    offer_id: str | None = None
    order_deadline: datetime.date | None = Field(None, description=ORDER_DEADLINE_DESCRIPTION)
    deadline_status: DeadlineStatus | None = None
    status: Literal["upcoming", "due_soon", "expired", "stale"]
    basis: Literal["observed", "catalog", "projected"]
    link: str


class CalendarWeek(BaseModel):
    """A Monday and its projected sum of item median demand in units, when available."""

    week: datetime.date
    demand_index: float | None = None


class ProcurementCalendar(BaseModel):
    """Inclusive calendar window and date-ordered milestones at a decision cutoff."""

    as_of: datetime.date
    timezone: str
    from_week: datetime.date = Field(serialization_alias="from")
    to_week: datetime.date = Field(serialization_alias="to")
    items: list[CalendarItem]
    weeks: list[CalendarWeek]
    truncated: bool


class FinancialSummary(BaseModel):
    """Saved plan amounts in INR, with salvage already included in expected revenue."""

    budget: float
    committed_capital: float
    remaining_budget: float
    expected_revenue: float
    expected_cost: float
    expected_refunds: float | None
    expected_salvage: float | None
    expected_profit: float


class FinancialReconciliation(BaseModel):
    """Bridge between saved nominal revenue/cost and saved expected profit, in INR."""

    identity: str
    basis_adjustment: float
    basis_adjustment_reason: str | None
    difference: float


class FinancialPayment(BaseModel):
    """Projected acquisition amount in INR for a supplier and due date."""

    due_date: datetime.date | None
    amount: float
    supplier_id: str
    supplier_name: str
    terms: PaymentTerms | None
    reason: str | None


class FinancialCashWeek(BaseModel):
    """Projected INR cash movements and budget balance for a Monday, including reserves."""

    week: datetime.date
    basis: Literal["projected"]
    outflows: float
    unscheduled_outflows: float
    inflows: float
    running_balance: float


class FinancialRealized(BaseModel):
    """Realized INR totals reported by the linked simulation ledger at the cutoff."""

    basis: Literal["realized"]
    session_id: str
    revealed_week: datetime.date
    cost: float
    revenue: float
    profit: float


class PlanFinancials(BaseModel):
    """Projected plan economics and any point-in-time simulation ledger totals."""

    as_of: datetime.date
    currency: Literal["INR"]
    basis: Literal["projected"]
    realized: FinancialRealized | None
    realized_reason: str | None
    summary: FinancialSummary
    reconciliation: FinancialReconciliation
    not_modeled: dict[str, str]
    payments: list[FinancialPayment]
    cash_flow: list[FinancialCashWeek]
