"""M3 operations: jobs and SSE, exact plans, frontiers, risk, pricing and timing."""

import json
import threading
import time
from datetime import date, timedelta
from pathlib import Path
from time import perf_counter
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from optivoyage.data import ensure_dataset
from optivoyage.demand import registry
from optivoyage_api.errors import ProblemError
from optivoyage_api.main import create_app
from optivoyage_api.schemas.analytics import JobKind, JobStatus
from optivoyage_api.services.jobs import Commit, JobManager, Progress
from optivoyage_api.settings import Settings

API = "/api/v1"
BUDGET = 50_000_000
TERMINAL = {"succeeded", "failed", "canceled", "expired"}


def wait_job(client: TestClient, job_id: str, timeout: float = 180) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        job: dict[str, Any] = client.get(f"{API}/jobs/{job_id}").json()
        if job["status"] in TERMINAL:
            return job
        time.sleep(0.05)
    raise AssertionError(f"job {job_id} did not finish in {timeout} s")


def run_exact(client: TestClient, **extra: Any) -> dict[str, Any]:
    accepted = client.post(f"{API}/plans", json={"budget": BUDGET, "mode": "exact", **extra})
    assert accepted.status_code == 202, accepted.text
    body = accepted.json()
    job = wait_job(client, body["job_id"])
    assert job["status"] == "succeeded", job
    plan = client.get(f"{API}/plans/{job['result_id']}")
    assert plan.status_code == 200
    result: dict[str, Any] = plan.json()
    return result


def horizon_item(application: FastAPI) -> tuple[str, date]:
    row = application.state.planning_context.items.iloc[0]
    return str(row["product_id"]), row["travel_week"].date()


def test_exact_plan_job_end_to_end(client: TestClient) -> None:
    accepted = client.post(f"{API}/plans", json={"budget": BUDGET, "mode": "exact"})
    assert accepted.status_code == 202
    body = accepted.json()
    assert body["status_url"] == f"{API}/jobs/{body['job_id']}"
    assert body["events_url"] == f"{API}/jobs/{body['job_id']}/events"
    job = wait_job(client, body["job_id"])
    assert job["status"] == "succeeded", job
    assert job["kind"] == "exact_plan"
    assert job["result_type"] == "plan"
    assert job["progress"] == 1
    assert job["started_at"] is not None
    assert job["finished_at"] is not None
    plan = client.get(f"{API}/plans/{job['result_id']}").json()
    metrics = plan["metrics"]
    assert metrics["method"] in {"milp_cvar", "greedy_lagrangian"}
    assert metrics["spend"] <= BUDGET + 1e-6
    assert plan["request"]["mode"] == "exact"
    for key in ("var_95", "cvar_95", "prob_loss"):
        assert metrics[key] is not None
    assert 0 <= metrics["prob_loss"] <= 1
    # Loss-positive convention: the tail mean loss is at least the 95% quantile loss.
    assert metrics["cvar_95"] >= metrics["var_95"] - 1e-6


def test_exact_plan_is_at_least_as_good_as_fast_on_the_same_scenarios(
    client: TestClient,
) -> None:
    exact = run_exact(client, risk_aversion=0)
    fast = client.post(f"{API}/plans", json={"budget": BUDGET, "risk_aversion": 0}).json()
    profits = []
    for plan in (exact, fast):
        report = client.post(
            f"{API}/risk/simulate",
            json={"plan_id": plan["plan_id"], "seed": 11, "n_scenarios": 10_000},
        )
        assert report.status_code == 200
        profits.append(report.json()["expected_profit"])
    # Same seed and scenario model for both; the MILP optimizes that model, the
    # greedy optimizes per-item marginals, so allow a small sampling margin.
    assert profits[0] >= profits[1] - 0.02 * abs(profits[1])


def test_sse_replays_progress_and_closes_after_success(client: TestClient) -> None:
    body = client.post(f"{API}/plans", json={"budget": BUDGET, "mode": "exact"}).json()
    events: list[tuple[str, dict[str, Any]]] = []
    with client.stream("GET", body["events_url"]) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        name = ""
        for line in response.iter_lines():
            if line.startswith("event: "):
                name = line.removeprefix("event: ")
            elif line.startswith("data: "):
                events.append((name, json.loads(line.removeprefix("data: "))))
    assert events, "no events streamed"
    assert events[-1][0] == "succeeded"
    assert events[-1][1]["progress"] == 1
    assert all(name == "progress" for name, _ in events[:-1])
    assert any(data["status"] == "running" for _, data in events)
    progress = [data["progress"] for _, data in events]
    assert progress == sorted(progress)
    for _, data in events:
        assert set(data) == {"job_id", "status", "progress", "message", "at"}
        assert data["job_id"] == body["job_id"]
    # A finished job replays only its terminal event.
    with client.stream("GET", body["events_url"]) as response:
        lines = [line for line in response.iter_lines() if line]
    assert lines[0] == "event: succeeded"
    assert len(lines) == 2


