"""Liveness (process up) and readiness (dependencies usable) reporting."""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from optivoyage import __version__ as engine_version
from optivoyage_api import __version__
from optivoyage_api.schemas.models import HealthResponse, ReadinessCheck, ReadinessResponse
from optivoyage_api.settings import Settings


def create_router(settings: Settings) -> APIRouter:
    """Build the health router using the app's explicit settings instance."""
    router = APIRouter()

    @router.get("/health", response_model=HealthResponse, operation_id="getHealth")
    def health() -> HealthResponse:
        """Liveness: the process answers. It does not check dependencies."""
        return HealthResponse(
            status="ok",
            version=__version__,
            engine_version=engine_version,
            environment=settings.environment,
        )

    @router.get(
        "/ready",
        response_model=ReadinessResponse,
        operation_id="getReadiness",
        responses={503: {"model": ReadinessResponse, "description": "Not ready"}},
    )
    def ready(request: Request) -> JSONResponse:
        """Readiness: dataset loaded, database reachable and job workers accepting work."""
        state = request.app.state
        checks = {
            "dataset": ReadinessCheck(
                ok=getattr(state, "planning_context", None) is not None,
                detail="Planning dataset loaded",
            ),
        }
        database = getattr(state, "database", None)
        try:
            if database is None:
                raise SQLAlchemyError("not opened")
            with database.connect() as connection:
                connection.execute(text("SELECT 1"))
            checks["database"] = ReadinessCheck(ok=True, detail="Database reachable")
        except SQLAlchemyError:
            checks["database"] = ReadinessCheck(ok=False, detail="Database unreachable")
        jobs = getattr(state, "jobs", None)
        checks["jobs"] = ReadinessCheck(
            ok=jobs is not None, detail="Job workers running" if jobs else "Job workers stopped"
        )
        ok = all(check.ok for check in checks.values())
        body = ReadinessResponse(
            status="ready" if ok else "not_ready",
            checks=checks,
            jobs=jobs.stats() if jobs is not None else {},
        )
        return JSONResponse(body.model_dump(mode="json"), status_code=200 if ok else 503)

    return router
