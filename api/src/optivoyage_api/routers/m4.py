"""Seasonal comparison jobs and durable weekly operations endpoints."""

from dataclasses import asdict
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from optivoyage.backtest.models import BacktestReport as EngineReport
from optivoyage.backtest.models import BacktestRequest as EngineRequest
from optivoyage.data import DatasetStore
from optivoyage.ops.models import AdvanceRequest as EngineAdvance
from optivoyage.ops.models import SimActionRequest as EngineAction
from optivoyage.ops.models import SimSessionRequest as EngineSessionRequest
from optivoyage_api.errors import ProblemError, problem_responses
from optivoyage_api.routers.planning import Context, Jobs
from optivoyage_api.schemas.analytics import JobKind
from optivoyage_api.schemas.m4 import (
    AdvanceRequest,
    BacktestReport,
    BacktestRequest,
    InventoryLedger,
    PickupSeries,
    SimActionRequest,
    SimActionResult,
    SimAlert,
    SimEvent,
    SimSession,
    SimSessionRequest,
)
from optivoyage_api.schemas.models import IdempotencyKey, JobAccepted, Monday
from optivoyage_api.security.identity import allow
from optivoyage_api.services.backtests import BacktestStore, effective_request
from optivoyage_api.services.free_profile import require_paid
from optivoyage_api.services.jobs import DurableCommit, Progress
from optivoyage_api.services.sessions import SessionStore
from optivoyage_api.settings import Settings


def run_backtest(
    store: DatasetStore, request: EngineRequest, *, progress: Progress
) -> EngineReport:
    """Load historical evaluation code only when a fresh comparison is requested."""
    from optivoyage.backtest.runner import run_backtest as run

    return run(store, request, progress=progress)


router = APIRouter()


def get_backtests(request: Request) -> BacktestStore:
    """Return the durable comparison repository for this application."""
    return cast(BacktestStore, request.app.state.backtests)


def get_sessions(request: Request) -> SessionStore:
    """Return the application-scoped operations cache and durable repository."""
    return cast(SessionStore, request.app.state.sim_sessions)


Backtests = Annotated[BacktestStore, Depends(get_backtests)]
Sessions = Annotated[SessionStore, Depends(get_sessions)]


@router.post(
    "/backtests",
    response_model=JobAccepted,
    status_code=202,
    operation_id="createBacktest",
    dependencies=[Depends(allow("plan:write"))],
    responses={200: {"model": JobAccepted}, **problem_responses(409, 422, 503)},
)
def create_backtest(
    body: BacktestRequest,
    context: Context,
    jobs: Jobs,
    reports: Backtests,
    request: Request,
    response: Response,
    idempotency_key: IdempotencyKey = None,
) -> JobAccepted:
    """Validate seasons before queueing a cancellable engine comparison."""
    require_paid(request, "fresh_backtest")
    settings = cast(Settings, request.app.state.settings)
    effective = effective_request(
        body, context.store, sale_price_calibration=settings.sale_price_calibration
    )

    def work(progress: Progress) -> DurableCommit:
        report = BacktestReport.model_validate(
            run_backtest(context.store, effective, progress=progress).to_dict()
        )

        def commit(session: Session) -> tuple[str, str]:
            return "backtest", reports.persist(session, report)

        return commit

    accepted, reused = jobs.submit_request(
        JobKind.BACKTEST, work, asdict(effective), idempotency_key
    )
    if reused:
        response.status_code = 200
    return accepted


@router.get(
    "/backtests/latest",
    response_model=BacktestReport,
    operation_id="getLatestBacktest",
    responses=problem_responses(404, 422),
)
def latest_backtest(reports: Backtests) -> BacktestReport:
    """Read the latest committed comparison, even after a process restart."""
    return reports.latest()


@router.get(
    "/backtests/{backtest_id}",
    response_model=BacktestReport,
    operation_id="getBacktest",
    responses=problem_responses(404, 422),
)
def get_backtest(backtest_id: str, reports: Backtests) -> BacktestReport:
    """Read a completed comparison by its job result identifier."""
    return reports.get(backtest_id)


