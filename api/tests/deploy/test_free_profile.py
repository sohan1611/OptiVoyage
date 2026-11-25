"""Lossless tiny planning inputs and explicit resource limits for free hosting."""

from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from optivoyage.data import DatasetStore, ensure_dataset
from optivoyage.demand import registry
from optivoyage.pipeline.planning import PlanningContext
from optivoyage_api.__main__ import prepare_artifacts
from optivoyage_api.main import create_app
from optivoyage_api.schemas.m4 import BacktestReport, BacktestRequest
from optivoyage_api.services import memory
from optivoyage_api.services.memory import ComputeGate
from optivoyage_api.services.snapshot import load_snapshot, save_snapshot
from optivoyage_api.settings import Settings


@pytest.fixture(scope="module")
def prepared(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, PlanningContext]:
    root = tmp_path_factory.mktemp("free-profile")
    store = ensure_dataset("tiny", root)
    from optivoyage.demand.backtest import run_backtest
    from optivoyage.demand.evaluation import evaluate_forecast
    from optivoyage.demand.lgbm import ForecasterOptions

    options: ForecasterOptions = {
        "backend": "fourier",
        "n_jobs": 1,
        "num_boost_round": 20,
        "early_stopping_rounds": 5,
    }
    evaluated = evaluate_forecast(
        DatasetStore.open(root, store.path.name, allow_hidden=True),
        run_backtest(store, model_options=options),
    )
    registry.train_and_save(store, report=evaluated, model_options=options)
    context = PlanningContext.build(store, forecaster="lightgbm")
    report = BacktestReport(
        request=BacktestRequest(budget=50_000_000, seed=7),
        results=[],
        summary=[],
        generated_at=datetime(2026, 11, 25, tzinfo=UTC),
        simulated=True,
    )
    (root / "free-backtest.json").write_text(report.model_dump_json(), encoding="utf-8")
    save_snapshot(context, root)
    return root, context


def settings(root: Path, profile: str, database: Path) -> Settings:
    return Settings(
        preset="tiny",
        profile=profile,
        baked_preset="tiny",
        forecaster="lightgbm",
        artifacts_dir=root,
        database_url=f"sqlite:///{database.as_posix()}",
        _env_file=None,
    )


def wait_plan(client: TestClient, identifier: str) -> dict[str, object]:
    import time

    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        job = client.get(f"/api/v1/jobs/{identifier}").json()
        if job["status"] == "succeeded":
            return dict(client.get(f"/api/v1/plans/{job['result_id']}").json())
        assert job["status"] not in {"failed", "cancelled"}, job
        time.sleep(0.01)
    raise AssertionError("Exact plan did not finish")


@pytest.mark.parametrize("mode", ["fast", "exact"])
def test_plans_have_identical_numbers(
    prepared: tuple[Path, PlanningContext], tmp_path: Path, mode: str
) -> None:
    root, _ = prepared
    plans = []
    for profile in ("normal", "free"):
        with TestClient(
            create_app(settings(root, profile, tmp_path / f"{profile}-{mode}.db"))
        ) as client:
            response = client.post("/api/v1/plans", json={"budget": 50_000_000, "mode": mode})
            assert response.status_code == (202 if mode == "exact" else 201), response.text
            plan = (
                wait_plan(client, response.json()["job_id"]) if mode == "exact" else response.json()
            )
            # Runtime durations, UUIDs and creation timestamps are not portfolio economics.
            metrics = dict(plan["metrics"])
            metrics.pop("solve_ms")
            lines = [
                {key: value for key, value in line.items() if key != "line_id"}
                for line in plan["lines"]
            ]
            plans.append((metrics, plan["allocation"], lines))
    assert plans[0] == plans[1]


