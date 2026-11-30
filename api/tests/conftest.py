"""Isolated tiny datasets for API lifespans."""

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from optivoyage.data.store import ensure_dataset
from optivoyage.demand import registry
from optivoyage_api.main import create_app
from optivoyage_api.settings import Settings


@pytest.fixture(scope="session")
def api_settings(tmp_path_factory: pytest.TempPathFactory) -> Settings:
    root = tmp_path_factory.mktemp("api")
    return Settings(
        environment="test",
        preset="tiny",
        forecaster="baseline",
        artifacts_dir=root,
        database_url=f"sqlite:///{root / 'plans.db'}",
        # Suites issue many requests per app; limits are covered in test_security.py.
        rate_limit_requests_per_minute=0,
        rate_limit_writes_per_minute=0,
        _env_file=None,
    )


@pytest.fixture(scope="session")
def small_lightgbm_settings(tmp_path_factory: pytest.TempPathFactory) -> Settings:
    """Register the small-preset model before app startup and request latency measurements."""
    root = tmp_path_factory.mktemp("small_lightgbm")
    registry.train_and_save(ensure_dataset("small", root))
    return Settings(
        environment="test",
        preset="small",
        forecaster="lightgbm",
        artifacts_dir=root,
        database_url=f"sqlite:///{root / 'plans.db'}",
        _env_file=None,
    )


@pytest.fixture
def application(api_settings: Settings) -> FastAPI:
    return create_app(api_settings)


@pytest.fixture
def client(application: FastAPI) -> Iterator[TestClient]:
    with TestClient(application) as value:
        yield value


def pytest_configure(config: pytest.Config) -> None:
    """Register the optional database integration marker for strict marker validation."""
    config.addinivalue_line("markers", "postgres: requires OPTIVOYAGE_TEST_POSTGRES_URL")
