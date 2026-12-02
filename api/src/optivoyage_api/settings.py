"""Environment-backed API configuration."""

from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from optivoyage.optimize.sale_price import DEFAULT_SALE_PRICE_CALIBRATION
from optivoyage.pricing.response import DEFAULT_PRICE_EXTRAPOLATION, PriceExtrapolation

if TYPE_CHECKING:
    from optivoyage.data import DatasetStore


class AuthToken(BaseModel):
    """One access token, stored only as its SHA-256 hex digest."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    tenant: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    user: str = Field(min_length=1, max_length=120)
    role: Literal["buyer", "analyst", "approver", "admin"]
    token_sha256: str = Field(pattern=r"^[0-9a-fA-F]{64}$")


@dataclass(frozen=True, slots=True)
class AssistantEndpoint:
    """Configuration for one enabled chat endpoint slot."""

    slot: Literal[1, 2]
    url: str
    model: str
    key: SecretStr


class Settings(BaseSettings):
    """API settings, with filesystem paths relative to the working directory."""

    model_config = SettingsConfigDict(
        env_prefix="OPTIVOYAGE_", env_file=".env", hide_input_in_errors=True
    )

    profile: Literal["normal", "free"] = "normal"
    environment: Literal["dev", "test", "prod"] = "dev"
    database_url: str = "sqlite:///./artifacts/optivoyage.db"
    artifacts_dir: Path = Path("artifacts")
    cors_origins: Annotated[list[str], NoDecode] = Field(default_factory=list)
    port: int = Field(8000, validation_alias="PORT", ge=1, le=65535)
    baked_preset: str = ""
    built_at: datetime | None = None
    job_workers: int = Field(2, ge=1)
    job_ttl_seconds: float = Field(3600, gt=0)
    job_queue_capacity: int = Field(32, ge=1)
    import_max_files: int = Field(20, ge=1)
    import_max_bytes: int = Field(20_000_000, ge=1)
    max_request_bytes: int = Field(1_000_000, ge=1024)
    rate_limit_requests_per_minute: int = Field(1200, ge=0)
    rate_limit_writes_per_minute: int = Field(120, ge=0)
    auth_mode: Literal["off", "token", "accounts"] = "off"
    auth_tokens: list[AuthToken] = Field(default_factory=list)
    auth_secret: SecretStr = SecretStr("")
    allow_signup: bool = True
    google_client_id: str | None = None
    bootstrap_admin_email: str = ""
    approval_threshold_inr: float = Field(1_000_000, gt=0, allow_inf_nan=False)
    max_active_jobs_per_tenant: int = Field(4, ge=1)
    seed: int = 7
    preset: str = "small"
    timezone: str = "Asia/Kolkata"
    dataset: str | None = None
    forecaster: Literal["auto", "baseline", "lightgbm"] = "auto"
    sale_price_calibration: bool = DEFAULT_SALE_PRICE_CALIBRATION
    price_extrapolation: PriceExtrapolation = DEFAULT_PRICE_EXTRAPOLATION
    assistant_1_url: str = ""
    assistant_1_model: str = ""
    assistant_1_key: SecretStr = SecretStr("")
    assistant_2_url: str = ""
    assistant_2_model: str = ""
    assistant_2_key: SecretStr = SecretStr("")
    assistant_timeout_s: float = Field(25, gt=0, allow_inf_nan=False)
    assistant_max_tool_rounds: int = Field(4, ge=1)
    assistant_max_tokens: int = Field(700, ge=1)
    assistant_per_client_per_minute: int = Field(6, ge=1)
    assistant_per_client_per_day: int = Field(60, ge=1)
    assistant_server_per_day: int = Field(300, ge=1)

    @property
    def accounts_google_client_id(self) -> str | None:
        """Expose Google sign-in configuration only when account sign-in is enabled."""
        if self.auth_mode != "accounts" or self.google_client_id is None:
            return None
        return self.google_client_id.strip() or None

    def assistant_endpoints(self) -> tuple[AssistantEndpoint, ...]:
        """Return fully configured chat endpoint slots in fallback order."""
        return tuple(
            endpoint
            for endpoint in (
                AssistantEndpoint(
                    1, self.assistant_1_url, self.assistant_1_model, self.assistant_1_key
                ),
                AssistantEndpoint(
                    2, self.assistant_2_url, self.assistant_2_model, self.assistant_2_key
                ),
            )
            if endpoint.url.strip()
            and endpoint.model.strip()
            and endpoint.key.get_secret_value().strip()
        )

    @model_validator(mode="after")
    def auth_configuration(self) -> Self:
        """Require the credentials needed by the selected mode."""
        self.validate_auth_configuration()
        return self

    def validate_auth_configuration(self) -> None:
        """Validate authentication settings, including explicit copies passed to the app."""
        if self.auth_mode == "token" and not self.auth_tokens:
            raise ValueError("OPTIVOYAGE_AUTH_MODE=token requires OPTIVOYAGE_AUTH_TOKENS")
        if self.auth_mode == "accounts" and len(self.auth_secret.get_secret_value().encode()) < 32:
            raise ValueError(
                "OPTIVOYAGE_AUTH_MODE=accounts requires OPTIVOYAGE_AUTH_SECRET of at least 32 bytes"
            )

    @model_validator(mode="after")
    def dataset_selection(self) -> Self:
        """Reject explicitly configured presets together with named imports."""
        if self.dataset is not None:
            if "preset" in self.model_fields_set:
                raise ValueError("OPTIVOYAGE_DATASET and OPTIVOYAGE_PRESET are mutually exclusive")
            from optivoyage.data.importing import validate_name

            validate_name(self.dataset)
        if self.profile == "free":
            if self.preset != "tiny" or self.dataset is not None:
                raise ValueError("The free profile requires the tiny simulator preset")
            if self.forecaster == "baseline":
                raise ValueError("The free profile requires baked LightGBM forecasts")
            if self.sale_price_calibration != DEFAULT_SALE_PRICE_CALIBRATION:
                raise ValueError("The free profile uses pricing from its baked plans")
            self.job_workers = 1
            self.job_queue_capacity = 1
        return self

    def open_dataset(self) -> "DatasetStore":
        """Open selected data without training; imported model bundles must be prepared."""
        from optivoyage_api.services.bootstrap import open_selected_dataset

        return open_selected_dataset(self)

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> object:
        """Accept comma-separated browser origins, trimming whitespace and empty entries."""
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value


@lru_cache
def get_settings() -> Settings:
    """Load and cache settings from the process environment and local .env file."""
    return Settings()
