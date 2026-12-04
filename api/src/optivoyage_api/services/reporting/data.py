"""Shared report labels, formats and saved provenance."""

import re
from collections.abc import Iterator
from datetime import date, datetime
from operator import attrgetter

from pydantic import BaseModel, ConfigDict

from optivoyage_api.schemas.models import ConstraintDiagnostic, PlanLine, PlanResponse

type ReportValue = str | int | float | date | None
type ReportField = tuple[str, ReportValue, str]

MONEY = '"INR" #,##0.00'
PERCENT = "0.00%"
NUMBER = "#,##0.##"
COUNT = "#,##0"
TEXT = "General"
TITLE = "OptiVoyage plan report"

TOP_COLUMNS = (
    ("Product", "product_name", TEXT),
    ("Destination", "destination_name", TEXT),
    ("Supplier", "supplier_name", TEXT),
    ("Travel week", "travel_week", TEXT),
    ("Qty", "quantity", COUNT),
    ("Unit cost", "unit_cost", MONEY),
    ("Spend", "spend", MONEY),
    ("Expected profit", "expected_profit", MONEY),
)
_INTERNAL_DETAIL = re.compile(
    r"Traceback \(most recent call last\)|(?<![\w:/])(?:[A-Za-z]:[\\/]|\\\\|/\w)",
    re.IGNORECASE,
)


class ReportProvenance(BaseModel):
    """Dataset identity, forecast cutoff and public model metadata captured at planning time."""

    model_config = ConfigDict(frozen=True)

    dataset: str
    as_of: date
    simulated: bool
    dataset_generated_at: datetime
    model_name: str | None
    model_version: str | None
    model_trained_at: datetime | None
    training_data_end: date | None = None
    forecast_origin: date | None = None
    dataset_revision: str | None = None
    dataset_hash: str | None = None
    horizon_end: date | None = None


def identity_fields(
    plan: PlanResponse, provenance: ReportProvenance | None
) -> tuple[ReportField, ...]:
    """Identify the saved plan and the dataset used to produce it."""
    if provenance is None:
        source = "Dataset type unavailable"
    else:
        source = "Simulated data" if provenance.simulated else "Imported data"
    return (
        ("Plan ID", plan.plan_id, TEXT),
        ("Created at (UTC)", plan.created_at, TEXT),
        ("Dataset", provenance.dataset if provenance else "Not recorded", TEXT),
        ("As-of / forecast cutoff", provenance.as_of if provenance else "Not recorded", TEXT),
        ("Data notice", f"{source} — decision support, not executed orders", TEXT),
    )


def solver_fields(plan: PlanResponse) -> tuple[ReportField, ...]:
    """Expose the recorded solver outcome without internal exception details."""
    solver = plan.solver
    reason = solver.fallback_reason
    if reason is not None:
        if reason.startswith("MILP solver failed:"):
            reason = "The MILP solver failed. The plan used the greedy fallback."
        elif _INTERNAL_DETAIL.search(reason):
            reason = "The solver used a fallback after an internal error."
    return (
        ("Requested mode", solver.requested, TEXT),
        ("Actual method", solver.actual, TEXT),
        ("Solver status", solver.status, TEXT),
        ("Solver gap", solver.gap, PERCENT),
        ("Fallback reason", reason, TEXT),
    )


def kpi_fields(plan: PlanResponse) -> tuple[ReportField, ...]:
    """List saved portfolio metrics in INR, fractions or inventory units."""
    metrics = plan.metrics
    return (
        ("Budget", metrics.budget, MONEY),
        ("Spend", metrics.spend, MONEY),
        ("Budget utilization", metrics.budget_utilization, PERCENT),
        ("Expected revenue", metrics.expected_revenue, MONEY),
        ("Expected profit", metrics.expected_profit, MONEY),
        ("Expected ROI", metrics.expected_roi, PERCENT),
        ("VaR 95", metrics.var_95, MONEY),
        ("CVaR 95", metrics.cvar_95, MONEY),
        ("Probability of loss", metrics.prob_loss, PERCENT),
        ("Units bought", metrics.units_bought, COUNT),
        ("Expected sell-through", metrics.expected_sell_through, PERCENT),
    )


def assumption_fields(plan: PlanResponse) -> tuple[ReportField, ...]:
    """List the request's risk, budget, cap, horizon and mode assumptions."""
    request = plan.request
    return (
        ("Risk aversion", request.risk_aversion, NUMBER),
        ("Risk confidence level", request.alpha, PERCENT),
        ("Requested budget", request.budget, MONEY),
        ("Destination share cap", request.max_destination_share, PERCENT),
        ("Supplier share cap", request.max_supplier_share, PERCENT),
        ("Horizon start", request.horizon_start or "Dataset default", TEXT),
        ("Horizon end", request.horizon_end or "Dataset default", TEXT),
        ("Request mode", request.mode, TEXT),
    )


def top_lines(plan: PlanResponse) -> list[PlanLine]:
    """Select up to ten saved lines, ordered by decreasing expected INR profit."""
    return sorted(plan.lines, key=attrgetter("expected_profit"), reverse=True)[:10]


def top_line_fields(line: PlanLine) -> Iterator[ReportField]:
    """Yield the executive table fields of one line in display order."""
    for label, name, number_format in TOP_COLUMNS:
        yield label, getattr(line, name), number_format


def binding_constraints(plan: PlanResponse) -> Iterator[ConstraintDiagnostic]:
    """Yield only the saved diagnostics marked binding."""
    return (item for item in plan.constraints if item.binding)


def empty_reason(plan: PlanResponse) -> str:
    """Explain a plan with no inventory lines using its recorded empty reason."""
    return str(plan.empty_reason) if plan.empty_reason is not None else "No reason recorded"
