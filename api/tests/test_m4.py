"""Seasonal jobs, durable weekly operations and first-run preparation on a tiny twin."""

import json
import sys
from collections.abc import Iterator
from concurrent.futures import CancelledError
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from typer.testing import CliRunner

from optivoyage.backtest import BacktestReport as EngineReport
from optivoyage.backtest import BacktestRequest as EngineRequest
from optivoyage.backtest import supported_seasons
from optivoyage.backtest.models import BacktestResult as EngineResult
from optivoyage.backtest.models import BacktestSummary as EngineSummary
from optivoyage.backtest.models import StrategyId
from optivoyage.cli import app as cli
from optivoyage.data import DatasetStore, ensure_dataset
from optivoyage.demand import registry
from optivoyage.demand.lgbm import LightGBMQuantileForecaster
from optivoyage.pipeline import planning
from optivoyage_api.db.models import Backtest
from optivoyage_api.db.models import SimSession as SessionRecord
from optivoyage_api.main import create_app
from optivoyage_api.routers import m4
from optivoyage_api.schemas.analytics import JobKind
from optivoyage_api.schemas.m4 import BacktestReport
from optivoyage_api.services import bootstrap
from optivoyage_api.services.jobs import Commit, Progress
from optivoyage_api.settings import Settings

API = "/api/v1"
BUDGET = 5_000_000


@pytest.fixture(scope="module")
def m4_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("m4")
    ensure_dataset("tiny", root)
    return root


@pytest.fixture
def m4_settings(m4_root: Path, tmp_path: Path) -> Settings:
    return Settings(
        environment="test",
        preset="tiny",
        forecaster="baseline",
        artifacts_dir=m4_root,
        database_url=f"sqlite:///{tmp_path / 'm4.db'}",
        job_workers=1,
        _env_file=None,
    )


@pytest.fixture
def m4_application(m4_settings: Settings) -> FastAPI:
    return create_app(m4_settings)


@pytest.fixture
def m4_client(m4_application: FastAPI) -> Iterator[TestClient]:
    with TestClient(m4_application) as client:
        yield client


def problem(response: Any, status: int) -> None:
    assert response.status_code == status, response.text
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["status"] == status


def wait_job(client: TestClient, identifier: str) -> dict[str, Any]:
    deadline = monotonic() + 120
    while monotonic() < deadline:
        value: dict[str, Any] = client.get(f"{API}/jobs/{identifier}").json()
        if value["status"] in {"succeeded", "failed", "cancelled"}:
            return value
        sleep(0.02)
    raise AssertionError("Backtest did not finish")


def create_session(client: TestClient) -> tuple[dict[str, Any], dict[str, Any]]:
    response = client.post(f"{API}/plans", json={"budget": BUDGET})
    assert response.status_code == 201, response.text
    plan = response.json()
    assert plan["lines"]
    response = client.post(f"{API}/sim/sessions", json={"plan_id": plan["plan_id"], "seed": 7})
    assert response.status_code == 201, response.text
    return plan, response.json()


def current_alert(client: TestClient, session: dict[str, Any]) -> dict[str, Any]:
    url = f"{API}/sim/sessions/{session['session_id']}"
    while session["status"] == "running":
        response = client.post(url + "/advance", json={})
        assert response.status_code == 200, response.text
        session = response.json()
        alerts = client.get(url + "/alerts").json()
        opened = [a for a in alerts if a["status"] == "open"]
        if opened:
            result: dict[str, Any] = opened[0]
            return result
    raise AssertionError("Tiny operations plan produced no operational alerts")


def test_backtest_job_get_latest_and_restart(m4_settings: Settings) -> None:
    application = create_app(m4_settings)
    with TestClient(application) as client:
        problem(client.get(f"{API}/backtests/latest"), 404)
        problem(client.get(f"{API}/backtests/{uuid4()}"), 404)
        accepted = client.post(
            f"{API}/backtests",
            json={"budget": BUDGET, "seed": 7, "strategies": ["proportional", "oracle"]},
        )
        assert accepted.status_code == 202, accepted.text
        accepted_body = accepted.json()
        assert set(accepted_body) == {"job_id", "status_url", "events_url"}
        job = wait_job(client, accepted_body["job_id"])
        assert job["status"] == "succeeded", job
        assert job["kind"] == "backtest"
        assert job["result_type"] == "backtest"
        assert job["progress"] == 1
        report_url = f"{API}/backtests/{job['result_id']}"
        response = client.get(report_url)
        assert response.status_code == 200
        report = response.json()
        BacktestReport.model_validate(report)
        assert set(report) == {"request", "results", "summary", "generated_at", "simulated"}
        seasons = [s.value for s in supported_seasons(application.state.planning_context.store)]
        assert report["request"]["seasons"] == seasons
        assert report["request"]["decision_lead_weeks"] == 12
        legacy_request = dict(report["request"])
        del legacy_request["decision_lead_weeks"]
        legacy = BacktestReport.model_validate({**report, "request": legacy_request})
        assert legacy.request.decision_lead_weeks == 8
        assert report["results"]
        assert report["summary"]
        assert {r["season"] for r in report["results"]} == set(seasons)
        assert {r["strategy"] for r in report["summary"]} == set(report["request"]["strategies"])
        assert client.get(f"{API}/backtests/latest").json() == report
        assert application.state.planning_context.store.allow_hidden is False
        with Session(application.state.database) as database:
            record = database.get(Backtest, job["result_id"])
            assert record is not None
            assert json.loads(json.dumps(record.payload)) == report
    with TestClient(create_app(m4_settings)) as client:
        assert client.get(report_url).json() == report
        assert client.get(f"{API}/backtests/latest").json() == report


