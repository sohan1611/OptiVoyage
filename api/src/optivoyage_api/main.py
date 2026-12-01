"""API application factory and default ASGI entry point."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import datetime
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from optivoyage.data import DatasetStore
from optivoyage.demand.baseline import Forecaster
from optivoyage.pipeline.planning import PlanningContext
from optivoyage_api import __version__
from optivoyage_api.db.session import open_database
from optivoyage_api.errors import register_problem_handlers
from optivoyage_api.routers.accounts import router as accounts_router
from optivoyage_api.routers.analytics import router as analytics_router
from optivoyage_api.routers.assistant import router as assistant_router
from optivoyage_api.routers.health import create_router
from optivoyage_api.routers.imports import router as imports_router
from optivoyage_api.routers.intelligence import router as intelligence_router
from optivoyage_api.routers.m4 import router as m4_router
from optivoyage_api.routers.orders import router as orders_router
from optivoyage_api.routers.planning import router
from optivoyage_api.routers.procurement import router as procurement_router
from optivoyage_api.schemas.analytics import JobEvent
from optivoyage_api.security.middleware import IdentityMiddleware, SecurityMiddleware
from optivoyage_api.services.accounts import AccountStore
from optivoyage_api.services.analytics import ReadCache
from optivoyage_api.services.assistant.chat import Assistant, create_chat_client
from optivoyage_api.services.backtests import BacktestStore
from optivoyage_api.services.intelligence import IntelligenceCache
from optivoyage_api.services.jobs import JobManager
from optivoyage_api.services.memory import ComputeGate, release_memory
from optivoyage_api.services.orders import OrderStore
from optivoyage_api.services.plans import PlanCache
from optivoyage_api.services.reporting.data import ReportProvenance
from optivoyage_api.services.sessions import SessionStore
from optivoyage_api.settings import Settings, get_settings

CORS_HEADERS = [
    "Authorization",
    "Content-Type",
    "Idempotency-Key",
    "Last-Event-ID",
    "X-OptiVoyage-Demo-Role",
    "X-Request-ID",
]


logger = logging.getLogger(__name__)


class PlanningAPI(FastAPI):
    """Include the schema of JSON payloads transported within SSE data fields."""

    def openapi(self) -> dict[str, Any]:
        schema = super().openapi()
        event_schema = JobEvent.model_json_schema(ref_template="#/components/schemas/{model}")
        schema["components"]["schemas"].update(event_schema.pop("$defs", {}))
        schema["components"]["schemas"]["JobEvent"] = event_schema
        return schema


def load_latest(store: DatasetStore) -> Forecaster | None:
    """Defer tree dependencies until normal-profile startup requests a registered model."""
    from optivoyage.demand.registry import load_latest as load

    return load(store)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create an isolated application using explicit settings or cached environment settings."""
    active_settings = settings if settings is not None else get_settings()
    active_settings.validate_auth_configuration()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        database = open_database(active_settings.database_url)
        app.state.database = database
        try:
            store = active_settings.open_dataset()
            dataset_generated_at = str(store.manifest["generated_at"])
            context: PlanningContext
            if active_settings.profile == "free":
                from optivoyage_api.services.snapshot import load_snapshot

                context = replace(
                    load_snapshot(store, active_settings.artifacts_dir),
                    price_extrapolation=active_settings.price_extrapolation,
                )
                model_info = context.model_info()
            else:
                forecaster = active_settings.forecaster
                if forecaster != "baseline" and load_latest(store) is None:
                    if forecaster == "lightgbm":
                        raise RuntimeError(
                            "No registered forecaster; run optivoyage bootstrap first"
                        )
                    logger.warning(
                        "No registered forecaster; using baseline. Run optivoyage bootstrap"
                    )
                    forecaster = "baseline"
                context = PlanningContext.build(
                    store,
                    forecaster=forecaster,
                    sale_price_calibration=active_settings.sale_price_calibration,
                    price_extrapolation=active_settings.price_extrapolation,
                )
                model_info = (
                    {
                        "name": "seasonal_naive",
                        "version": f"baseline-{store.path.name}",
                        "trained_at": dataset_generated_at,
                    }
                    if forecaster == "baseline"
                    else context.model_info()
                )
            app.state.planning_context = context
            app.state.compute_gate = ComputeGate()
            app.state.plan_cache = PlanCache(
                5 if active_settings.profile == "free" else 50,
                database,
                provenance=ReportProvenance(
                    dataset=store.config.name,
                    dataset_hash=store.path.name,
                    as_of=store.config.as_of,
                    horizon_end=store.config.horizon_end,
                    simulated=store.manifest.get("dataset_type") != "imported",
                    dataset_generated_at=datetime.fromisoformat(dataset_generated_at),
                    model_name=model_info.get("name"),
                    model_version=model_info.get("version"),
                    model_trained_at=datetime.fromisoformat(trained_at)
                    if (trained_at := model_info.get("trained_at"))
                    else None,
                ),
            )
            app.state.backtests = BacktestStore(database)
            app.state.sim_sessions = SessionStore(
                database,
                app.state.planning_context.store,
                capacity=2 if active_settings.profile == "free" else 50,
                price_extrapolation=active_settings.price_extrapolation,
            )
            app.state.intelligence_cache = IntelligenceCache()
            app.state.orders = OrderStore(
                database,
                app.state.planning_context.store,
                active_settings.approval_threshold_inr,
            )
            app.state.settings = active_settings
            app.state.accounts = (
                AccountStore(database, active_settings)
                if active_settings.auth_mode == "accounts"
                else None
            )
            app.state.analytics_cache = ReadCache(4 if active_settings.profile == "free" else 64)
            app.state.jobs = JobManager(
                active_settings.job_workers,
                active_settings.job_ttl_seconds,
                active_settings.job_queue_capacity,
                active_settings.max_active_jobs_per_tenant,
            )
            if active_settings.profile == "free":
                from optivoyage_api.services.baked import BakedStore
                from optivoyage_api.services.free_profile import restore_backtest

                app.state.baked_store = BakedStore(
                    active_settings.artifacts_dir, app.state.planning_context, active_settings.seed
                )
                restore_backtest(active_settings, app.state.backtests)
                release_memory()
            async with create_chat_client(active_settings) as chat_client:
                app.state.assistant = Assistant(active_settings, chat_client)
                yield
        finally:
            jobs = getattr(app.state, "jobs", None)
            if jobs is not None:
                jobs.close()
            app.state.analytics_cache = None
            app.state.assistant = None
            app.state.jobs = None
            app.state.planning_context = None
            app.state.baked_store = None
            app.state.plan_cache = None
            app.state.intelligence_cache = None
            app.state.backtests = None
            app.state.sim_sessions = None
            app.state.orders = None
            app.state.accounts = None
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
    application.add_middleware(IdentityMiddleware, settings=active_settings)
    application.add_middleware(SecurityMiddleware, settings=active_settings)
    if active_settings.cors_origins:
        # Added last so it is outermost: limit and auth problems still carry CORS headers.
        application.add_middleware(
            CORSMiddleware,
            allow_origins=active_settings.cors_origins,
            allow_credentials=False,
            allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=CORS_HEADERS,
            expose_headers=["Content-Disposition", "Retry-After", "X-Request-ID"],
            max_age=600,
        )
    register_problem_handlers(application)
    application.include_router(create_router(active_settings), prefix="/api/v1")
    application.include_router(accounts_router, prefix="/api/v1")
    application.include_router(analytics_router, prefix="/api/v1")
    application.include_router(assistant_router, prefix="/api/v1")
    application.include_router(router, prefix="/api/v1")
    application.include_router(intelligence_router, prefix="/api/v1")
    application.include_router(m4_router, prefix="/api/v1")
    application.include_router(imports_router, prefix="/api/v1")
    application.include_router(orders_router, prefix="/api/v1")
    application.include_router(procurement_router, prefix="/api/v1")
    return application


app = create_app()