def test_free_startup_only_reads_baked_artifacts(
    prepared: tuple[Path, PlanningContext], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from optivoyage_api import __main__ as entrypoint

    root, _ = prepared
    forbidden = Mock(
        side_effect=AssertionError("Runtime must not train or rebuild planning inputs")
    )
    monkeypatch.setattr(PlanningContext, "build", forbidden)
    monkeypatch.setattr(entrypoint, "load_latest", forbidden)
    monkeypatch.setattr(registry, "train_and_save", forbidden)
    config = settings(root, "free", tmp_path / "free.db")
    prepare_artifacts(config)
    with TestClient(create_app(config)) as client:
        assert client.get("/api/v1/health").status_code == 200
        assert client.get("/api/v1/forecasts/heatmap").status_code == 200
        assert client.get("/api/v1/models/metrics").status_code == 200
        assert client.get("/api/v1/backtests/latest").json() == BacktestReport.model_validate_json(
            (root / "free-backtest.json").read_text(encoding="utf-8")
        ).model_dump(mode="json")
        before = list(client.app.state.jobs._records)
        for path, body in [
            ("/backtests", {"budget": 50_000_000, "seed": 7}),
            ("/plans/frontier", {"budget": 50_000_000}),
            ("/risk/simulate", {"plan_id": "unused", "seed": 7, "n_scenarios": 10_001}),
            ("/risk/simulate", {"plan_id": "unused", "seed": 7, "stress_ids": ["anything"]}),
        ]:
            response = client.post("/api/v1" + path, json=body)
            assert response.status_code == 503, response.text
            assert response.headers["content-type"] == "application/problem+json"
            assert response.json()["detail"]
        assert client.get("/api/v1/forecasts/items/unused").status_code == 503
        assert list(client.app.state.jobs._records) == before
    forbidden.assert_not_called()


def test_free_risk_stays_deterministic(
    prepared: tuple[Path, PlanningContext], tmp_path: Path
) -> None:
    root, _ = prepared
    reports = []
    for profile in ("normal", "free"):
        with TestClient(
            create_app(settings(root, profile, tmp_path / f"{profile}-risk.db"))
        ) as client:
            plan = client.post("/api/v1/plans", json={"budget": 50_000_000}).json()
            response = client.post(
                "/api/v1/risk/simulate",
                json={"plan_id": plan["plan_id"], "seed": 7, "n_scenarios": 10_000},
            )
            assert response.status_code == 200, response.text
            report = response.json()
            report.pop("plan_id")
            reports.append(report)
    assert reports[0] == reports[1]


def test_snapshot_rejects_mismatched_identity(
    prepared: tuple[Path, PlanningContext], tmp_path: Path
) -> None:
    root, context = prepared
    with pytest.raises(RuntimeError, match="baked planning"):
        load_snapshot(context.store, tmp_path)
    manifest = root / "planning" / "manifest.json"
    original = manifest.read_text(encoding="utf-8")
    try:
        manifest.write_text(
            original.replace(context.store.path.name, "wrong-dataset"), encoding="utf-8"
        )
        with pytest.raises(RuntimeError, match="do not match"):
            load_snapshot(context.store, root)
    finally:
        manifest.write_text(original, encoding="utf-8")


def test_profile_configuration() -> None:
    assert Settings(_env_file=None).profile == "normal"
    free = Settings(
        profile="free", preset="tiny", job_workers=9, job_queue_capacity=32, _env_file=None
    )
    assert (free.job_workers, free.job_queue_capacity) == (1, 1)
    with pytest.raises(ValidationError, match="tiny"):
        Settings(profile="free", preset="small", _env_file=None)
    with pytest.raises(ValidationError, match="LightGBM"):
        Settings(profile="free", preset="tiny", forecaster="baseline", _env_file=None)
    with pytest.raises(ValidationError):
        Settings(profile="unknown", _env_file=None)


def test_compute_gate_rejects_overlap_and_releases_after_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from optivoyage_api.errors import ProblemError

    release = Mock()
    monkeypatch.setattr(memory, "release_memory", release)
    gate = ComputeGate()

    def fail_inside_gate() -> None:
        with gate:
            with pytest.raises(ProblemError) as failure, gate:
                pytest.fail("Concurrent computations must not start")
            assert failure.value.status == 503
            raise ValueError("failed")

    with pytest.raises(ValueError, match="failed"):
        fail_inside_gate()
    with gate:
        pass
    assert release.call_count == 2


def test_free_entrypoint_ignores_server_worker_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys

    from optivoyage_api import __main__ as entrypoint

    config = Settings(profile="free", preset="tiny", _env_file=None)
    run = Mock()
    monkeypatch.setenv("WEB_CONCURRENCY", "8")
    monkeypatch.setattr(sys, "argv", ["optivoyage_api", "--host", "0.0.0.0"])
    monkeypatch.setattr(entrypoint, "get_settings", lambda: config)
    monkeypatch.setattr(entrypoint.uvicorn, "run", run)
    entrypoint.main()
    run.assert_called_once_with(
        "optivoyage_api.main:create_app", factory=True, host="0.0.0.0", port=config.port, workers=1
    )
