"""API application factory and default ASGI entry point."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from optivoyage_api import __version__
from optivoyage_api.errors import register_problem_handlers
from optivoyage_api.routers.health import create_router
from optivoyage_api.settings import Settings, get_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create an isolated application using explicit settings or cached environment settings."""
    settings = settings if settings is not None else get_settings()
    application = FastAPI(
        title="OptiVoyage API",
        version=__version__,
        openapi_url="/api/v1/openapi.json",
        docs_url="/api/docs",
        redoc_url=None,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_problem_handlers(application)
    application.include_router(create_router(settings), prefix="/api/v1")
    return application


app = create_app()