def test_job_problems(client: TestClient) -> None:
    unknown = "00000000-0000-4000-8000-000000000000"
    for method, path in (
        ("GET", f"/jobs/{unknown}"),
        ("DELETE", f"/jobs/{unknown}"),
        ("GET", f"/jobs/{unknown}/events"),
    ):
        response = client.request(method, f"{API}{path}")
        assert response.status_code == 404
        assert response.headers["content-type"] == "application/problem+json"
    assert client.get(f"{API}/jobs/not-a-job").status_code == 422
    body = client.post(f"{API}/plans", json={"budget": BUDGET, "mode": "exact"}).json()
    wait_job(client, body["job_id"])
    conflict = client.delete(f"{API}/jobs/{body['job_id']}")
    assert conflict.status_code == 409
    assert conflict.json()["status"] == 409


def test_cancel_discards_running_work() -> None:
    manager = JobManager(workers=1, ttl_seconds=60, queue_capacity=2)
    started, release = threading.Event(), threading.Event()
    committed: list[str] = []

    def work(progress: Progress) -> Commit:
        progress(0.1, "Working")
        started.set()
        release.wait(5)

        def commit() -> tuple[str, str]:
            committed.append("x")
            return "plan", "p"

        return commit

    try:
        job_id = manager.submit(JobKind.EXACT_PLAN, work).job_id
        assert started.wait(5)
        manager.cancel(job_id)
        release.set()
        time.sleep(0.2)
        job = manager.get(job_id)
        assert job.status == JobStatus.CANCELED
        assert job.result_id is None
        assert committed == []
        with pytest.raises(ProblemError) as error:
            manager.cancel(job_id)
        assert error.value.status == 409
        events = list(manager.events(job_id))
        assert events[0].startswith("event: canceled")
    finally:
        release.set()
        manager.close()


def test_cancel_queued_job_never_runs_and_queue_is_bounded() -> None:
    manager = JobManager(workers=1, ttl_seconds=60, queue_capacity=1)
    release = threading.Event()
    ran: list[str] = []

    def blocking(progress: Progress) -> Commit:
        release.wait(5)
        return lambda: ("plan", "a")

    def queued(progress: Progress) -> Commit:
        ran.append("queued")
        return lambda: ("plan", "b")

    try:
        manager.submit(JobKind.EXACT_PLAN, blocking)
        second = manager.submit(JobKind.EXACT_PLAN, queued).job_id
        with pytest.raises(ProblemError) as error:
            manager.submit(JobKind.EXACT_PLAN, queued)
        assert error.value.status == 503
        manager.cancel(second)
        release.set()
        time.sleep(0.3)
        assert ran == []
        assert manager.get(second).status == JobStatus.CANCELED
    finally:
        release.set()
        manager.close()


def test_failed_job_reports_problem_and_ttl_expires() -> None:
    manager = JobManager(workers=1, ttl_seconds=0.2, queue_capacity=1)

    def broken(progress: Progress) -> Commit:
        raise RuntimeError("secret internals")

    try:
        job_id = manager.submit(JobKind.EXACT_PLAN, broken).job_id
        deadline = time.monotonic() + 5
        while manager.get(job_id).status != JobStatus.FAILED and time.monotonic() < deadline:
            time.sleep(0.01)
        job = manager.get(job_id)
        assert job.status == JobStatus.FAILED
        assert job.error is not None
        assert job.error.status == 500
        assert "secret" not in (job.error.detail or "")
        time.sleep(0.3)
        assert manager.get(job_id).status is JobStatus.EXPIRED
        assert next(manager.events(job_id)).startswith("event: expired")
        time.sleep(0.2)
        with pytest.raises(ProblemError) as error:
            manager.get(job_id)
        assert error.value.status == 404
    finally:
        manager.close()


