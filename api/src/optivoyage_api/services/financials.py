"""Reconcile saved plan economics and project weekly inventory cash flows in INR."""

from collections import defaultdict
from datetime import date
from decimal import Decimal
from math import isclose

from optivoyage.domain.enums import PaymentTerms
from optivoyage.domain.time import week_start, weeks_between
from optivoyage_api.schemas.m4 import InventoryLedger
from optivoyage_api.schemas.models import PlanResponse
from optivoyage_api.schemas.procurement import (
    FinancialCashWeek,
    FinancialPayment,
    FinancialRealized,
    FinancialReconciliation,
    FinancialSummary,
    PlanFinancials,
)


def _money(value: float) -> Decimal:
    return Decimal(str(value))


def _aligned_amounts(amounts: list[Decimal], total: float) -> list[float]:
    """Preserve the saved total across positive splits, including float reduction residue."""
    if not amounts:
        return []
    result = [float(amount) for amount in amounts[:-1]]
    return [*result, total - sum(result)]


def _weekly_amounts(amounts: dict[date, Decimal], total: float) -> dict[date, float]:
    weeks = sorted(amounts)
    return dict(zip(weeks, _aligned_amounts([amounts[week] for week in weeks], total), strict=True))


def _payments(plan: PlanResponse, terms: dict[str, PaymentTerms]) -> list[FinancialPayment]:
    amounts: dict[tuple[str, date | None], Decimal] = defaultdict(Decimal)
    names: dict[str, str] = {}
    for line in plan.lines:
        names[line.supplier_id] = line.supplier_name
        due = line.buy_by if terms.get(line.supplier_id) == PaymentTerms.PREPAID else None
        amounts[line.supplier_id, due] += _money(line.spend)
    keys = sorted(amounts, key=lambda key: (key[1] is None, key[1] or date.max, key[0]))
    aligned = _aligned_amounts([amounts[key] for key in keys], plan.metrics.spend)
    reasons = {
        PaymentTerms.DEFERRED: "Deferred payment timing is not modeled by the ledger.",
        None: "Supplier payment terms are unavailable for the plan dataset.",
    }
    return [
        FinancialPayment(
            due_date=due,
            supplier_id=supplier,
            supplier_name=names[supplier],
            terms=terms.get(supplier),
            reason=reasons.get(terms.get(supplier)) if due is None else None,
            amount=amount,
        )
        for (supplier, due), amount in zip(keys, aligned, strict=True)
    ]


def _cash_flow(
    plan: PlanResponse,
    as_of: date,
    payments: list[FinancialPayment],
    line_revenues: list[Decimal],
) -> list[FinancialCashWeek]:
    outflows: dict[date, Decimal] = defaultdict(Decimal)
    inflows: dict[date, Decimal] = defaultdict(Decimal)
    unscheduled = Decimal()
    for payment in payments:
        due_week = week_start(payment.due_date).date() if payment.due_date is not None else as_of
        outflows[due_week] += _money(payment.amount)
        if payment.due_date is None:
            unscheduled += _money(payment.amount)
    for line, revenue in zip(plan.lines, line_revenues, strict=True):
        inflows[week_start(line.travel_week).date()] += revenue

    dues = _weekly_amounts(outflows, plan.metrics.spend)
    receipts = _weekly_amounts(inflows, plan.metrics.expected_revenue)
    balance = _money(plan.metrics.budget)
    buckets = []
    dated_weeks = {as_of, *dues, *receipts}
    for monday in weeks_between(min(dated_weeks), max(dated_weeks)):
        week = monday.date()
        outflow, inflow = dues.get(week, 0.0), receipts.get(week, 0.0)
        balance += _money(inflow) - _money(outflow)
        buckets.append(
            FinancialCashWeek(
                week=week,
                basis="projected",
                outflows=outflow,
                unscheduled_outflows=float(unscheduled) if week == as_of else 0.0,
                inflows=inflow,
                running_balance=float(balance),
            )
        )
    return buckets


def build_financials(
    plan: PlanResponse,
    as_of: date,
    terms: dict[str, PaymentTerms],
    ledger: InventoryLedger | None,
    ledger_reason: str | None,
) -> PlanFinancials:
    """Return saved INR projections and the visible ledger snapshot, without reoptimization."""
    metrics = plan.metrics
    salvage, unsold_cost, unsold_units = Decimal(), Decimal(), Decimal()
    line_revenues = []
    for line in plan.lines:
        sales = _money(line.expected_sales)
        unsold = max(Decimal(), Decimal(line.quantity) - sales)
        recovery = _money(line.salvage_value) * unsold
        unsold_units += unsold
        salvage += recovery
        unsold_cost += _money(line.unit_cost) * unsold - recovery
        line_revenues.append(_money(line.selling_price) * sales + recovery)
    not_modeled = {
        "expected_refunds": "The plan models combined unsold recovery without a separate refund forecast."
    }
    salvage_available = isclose(
        float(unsold_cost), metrics.expected_unsold_cost, rel_tol=1e-12, abs_tol=1e-7
    ) and isclose(float(unsold_units), metrics.expected_unsold_units, rel_tol=1e-12, abs_tol=1e-7)
    if not salvage_available:
        not_modeled["expected_salvage"] = (
            "Saved line recovery does not reconcile with the plan's unsold inventory metrics."
        )

    revenue, spend, profit = map(
        _money, (metrics.expected_revenue, metrics.spend, metrics.expected_profit)
    )
    nominal_profit = revenue - spend
    adjustment = profit - nominal_profit
    adjustment_reason = None
    if adjustment:
        adjustment_reason = (
            "Saved scenario-based profit uses a different price and cost basis from nominal revenue and spend."
            if metrics.method == "milp_cvar" and abs(adjustment) >= Decimal("0.005")
            else "Residual between saved profit and the nominal revenue less acquisition cost."
        )
    payments = _payments(plan, terms)
    return PlanFinancials(
        as_of=as_of,
        currency="INR",
        basis="projected",
        realized=FinancialRealized(
            basis="realized",
            session_id=ledger.session_id,
            revealed_week=ledger.revealed_week,
            cost=ledger.totals.cost_inr,
            revenue=ledger.totals.revenue_inr,
            profit=ledger.totals.profit_inr,
        )
        if ledger
        else None,
        realized_reason=ledger_reason,
        summary=FinancialSummary(
            budget=metrics.budget,
            committed_capital=metrics.spend,
            remaining_budget=metrics.budget - metrics.spend,
            expected_cost=metrics.spend,
            expected_revenue=metrics.expected_revenue,
            expected_profit=metrics.expected_profit,
            expected_refunds=None,
            expected_salvage=float(salvage) if salvage_available else None,
        ),
        reconciliation=FinancialReconciliation(
            identity="expected_revenue - expected_cost + basis_adjustment = expected_profit",
            basis_adjustment=float(adjustment),
            basis_adjustment_reason=adjustment_reason,
            difference=float(nominal_profit + adjustment - profit),
        ),
        not_modeled=not_modeled,
        payments=payments,
        cash_flow=_cash_flow(plan, as_of, payments, line_revenues),
    )
