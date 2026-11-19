"""Service health and version reporting."""

from fastapi import APIRouter
from pydantic import BaseModel

from optivoyage import __version__ as engine_version
from optivoyage_api import __version__
from optivoyage_api.settings import Settings


class HealthResponse(BaseModel):
    """Service status and the active configuration environment."""

    status: str
    version: str
    engine_version: str
    environment: str


def create_router(settings: Settings) -> APIRouter:
    """Build the health router using the app's explicit settings instance."""
    router = APIRouter()

    @router.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return HealthResponse(
            status="ok",
            version=__version__,
            engine_version=engine_version,
            environment=settings.environment,
        )

    return router
