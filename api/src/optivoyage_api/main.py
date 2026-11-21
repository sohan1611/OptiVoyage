"""API application factory and default ASGI entry point."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from optivoyage.data.store import ensure_dataset
from optivoyage.pipeline.planning import PlanningContext
from optivoyage_api import __version__
from optivoyage_api.db.session import open_database
from optivoyage_api.errors import register_problem_handlers
from optivoyage_api.routers.analytics import router as analytics_router
from optivoyage_api.routers.health import create_router
from optivoyage_api.routers.intelligence import router as intelligence_router
from optivoyage_api.routers.planning import router
from optivoyage_api.schemas.analytics import JobEvent
from optivoyage_api.services.analytics import ReadCache
from optivoyage_api.services.intelligence import IntelligenceCache
from optivoyage_api.services.jobs import JobManager
from optivoyage_api.services.plans import PlanCache
from optivoyage_api.settings import Settings, get_settings


class PlanningAPI(FastAPI):
    """Include the schema of JSON payloads transported within SSE data fields."""

    def openapi(self) -> dict[str, Any]:
        schema = super().openapi()
        event_schema = JobEvent.model_json_schema(ref_template="#/components/schemas/{model}")
        schema["components"]["schemas"].update(event_schema.pop("$defs", {}))
        schema["components"]["schemas"]["JobEvent"] = event_schema
        return schema


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create an isolated application using explicit settings or cached environment settings."""
    active_settings = settings if settings is not None else get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        database = open_database(active_settings.database_url)
        app.state.database = database
        try:
            app.state.planning_context = PlanningContext.build(
                ensure_dataset(active_settings.preset, active_settings.artifacts_dir),
                forecaster=active_settings.forecaster,
            )
            app.state.plan_cache = PlanCache(50, database)
            app.state.intelligence_cache = IntelligenceCache()
            app.state.settings = active_settings
            app.state.analytics_cache = ReadCache()
            app.state.jobs = JobManager(
                active_settings.job_workers,
                active_settings.job_ttl_seconds,
                active_settings.job_queue_capacity,
            )
            yield
        finally:
            jobs = getattr(app.state, "jobs", None)
            if jobs is not None:
                jobs.close()
            app.state.analytics_cache = None
            app.state.jobs = None
            app.state.planning_context = None
            app.state.plan_cache = None
            app.state.intelligence_cache = None
            app.state.database = None
            database.dispose()

    application = PlanningAPI(
        title="OptiVoyage API",
        version=__version__,
        openapi_url="/api/v1/openapi.json",
        docs_url="/api/docs",
        redoc_url=None,
        lifespan=lifespan,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=active_settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_problem_handlers(application)
    application.include_router(create_router(active_settings), prefix="/api/v1")
    application.include_router(analytics_router, prefix="/api/v1")
    application.include_router(router, prefix="/api/v1")
    application.include_router(intelligence_router, prefix="/api/v1")
    return application


app = create_app()
