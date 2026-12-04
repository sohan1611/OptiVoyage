"""Durable comparison reports shared by background jobs and first-run preparation."""

from collections.abc import Callable
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import Engine, or_, select
from sqlalchemy.orm import Session

from optivoyage.backtest.models import BacktestRequest as EngineRequest
from optivoyage.backtest.seasons import supported_seasons
from optivoyage.data.store import DatasetStore
from optivoyage.optimize.sale_price import DEFAULT_SALE_PRICE_CALIBRATION
from optivoyage_api.db.models import Backtest
from optivoyage_api.errors import ProblemError
from optivoyage_api.schemas.m4 import BacktestReport, BacktestRequest
from optivoyage_api.security.identity import current, visible
from optivoyage_api.services import audit


def effective_request(
    body: BacktestRequest,
    store: DatasetStore,
    *,
    sale_price_calibration: bool = DEFAULT_SALE_PRICE_CALIBRATION,
) -> EngineRequest:
    """Resolve omitted seasons to supported history, rejecting explicit unavailable IDs."""
    available = supported_seasons(store, decision_lead_weeks=body.decision_lead_weeks)
    seasons = tuple(body.seasons) if "seasons" in body.model_fields_set else available
    unsupported = [season.value for season in seasons if season not in available]
    if unsupported:
        raise ProblemError(422, "Invalid seasons", f"Unsupported seasons: {', '.join(unsupported)}")
    if not seasons:
        raise ProblemError(422, "Invalid seasons", "Dataset has no supported backtest seasons")
    return EngineRequest(
        budget=body.budget,
        seed=body.seed,
        strategies=tuple(body.strategies),
        seasons=seasons,
        risk_aversion=body.risk_aversion,
        decision_lead_weeks=body.decision_lead_weeks,
        sale_price_calibration=sale_price_calibration,
    )


class BacktestStore:
    """Persist completed reports atomically and order latest by completion time."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def put(self, report: BacktestReport, *, shared: bool = False) -> str:
        """Commit a report and audit entry; shared reports are read-only samples for all."""
        with audit.transaction(self.engine) as session:
            return self.persist(session, report, shared=shared)

    def ensure_shared(self, load: Callable[[], BacktestReport]) -> None:
        """Seed the shared sample once, leaving privately owned reports intact."""
        with audit.transaction(self.engine) as session:
            existing = select(Backtest.backtest_id).where(Backtest.tenant_id.is_(None)).limit(1)
            if session.scalar(existing) is None:
                self.persist(session, load(), shared=True)

    @staticmethod
    def persist(session: Session, report: BacktestReport, *, shared: bool = False) -> str:
        """Write a report and its audit entry within the caller's transaction."""
        identifier, now = str(uuid4()), datetime.now(UTC)
        session.add(
            Backtest(
                backtest_id=identifier,
                created_at=now,
                payload=report.model_dump(mode="json"),
                tenant_id=None if shared else current().tenant,
            )
        )
        audit.record(
            session, "create", "backtest", identifier, {"results": len(report.results)}, at=now
        )
        return identifier

    def get(self, identifier: str) -> BacktestReport:
        """Read a saved report or raise a standard unknown-resource problem."""
        with Session(self.engine) as session:
            record = session.get(Backtest, identifier)
            if record is None or not visible(record.tenant_id):
                raise ProblemError(404, "Not Found", f"Unknown backtest: {identifier}")
            return BacktestReport.model_validate(record.payload)

    def latest(self) -> BacktestReport:
        """Read the most recently completed report, independent of process job retention."""
        return self.latest_with_id()[1]

    def latest_with_id(self) -> tuple[str, BacktestReport]:
        """Read a report and its persisted ID from the same latest database record."""
        with Session(self.engine) as session:
            record = session.scalars(
                select(Backtest)
                .where(or_(Backtest.tenant_id == current().tenant, Backtest.tenant_id.is_(None)))
                .order_by(Backtest.created_at.desc(), Backtest.backtest_id.desc())
                .limit(1)
            ).first()
            if record is None:
                raise ProblemError(404, "Not Found", "No completed backtest report yet")
            return record.backtest_id, BacktestReport.model_validate(record.payload)
