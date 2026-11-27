"""Seasonal comparison jobs and durable weekly operations endpoints."""

from datetime import date
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Request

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
    PickupSeries,
    SimActionRequest,
    SimActionResult,
    SimAlert,
    SimEvent,
    SimSession,
    SimSessionRequest,
)
from optivoyage_api.schemas.models import JobAccepted
from optivoyage_api.services.backtests import BacktestStore, effective_request
from optivoyage_api.services.free_profile import require_paid
from optivoyage_api.services.jobs import Commit, Progress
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
    responses=problem_responses(422, 503),
)
def create_backtest(
    body: BacktestRequest, context: Context, jobs: Jobs, reports: Backtests, request: Request
) -> JobAccepted:
    """Validate seasons before queueing a cancellable engine comparison."""
    require_paid(request, "Fresh backtests", "Use the precomputed comparison on the Proof screen.")
    settings = cast(Settings, request.app.state.settings)
    effective = effective_request(
        body, context.store, sale_price_calibration=settings.sale_price_calibration
    )

    def work(progress: Progress) -> Commit:
        report = BacktestReport.model_validate(
            run_backtest(context.store, effective, progress=progress).to_dict()
        )

        def commit() -> tuple[str, str]:
            return "backtest", reports.put(report)

        return commit

    return jobs.submit(JobKind.BACKTEST, work)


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
    responses=problem_responses(404, 422),
)
def create_session(body: SimSessionRequest, request: Request, sessions: Sessions) -> SimSession:
    """Start operations from a saved plan and validated explicit simulation clock."""
    try:
        effective = EngineSessionRequest(body.plan_id, body.seed, body.start_week)
    except ValueError as exc:
        raise ProblemError(422, "Invalid session", str(exc)) from exc
    result = sessions.create(effective, request.app.state.plan_cache)
    return SimSession.model_validate(result.to_dict())


@router.get(
    "/sim/sessions/{session_id}",
    response_model=SimSession,
    operation_id="getSimSession",
    responses=problem_responses(404, 422),
)
def get_session(session_id: str, sessions: Sessions) -> SimSession:
    """Read a persisted session's current portfolio and weekly clock."""
    return SimSession.model_validate(sessions.get(session_id).to_dict())


@router.post(
    "/sim/sessions/{session_id}/advance",
    response_model=SimSession,
    operation_id="advanceSimSession",
    responses=problem_responses(404, 409, 422),
)
def advance_session(session_id: str, body: AdvanceRequest, sessions: Sessions) -> SimSession:
    """Reveal one to eight weeks, stopping at the last travel week."""
    return SimSession.model_validate(
        sessions.advance(session_id, EngineAdvance(body.weeks)).to_dict()
    )


@router.get(
    "/sim/sessions/{session_id}/pickup",
    response_model=PickupSeries,
    operation_id="getSimPickup",
    responses=problem_responses(404, 422),
)
def get_pickup(
    session_id: str, product_id: str, travel_week: date, sessions: Sessions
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
    responses=problem_responses(404, 409, 422),
)
def apply_action(session_id: str, body: SimActionRequest, sessions: Sessions) -> SimActionResult:
    """Apply one open alert action with engine validation and durable updated state."""
    result = sessions.apply(session_id, EngineAction(body.alert_id, body.action, body.parameters))
    return SimActionResult.model_validate(result.to_dict())


@router.get(
    "/sim/sessions/{session_id}/timeline",
    response_model=list[SimEvent],
    operation_id="getSimTimeline",
    responses=problem_responses(404, 422),
)
def get_timeline(session_id: str, sessions: Sessions) -> list[SimEvent]:
    """Read simulation events in deterministic creation order."""
    return [SimEvent.model_validate(value.to_dict()) for value in sessions.timeline(session_id)]
