"""Environment-backed API configuration."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """API settings, with filesystem paths relative to the working directory."""

    model_config = SettingsConfigDict(env_prefix="OPTIVOYAGE_", env_file=".env")

    environment: Literal["dev", "test", "prod"] = "dev"
    database_url: str = "sqlite:///./artifacts/optivoyage.db"
    artifacts_dir: Path = Path("artifacts")
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    job_workers: int = Field(2, ge=1)
    job_ttl_seconds: float = Field(3600, gt=0)
    job_queue_capacity: int = Field(32, ge=1)
    seed: int = 7
    preset: str = "small"
    forecaster: Literal["auto", "baseline", "lightgbm"] = "auto"


@lru_cache
def get_settings() -> Settings:
    """Load and cache settings from the process environment and local .env file."""
    return Settings()