@router.post(
    "/sim/sessions",
    response_model=SimSession,
    status_code=201,
    operation_id="createSimSession",
    dependencies=[Depends(allow("ops:write"))],
    responses=problem_responses(404, 422),
)
def create_session(body: SimSessionRequest, request: Request, sessions: Sessions) -> SimSession:
    """Start operations from a saved plan and validated explicit simulation clock."""
    try:
        effective = EngineSessionRequest(body.plan_id, body.seed, body.start_week)
    except ValueError as exc:
        raise ProblemError(422, "Invalid session", str(exc)) from exc
    return sessions.create(effective, request.app.state.plan_cache)


@router.get(
    "/sim/sessions/{session_id}",
    response_model=SimSession,
    operation_id="getSimSession",
    responses=problem_responses(404, 422),
)
def get_session(session_id: str, sessions: Sessions) -> SimSession:
    """Read a persisted session's current portfolio and weekly clock."""
    return sessions.get(session_id)


@router.post(
    "/sim/sessions/{session_id}/advance",
    response_model=SimSession,
    operation_id="advanceSimSession",
    dependencies=[Depends(allow("ops:write"))],
    responses=problem_responses(404, 409, 422),
)
def advance_session(
    session_id: str,
    body: AdvanceRequest,
    sessions: Sessions,
    idempotency_key: IdempotencyKey = None,
) -> SimSession:
    """Reveal one to eight weeks, stopping at the last travel week."""
    return sessions.advance(
        session_id, EngineAdvance(body.weeks, body.expected_version), idempotency_key
    )


@router.get(
    "/sim/sessions/{session_id}/pickup",
    response_model=PickupSeries,
    operation_id="getSimPickup",
    responses=problem_responses(404, 422),
)
def get_pickup(
    session_id: str, product_id: str, travel_week: Monday, sessions: Sessions
) -> PickupSeries:
    """Read revealed pickup for a required product and Monday travel-week pair."""
    return PickupSeries.model_validate(
        sessions.pickup(session_id, product_id, travel_week).to_dict()
    )


@router.get(
    "/sim/sessions/{session_id}/alerts",
    response_model=list[SimAlert],
    operation_id="listSimAlerts",
    responses=problem_responses(404, 422),
)
def list_alerts(session_id: str, sessions: Sessions) -> list[SimAlert]:
    """List current and historical operational alerts."""
    return [SimAlert.model_validate(value.to_dict()) for value in sessions.alerts(session_id)]


@router.post(
    "/sim/sessions/{session_id}/actions",
    response_model=SimActionResult,
    operation_id="applySimAction",
    dependencies=[Depends(allow("ops:write"))],
    responses=problem_responses(404, 409, 422),
)
def apply_action(
    session_id: str,
    body: SimActionRequest,
    sessions: Sessions,
    idempotency_key: IdempotencyKey = None,
) -> SimActionResult:
    """Apply one open alert action with engine validation and durable updated state."""
    return sessions.apply(
        session_id,
        EngineAction(
            body.alert_id,
            body.action,
            body.parameters,
            allow_budget_overrun=body.allow_budget_overrun,
            expected_version=body.expected_version,
            dry_run=body.dry_run,
        ),
        idempotency_key,
    )


@router.get(
    "/sim/sessions/{session_id}/timeline",
    response_model=list[SimEvent],
    operation_id="getSimTimeline",
    responses=problem_responses(404, 422),
)
def get_timeline(session_id: str, sessions: Sessions) -> list[SimEvent]:
    """Read simulation events in deterministic creation order."""
    return [SimEvent.model_validate(value.to_dict()) for value in sessions.timeline(session_id)]


@router.get(
    "/sim/sessions/{session_id}/ledger",
    response_model=InventoryLedger,
    operation_id="getSimLedger",
    responses=problem_responses(404, 422),
)
def get_ledger(session_id: str, sessions: Sessions) -> InventoryLedger:
    """Read the session's revealed inventory and cash flow by product and travel week."""
    return sessions.ledger(session_id)