def test_frontier_job_persists_across_restart(api_settings: Settings, tmp_path: Path) -> None:
    settings = api_settings.model_copy(
        update={"database_url": f"sqlite:///{tmp_path / 'frontier.db'}"}
    )
    with TestClient(create_app(settings)) as client:
        missing = client.post(
            f"{API}/plans/frontier", json={"budget": BUDGET, "destination_ids": ["nowhere"]}
        )
        assert missing.status_code == 422
        assert "destination_ids" in missing.json()["detail"]
        accepted = client.post(
            f"{API}/plans/frontier", json={"budget": BUDGET, "risk_aversions": [0, 1, 4]}
        )
        assert accepted.status_code == 202
        job = wait_job(client, accepted.json()["job_id"])
        assert job["status"] == "succeeded", job
        assert job["kind"] == "frontier"
        assert job["result_type"] == "frontier"
        frontier = client.get(f"{API}/plans/frontier/{job['result_id']}").json()
        assert [point["risk_aversion"] for point in frontier["points"]] == [0, 1, 4]
        for point in frontier["points"]:
            plan = client.get(f"{API}/plans/{point['plan_id']}").json()
            assert point["solver"] == plan["solver"]
            assert point["empty_reason"] == plan["empty_reason"]
        assert 0 <= frontier["knee_index"] < len(frontier["points"])
        for point in frontier["points"]:
            assert point["spend"] <= BUDGET + 1e-6
            assert client.get(f"{API}/plans/{point['plan_id']}").status_code == 200
        # Higher risk aversion never buys a riskier tail (loss-positive CVaR) on the
        # shared reporting draws.
        cvars = [point["cvar_95"] for point in frontier["points"]]
        assert cvars[-1] <= cvars[0] + 0.02 * abs(cvars[0])
    with TestClient(create_app(settings)) as client:
        again = client.get(f"{API}/plans/frontier/{job['result_id']}")
        assert again.status_code == 200
        assert again.json() == frontier
        assert (
            client.get(f"{API}/plans/frontier/{'0' * 8}-0000-4000-8000-{'0' * 12}").status_code
            == 404
        )
        assert client.get(f"{API}/plans/frontier/bad").status_code == 422


def test_risk_simulate_and_stress_catalogue(client: TestClient) -> None:
    catalogue = client.get(f"{API}/risk/stress-tests")
    assert catalogue.status_code == 200
    stresses = catalogue.json()
    ids = [stress["stress_id"] for stress in stresses]
    assert ids
    assert len(ids) == len(set(ids))
    assert {stress["kind"] for stress in stresses} == {
        "destination_shock",
        "cancellation_spike",
        "fx_move",
        "price_war",
        "event_cancelled",
    }
    plan = client.post(f"{API}/plans", json={"budget": BUDGET}).json()
    request = {"plan_id": plan["plan_id"], "seed": 3, "n_scenarios": 2_000}
    first = client.post(f"{API}/risk/simulate", json=request)
    assert first.status_code == 200, first.text
    report = first.json()
    assert report["plan_id"] == plan["plan_id"]
    assert report["n_scenarios"] == 2_000
    assert sum(bin_["count"] for bin_ in report["histogram"]) == 2_000
    assert report["stress_results"] == []
    assert client.post(f"{API}/risk/simulate", json=request).json() == report
    other = client.post(f"{API}/risk/simulate", json={**request, "seed": 4}).json()
    assert other["expected_profit"] != report["expected_profit"]
    stressed = client.post(f"{API}/risk/simulate", json={**request, "stress_ids": ids[:2]})
    assert stressed.status_code == 200
    assert sorted(result["stress_id"] for result in stressed.json()["stress_results"]) == sorted(
        ids[:2]
    )
    for body, status in (
        ({"plan_id": "unknown", "seed": 1}, 404),
        ({**request, "stress_ids": ["no-such-stress"]}, 422),
        ({**request, "n_scenarios": 0}, 422),
        ({**request, "n_scenarios": 50_001}, 422),
        ({"plan_id": plan["plan_id"]}, 422),
    ):
        response = client.post(f"{API}/risk/simulate", json=body)
        assert response.status_code == status, (body, response.text)
        assert response.headers["content-type"] == "application/problem+json"


def test_pricing_and_timing(client: TestClient, application: FastAPI) -> None:
    product_id, week = horizon_item(application)
    for path in ("pricing", "timing"):
        ok = client.get(f"{API}/{path}/{product_id}", params={"travel_week": week.isoformat()})
        assert ok.status_code == 200, ok.text
        body = ok.json()
        assert body["product_id"] == product_id
        assert body["travel_week"] == week.isoformat()
        assert body["points"]
        assert (
            client.get(
                f"{API}/{path}/{product_id}", params={"travel_week": week.isoformat()}
            ).json()
            == body
        )
        for target, params, status in (
            (product_id, {"travel_week": (week + timedelta(days=1)).isoformat()}, 422),
            (product_id, {}, 422),
            ("Bad_Product", {"travel_week": week.isoformat()}, 422),
            ("no-such-product", {"travel_week": week.isoformat()}, 404),
            (product_id, {"travel_week": "2001-01-01"}, 404),
        ):
            response = client.get(f"{API}/{path}/{target}", params=params)
            assert response.status_code == status, (path, target, params, response.text)
            assert response.headers["content-type"] == "application/problem+json"
    pricing = client.get(
        f"{API}/pricing/{product_id}", params={"travel_week": week.isoformat()}
    ).json()
    assert pricing["optimal_price"] >= pricing["unit_cost"] * 0.5
    assert pricing["price_floor"] <= pricing["optimal_price"] <= pricing["price_cap"]
    assert all(point["within_guardrails"] for point in pricing["points"])
    timing = client.get(
        f"{API}/timing/{product_id}", params={"travel_week": week.isoformat()}
    ).json()
    assert timing["recommendation"] in {"buy_now", "wait"}
    assert timing["expected_cost_of_waiting"] == (
        timing["expected_rate_change"] * timing["availability_probability"]
    )
    if timing["weeks_until_expiry"] < 0:
        assert timing["recommendation"] == "wait"