def test_unsupported_seasons_rejected_before_queueing(
    m4_client: TestClient,
    m4_application: FastAPI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("Invalid seasons must not be queued")

    monkeypatch.setattr(m4_application.state.jobs, "submit", forbidden)
    response = m4_client.post(
        f"{API}/backtests",
        json={"budget": BUDGET, "seed": 7, "seasons": ["diwali_2024", "christmas_2024"]},
    )
    problem(response, 422)
    assert "diwali_2024" in response.json()["detail"]
    assert "christmas_2024" in response.json()["detail"]


@pytest.mark.parametrize("queued", [False, True])
def test_cancel_backtest_never_persists(
    m4_client: TestClient,
    m4_application: FastAPI,
    monkeypatch: pytest.MonkeyPatch,
    queued: bool,
) -> None:
    entered, release, stopped = Event(), Event(), Event()

    def blocked(store: DatasetStore, request: EngineRequest, *, progress: Progress) -> EngineReport:
        entered.set()
        assert release.wait(10)
        try:
            progress(0.3, "Checking cancellation")
        except CancelledError:
            stopped.set()
            raise
        raise AssertionError("Cancelled work must not complete")

    def occupy(progress: Progress) -> Commit:
        entered.set()
        assert release.wait(10)
        return lambda: ("test", "unused")

    monkeypatch.setattr(m4, "run_backtest", blocked)
    if queued:
        m4_application.state.jobs.submit(JobKind.BACKTEST, occupy)
        assert entered.wait(5)
    try:
        accepted = m4_client.post(f"{API}/backtests", json={"budget": BUDGET, "seed": 7})
        assert accepted.status_code == 202
        identifier = accepted.json()["job_id"]
        assert entered.wait(5)
        expected_status = "queued" if queued else "running"
        assert m4_client.get(f"{API}/jobs/{identifier}").json()["status"] == expected_status
        assert m4_client.delete(f"{API}/jobs/{identifier}").status_code == 204
        release.set()
        if not queued:
            assert stopped.wait(5)
        job = wait_job(m4_client, identifier)
        assert job["status"] == "cancelled"
        assert job["result_id"] is None
        problem(m4_client.get(f"{API}/backtests/latest"), 404)
        problem(m4_client.delete(f"{API}/jobs/{identifier}"), 409)
        with Session(m4_application.state.database) as database:
            assert database.scalar(select(func.count()).select_from(Backtest)) == 0
    finally:
        release.set()


@pytest.mark.parametrize(
    "extra",
    [
        {"seasons": []},
        {"seasons": ["summer_2026", "summer_2026"]},
        {"strategies": []},
        {"strategies": ["oracle", "oracle"]},
        {"budget": 0},
        {"risk_aversion": -1},
        {"seed": -1},
        {"seed": True},
    ],
)
def test_invalid_backtest_request(m4_client: TestClient, extra: dict[str, object]) -> None:
    problem(m4_client.post(f"{API}/backtests", json={"budget": BUDGET, "seed": 7, **extra}), 422)


def test_session_clock_pickup_alert_action_timeline_and_restart(m4_settings: Settings) -> None:
    application = create_app(m4_settings)
    with TestClient(application) as client:
        plan, initial = create_session(client)
        url = f"{API}/sim/sessions/{initial['session_id']}"
        assert initial["status"] == "running"
        assert initial["items"] == len(plan["lines"])
        assert client.get(url).json() == initial
        line = plan["lines"][0]
        params = {"product_id": line["product_id"], "travel_week": line["travel_week"]}
        assert client.get(url + "/pickup", params=params).json() == {"weeks": []}
        assert client.get(url + "/alerts").json() == []
        assert client.get(url + "/timeline").json() == []
        alert = current_alert(client, initial)
        before = client.get(url).json()
        timeline_before = client.get(url + "/timeline").json()
        # Invalid operations must leave both the saved ledger and memory cache unchanged.
        problem(
            client.post(
                url + "/actions",
                json={
                    "alert_id": alert["alert_id"],
                    "action": "reprice",
                    "parameters": {"price_multiplier": -1},
                },
            ),
            422,
        )
        assert client.get(url).json() == before
        assert client.get(url + "/timeline").json() == timeline_before
        action = {"alert_id": alert["alert_id"], "action": alert["recommended_action"]}
        applied = client.post(url + "/actions", json=action)
        assert applied.status_code == 200, applied.text
        assert applied.json()["applied"] is True
        problem(client.post(url + "/actions", json=action), 409)
        changed = client.get(url).json()
        pickup = client.get(url + "/pickup", params=params).json()
        assert pickup["weeks"]
        assert all(point["lead"] >= 0 for point in pickup["weeks"])
        alerts = client.get(url + "/alerts").json()
        timeline = client.get(url + "/timeline").json()
        assert len(timeline) > len(timeline_before)
        assert any(
            event["kind"] in {"action", "release", "resale", "markdown"} for event in timeline
        )
        duplicate = client.post(f"{API}/sim/sessions", json={"plan_id": plan["plan_id"], "seed": 7})
        assert duplicate.status_code == 201
        assert duplicate.json() == changed
        with Session(application.state.database) as database:
            record = database.get(SessionRecord, initial["session_id"])
            assert record is not None
            assert json.loads(json.dumps(record.state))["session_id"] == initial["session_id"]
    with TestClient(create_app(m4_settings)) as client:
        assert client.get(url).json() == changed
        assert client.get(url + "/pickup", params=params).json() == pickup
        assert client.get(url + "/alerts").json() == alerts
        assert client.get(url + "/timeline").json() == timeline
        clock = changed
        for _ in range(20):
            if clock["status"] == "finished":
                break
            response = client.post(url + "/advance", json={"weeks": 8})
            assert response.status_code == 200, response.text
            advanced = response.json()
            assert clock["current_week"] <= advanced["current_week"] <= advanced["end_week"]
            clock = advanced
        assert clock["status"] == "finished"
        assert clock["current_week"] == clock["end_week"]
        problem(client.post(url + "/advance", json={}), 409)
        assert client.get(url).json() == clock


def test_session_errors(m4_client: TestClient) -> None:
    problem(m4_client.post(f"{API}/sim/sessions", json={"plan_id": "missing", "seed": 7}), 404)
    plan, session = create_session(m4_client)
    url = f"{API}/sim/sessions/{session['session_id']}"
    start = date.fromisoformat(session["start_week"])
    for invalid in (
        start - timedelta(weeks=1),
        start + timedelta(days=1),
        start + timedelta(weeks=100),
    ):
        problem(
            m4_client.post(
                f"{API}/sim/sessions",
                json={
                    "plan_id": plan["plan_id"],
                    "seed": 7,
                    "start_week": invalid.isoformat(),
                },
            ),
            422,
        )
    for weeks in (0, 9, 1.5, True):
        problem(m4_client.post(url + "/advance", json={"weeks": weeks}), 422)
    problem(m4_client.get(url + "/pickup"), 422)
    problem(
        m4_client.get(
            url + "/pickup", params={"product_id": "missing", "travel_week": start.isoformat()}
        ),
        404,
    )
    problem(
        m4_client.get(
            url + "/pickup",
            params={
                "product_id": "missing",
                "travel_week": (start + timedelta(days=1)).isoformat(),
            },
        ),
        422,
    )
    problem(m4_client.post(url + "/actions", json={"alert_id": "missing", "action": "hold"}), 404)
    problem(
        m4_client.post(url + "/actions", json={"alert_id": "missing", "action": "unknown"}), 422
    )
    for suffix in ("", "/alerts", "/timeline"):
        problem(m4_client.get(f"{API}/sim/sessions/missing{suffix}"), 404)
    problem(m4_client.post(f"{API}/sim/sessions/missing/advance", json={}), 404)
    problem(
        m4_client.post(
            f"{API}/sim/sessions/missing/actions", json={"alert_id": "missing", "action": "hold"}
        ),
        404,
    )
    problem(
        m4_client.get(
            f"{API}/sim/sessions/missing/pickup",
            params={"product_id": "missing", "travel_week": start.isoformat()},
        ),
        404,
    )


def test_bootstrap_registers_reuses_and_api_loads_without_training(
    m4_root: Path,
    m4_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original = registry.train_and_save
    trained: list[str] = []

    def train(store: DatasetStore) -> LightGBMQuantileForecaster:
        model = original(
            store,
            model_options={
                "backend": "fourier",
                "n_jobs": 1,
                "num_boost_round": 3,
                "early_stopping_rounds": 2,
            },
        )
        trained.append(model.version)
        return model

    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("Registered models must be loaded without training")

    monkeypatch.setattr(registry, "train_and_save", train)
    runner = CliRunner()
    result = runner.invoke(cli, ["bootstrap", "--preset", "tiny", "--root", str(m4_root)])
    assert result.exit_code == 0, result.output
    assert len(trained) == 1
    monkeypatch.setattr(registry, "train_and_save", forbidden)
    monkeypatch.setattr(planning, "train_and_save", forbidden)
    result = runner.invoke(cli, ["bootstrap", "--preset", "tiny", "--root", str(m4_root)])
    assert result.exit_code == 0, result.output
    assert "Reusing forecaster" in result.output
    for selection in ("auto", "lightgbm"):
        application = create_app(m4_settings.model_copy(update={"forecaster": selection}))
        with TestClient(application) as client:
            assert client.get(f"{API}/meta").status_code == 200
            assert application.state.planning_context.model_info()["version"] == trained[0]
            assert application.state.planning_context.store.allow_hidden is False


def test_startup_without_registered_model_does_not_train(
    m4_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("Startup must not train a forecaster")

    monkeypatch.setattr("optivoyage_api.main.load_latest", lambda store: None)
    monkeypatch.setattr(planning, "train_and_save", forbidden)
    application = create_app(m4_settings.model_copy(update={"forecaster": "auto"}))
    with TestClient(application):
        assert application.state.planning_context.model_info()["name"] == "seasonal_naive"
    application = create_app(m4_settings.model_copy(update={"forecaster": "lightgbm"}))
    with pytest.raises(RuntimeError, match="bootstrap"), TestClient(application):
        pass


@pytest.mark.parametrize("compute", [False, pytest.param(True, marks=pytest.mark.slow)])
def test_bootstrap_with_backtest_populates_api_database(
    m4_root: Path,
    m4_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    compute: bool,
) -> None:
    store = ensure_dataset("tiny", m4_root)
    if registry.load_latest(store) is None:
        registry.train_and_save(
            store,
            model_options={
                "backend": "fourier",
                "n_jobs": 1,
                "num_boost_round": 3,
                "early_stopping_rounds": 2,
            },
        )
    monkeypatch.setenv("OPTIVOYAGE_DATABASE_URL", m4_settings.database_url)
    monkeypatch.setenv("OPTIVOYAGE_SEED", "7")
    commands: list[list[str]] = []

    def completed(store: DatasetStore, request: EngineRequest) -> EngineReport:
        assert request.budget == 50_000_000
        assert request.seed == 7
        assert request.strategies == tuple(StrategyId)
        assert request.seasons == supported_seasons(store)
        assert request.decision_lead_weeks == 12
        return EngineReport(
            request=request,
            results=tuple(
                EngineResult(
                    strategy=strategy,
                    season=season,
                    spend=0,
                    realized_profit=0,
                    realized_roi=0,
                    sell_through=0,
                    unsold_units=0,
                    unsold_cost=0,
                    lost_sales_units=0,
                    cvar_95=None,
                )
                for season in request.seasons
                for strategy in request.strategies
            ),
            summary=tuple(
                EngineSummary(
                    strategy=strategy,
                    total_realized_profit=0,
                    mean_roi=0,
                    mean_sell_through=0,
                    worst_season_profit=0,
                    share_of_oracle=0,
                )
                for strategy in request.strategies
            ),
            generated_at=datetime.combine(store.config.as_of, time(), UTC),
        )

    if not compute:
        monkeypatch.setattr(bootstrap, "run_backtest", completed)

    def persist(command: list[str], *, check: bool) -> None:
        assert check is True
        assert command[:3] == [sys.executable, "-m", "optivoyage_api.services.bootstrap"]
        commands.append(command)
        with monkeypatch.context() as scoped:
            scoped.setattr(sys, "argv", ["bootstrap", *command[3:]])
            bootstrap.main()

    # Execute the persistence entry point in-process so failures retain their traceback.
    monkeypatch.setattr("optivoyage.cli.subprocess.run", persist)
    result = CliRunner().invoke(
        cli, ["bootstrap", "--preset", "tiny", "--root", str(m4_root), "--with-backtest"]
    )
    assert result.exit_code == 0, result.output
    assert len(commands) == 1
    with TestClient(create_app(m4_settings)) as client:
        report = client.get(f"{API}/backtests/latest")
        assert report.status_code == 200
        parsed = BacktestReport.model_validate(report.json())
        assert parsed.simulated is True
        assert parsed.request.decision_lead_weeks == 12
        assert parsed.results
        assert parsed.summary
