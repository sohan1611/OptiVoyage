"""Cloud origins, runtime ports and reuse of image-baked artifacts."""

import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient
from pydantic import ValidationError

from optivoyage.data import ensure_dataset
from optivoyage_api import __main__ as entrypoint
from optivoyage_api.main import create_app
from optivoyage_api.schemas.analytics import JobKind
from optivoyage_api.settings import Settings

ORIGIN = "https://console.example.com"


@pytest.mark.parametrize("origins", [[], [ORIGIN]])
def test_preflight_and_sse(api_settings: Settings, origins: list[str]) -> None:
    application = create_app(api_settings.model_copy(update={"cors_origins": origins}))
    assert any(m.cls is CORSMiddleware for m in application.user_middleware) == bool(origins)
    with TestClient(application) as client:
        preflight = client.options(
            "/api/v1/plans",
            headers={
                "Origin": ORIGIN,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
        )
        assert preflight.status_code == (200 if origins else 405)
        job = application.state.jobs.submit(
            JobKind.EXACT_PLAN, lambda progress: lambda: ("plan", "p")
        )
        with client.stream("GET", job.events_url, headers={"Origin": ORIGIN}) as stream:
            assert stream.status_code == 200
            assert stream.headers["content-type"].startswith("text/event-stream")
            assert stream.headers["cache-control"] == "no-cache"
            assert stream.headers["x-accel-buffering"] == "no"
            assert "event: succeeded" in "\n".join(stream.iter_lines())
            for headers in (preflight.headers, stream.headers):
                assert "access-control-allow-credentials" not in headers
                if origins:
                    assert headers["access-control-allow-origin"] == ORIGIN
                    assert "Origin" in headers["vary"]
                else:
                    assert "access-control-allow-origin" not in headers
        rejected = client.options(
            "/api/v1/plans",
            headers={
                "Origin": "https://unlisted.example.com",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert "access-control-allow-origin" not in rejected.headers
        assert rejected.status_code == (400 if origins else 405)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("", []),
        (" , ", []),
        (f" {ORIGIN}, https://other.example.com, ", [ORIGIN, "https://other.example.com"]),
    ],
)
def test_cors_environment(monkeypatch: pytest.MonkeyPatch, value: str, expected: list[str]) -> None:
    monkeypatch.setenv("OPTIVOYAGE_CORS_ORIGINS", value)
    assert Settings(_env_file=None).cors_origins == expected


def test_cors_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPTIVOYAGE_CORS_ORIGINS", raising=False)
    assert Settings(_env_file=None).cors_origins == []


@pytest.mark.parametrize("port", [None, "10000"])
def test_port_used_by_server(monkeypatch: pytest.MonkeyPatch, port: str | None) -> None:
    if port is None:
        monkeypatch.delenv("PORT", raising=False)
    else:
        monkeypatch.setenv("PORT", port)
    settings = Settings(_env_file=None)
    monkeypatch.setattr(entrypoint, "get_settings", lambda: settings)
    monkeypatch.setattr(sys, "argv", ["optivoyage_api", "--host", "0.0.0.0", "--bootstrap"])
    prepare, run = Mock(), Mock()
    monkeypatch.setattr(entrypoint, "prepare_artifacts", prepare)
    monkeypatch.setattr(entrypoint.uvicorn, "run", run)
    entrypoint.main()
    prepare.assert_called_once_with(settings)
    run.assert_called_once_with(
        "optivoyage_api.main:create_app", factory=True, host="0.0.0.0", port=int(port or 8000)
    )


@pytest.mark.parametrize("port", ["0", "65536", "invalid"])
def test_invalid_port(monkeypatch: pytest.MonkeyPatch, port: str) -> None:
    monkeypatch.setenv("PORT", port)
    with pytest.raises(ValidationError, match="PORT"):
        Settings(_env_file=None)


@pytest.mark.parametrize("baked", [False, True])
def test_ready_artifacts_skip_cli_and_planning_warmup(
    api_settings: Settings, monkeypatch: pytest.MonkeyPatch, baked: bool
) -> None:
    from optivoyage.pipeline.planning import PlanningContext

    ensure_dataset("tiny", api_settings.artifacts_dir)
    settings = api_settings.model_copy(update={"baked_preset": "tiny" if baked else ""})
    monkeypatch.setattr(entrypoint, "load_latest", lambda store: object())
    run, build = Mock(), Mock()
    monkeypatch.setattr(entrypoint.subprocess, "run", run)
    monkeypatch.setattr(PlanningContext, "build", build)
    entrypoint.prepare_artifacts(settings)
    run.assert_not_called()
    build.assert_not_called()


def test_baked_missing_model_never_retrains(
    api_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    ensure_dataset("tiny", api_settings.artifacts_dir)
    monkeypatch.setattr(entrypoint, "load_latest", lambda store: None)
    run = Mock()
    monkeypatch.setattr(entrypoint.subprocess, "run", run)
    with pytest.raises(RuntimeError, match="rebuild"):
        entrypoint.prepare_artifacts(api_settings.model_copy(update={"baked_preset": "tiny"}))
    run.assert_not_called()


def test_baked_preset_mismatch(api_settings: Settings) -> None:
    with pytest.raises(RuntimeError, match="Preset differs"):
        entrypoint.prepare_artifacts(api_settings.model_copy(update={"baked_preset": "small"}))


def test_unbaked_first_run_uses_cli(
    api_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(entrypoint, "load_latest", lambda store: None)
    run = Mock()
    monkeypatch.setattr(entrypoint.subprocess, "run", run)
    entrypoint.prepare_artifacts(api_settings)
    run.assert_called_once_with(
        [
            sys.executable,
            "-m",
            "optivoyage",
            "bootstrap",
            "--preset",
            "tiny",
            "--root",
            str(api_settings.artifacts_dir),
        ],
        check=True,
    )
    run.side_effect = subprocess.CalledProcessError(1, "bootstrap")
    with pytest.raises(subprocess.CalledProcessError):
        entrypoint.prepare_artifacts(api_settings)


def test_baked_missing_dataset_does_not_simulate(tmp_path: Path) -> None:
    settings = Settings(preset="tiny", baked_preset="tiny", artifacts_dir=tmp_path, _env_file=None)
    with pytest.raises((FileNotFoundError, ValueError)):
        entrypoint.prepare_artifacts(settings)
    assert not (tmp_path / "datasets").exists()


def test_imported_selection_does_not_bootstrap_a_preset(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(dataset="customer", _env_file=None)
    opened, run = Mock(), Mock()
    monkeypatch.setattr(Settings, "open_dataset", opened)
    monkeypatch.setattr(entrypoint.subprocess, "run", run)
    entrypoint.prepare_artifacts(settings)
    opened.assert_called_once()
    run.assert_not_called()
    opened.side_effect = RuntimeError("No registered forecaster")
    with pytest.raises(RuntimeError, match="No registered forecaster"):
        entrypoint.prepare_artifacts(settings)
    run.assert_not_called()
    with pytest.raises(RuntimeError, match="cannot select imported"):
        entrypoint.prepare_artifacts(settings.model_copy(update={"baked_preset": "tiny"}))