@pytest.mark.slow
def test_small_preset_m3_latency(tmp_path: Path) -> None:
    settings = Settings(
        preset="small",
        environment="test",
        artifacts_dir=tmp_path,
        database_url=f"sqlite:///{tmp_path / 'plans.db'}",
        forecaster="lightgbm",
        _env_file=None,
    )
    # The documented workflow: bootstrap registers the forecaster before the API starts.
    registry.train_and_save(ensure_dataset("small", tmp_path))
    with TestClient(create_app(settings)) as client:
        started = perf_counter()
        exact = run_exact(client)
        exact_s = perf_counter() - started
        started = perf_counter()
        accepted = client.post(f"{API}/plans/frontier", json={"budget": BUDGET})
        job = wait_job(client, accepted.json()["job_id"], timeout=300)
        frontier_s = perf_counter() - started
        assert job["status"] == "succeeded", job
        started = perf_counter()
        risk = client.post(
            f"{API}/risk/simulate",
            json={"plan_id": exact["plan_id"], "seed": 5, "n_scenarios": 10_000},
        )
        risk_s = perf_counter() - started
        assert risk.status_code == 200
        print(f"exact {exact_s:.2f} s, frontier {frontier_s:.2f} s, risk 10k {risk_s:.2f} s")
        assert exact_s < 30
        assert frontier_s < 90
        assert risk_s < 2


def test_empty_exact_plan_explains_missing_open_offers(client: TestClient) -> None:
    plan = run_exact(client, destination_ids=[])
    assert plan["lines"] == []
    assert plan["empty_reason"] == "no_open_offers"
    assert plan["metrics"]["expected_roi"] is None
    assert plan["solver"]["status"] == "fallback"
    assert plan["solver"]["time_limit_s"] is None


def test_exact_solver_failure_reports_greedy_fallback(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def failed(*args: object, **kwargs: object) -> None:
        raise RuntimeError("solver failed for fixture")

    monkeypatch.setattr("optivoyage.optimize.milp.milp", failed)
    plan = run_exact(client)
    assert plan["solver"]["requested"] == "exact"
    assert plan["solver"]["actual"] == "greedy_lagrangian"
    assert plan["solver"]["status"] == "fallback"
    assert plan["solver"]["gap"] is None
    assert plan["solver"]["time_limit_s"] == 300
    assert "solver failed for fixture" in plan["solver"]["fallback_reason"]


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/plans", {"budget": BUDGET, "mode": "exact"}),
        ("/plans/frontier", {"budget": BUDGET, "risk_aversions": [0]}),
        ("/backtests", {"budget": BUDGET, "seed": 7, "strategies": ["proportional"]}),
    ],
)
def test_job_submissions_deduplicate_queued_requests(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, path: str, body: dict[str, object]
) -> None:
    manager: JobManager = client.app.state.jobs
    release = threading.Event()
    executor_submit = manager._executor.submit

    def postpone(fn: object, *args: object, **kwargs: object) -> object:
        def blocked() -> None:
            assert release.wait(5)
            assert callable(fn)
            fn(*args, **kwargs)

        return executor_submit(blocked)

    monkeypatch.setattr(manager._executor, "submit", postpone)
    try:
        first = client.post(f"{API}{path}", json=body)
        assert first.status_code == 202, first.text
        assert client.get(first.json()["status_url"]).json()["status"] == "queued"
        retry = client.post(f"{API}{path}", json=body)
        assert retry.status_code == 200
        assert retry.json() == first.json()
        headers = {"Idempotency-Key": "comparison"}
        keyed = client.post(f"{API}{path}", json=body, headers=headers)
        assert keyed.status_code == 200
        assert keyed.json() == first.json()
        conflict = client.post(f"{API}{path}", json={**body, "budget": BUDGET / 2}, headers=headers)
        assert conflict.status_code == 409, conflict.text
        assert "Idempotency-Key" in conflict.json()["detail"]
        assert client.delete(first.json()["status_url"]).status_code == 204
        replay = client.post(f"{API}{path}", json=body, headers=headers)
        assert replay.status_code == 200
        assert replay.json() == first.json()
    finally:
        release.set()
