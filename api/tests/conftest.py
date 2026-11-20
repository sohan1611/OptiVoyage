"""Isolated tiny datasets for API lifespans."""

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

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
