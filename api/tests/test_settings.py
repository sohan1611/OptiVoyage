"""Forecaster environment selection and fast baseline application lifespans."""

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from optivoyage.demand.baseline import SeasonalNaiveForecaster
from optivoyage.pipeline import planning
from optivoyage_api.main import create_app
from optivoyage_api.settings import Settings


def test_forecaster_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPTIVOYAGE_FORECASTER", raising=False)
    assert Settings(_env_file=None).forecaster == "auto"
    for mode in ("baseline", "lightgbm", "auto"):
        monkeypatch.setenv("OPTIVOYAGE_FORECASTER", mode)
        assert Settings(_env_file=None).forecaster == mode
    monkeypatch.setenv("OPTIVOYAGE_FORECASTER", "invalid")
    with pytest.raises(ValidationError, match="forecaster"):
        Settings(_env_file=None)


def test_accounts_requires_a_32_byte_signing_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPTIVOYAGE_AUTH_MODE", "accounts")
    monkeypatch.delenv("OPTIVOYAGE_AUTH_SECRET", raising=False)
    with pytest.raises(ValidationError, match="OPTIVOYAGE_AUTH_SECRET"):
        Settings(_env_file=None)
    monkeypatch.setenv("OPTIVOYAGE_AUTH_SECRET", "x" * 31)
    with pytest.raises(ValidationError, match="OPTIVOYAGE_AUTH_SECRET"):
        Settings(_env_file=None)
    monkeypatch.setenv("OPTIVOYAGE_AUTH_SECRET", "x" * 32)
    assert Settings(_env_file=None).allow_signup


def test_baseline_app_never_loads_or_trains_models(
    api_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("Baseline mode must not load or train probabilistic models")

    monkeypatch.setattr(planning, "load_latest", forbidden)
    monkeypatch.setattr(planning, "train_and_save", forbidden)
    application = create_app(api_settings)
    with TestClient(application) as client:
        assert isinstance(application.state.planning_context.forecaster, SeasonalNaiveForecaster)
        assert client.get("/api/v1/health").status_code == 200
