"""Job interruption, tenant-scoped replay and atomic result persistence."""

import json
import os
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from optivoyage.pipeline.planning import PlanningContext, PlanParameters, PlanResult
from optivoyage_api.main import create_app
from optivoyage_api.security.identity import digest
from optivoyage_api.settings import AuthToken, Settings

API = "/api/v1"
POSTGRES_URL = os.environ.get("OPTIVOYAGE_TEST_POSTGRES_URL")


def wait_succeeded(client: TestClient, url: str, headers: dict[str, str]) -> dict[str, object]:
    deadline = monotonic() + 20
    while monotonic() < deadline:
        response = client.get(url, headers=headers)
        assert response.status_code == 200, response.text
        job = response.json()
        if job["status"] in {"succeeded", "failed", "canceled"}:
            assert job["status"] == "succeeded", job
            return dict(job)
        sleep(0.02)
    raise AssertionError("Job did not finish")


@pytest.mark.parametrize(
    "backend",
    [
        "sqlite",
        pytest.param(
            "postgres",
            marks=[
                pytest.mark.postgres,
                pytest.mark.skipif(not POSTGRES_URL, reason="PostgreSQL test URL is unset"),
            ],
        ),
    ],
)
def test_interrupted_job_replays_failure_and_retries_once(
    api_settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, backend: str
) -> None:
    database = POSTGRES_URL if backend == "postgres" else f"sqlite:///{tmp_path / 'jobs.db'}"
    suffix = uuid4().hex
    settings = api_settings.model_copy(
        update={
            "database_url": database,
            "auth_mode": "token",
            "auth_tokens": [
                AuthToken(
                    tenant=f"a-{suffix}", user="owner", role="admin", token_sha256=digest("owner")
                ),
                AuthToken(
                    tenant=f"b-{suffix}", user="other", role="admin", token_sha256=digest("other")
                ),
            ],
        }
    )
    owner = {"Authorization": "Bearer owner", "Idempotency-Key": "exact-1"}
    alias = {**owner, "Idempotency-Key": "exact-alias"}
    other = {"Authorization": "Bearer other"}
    body = {"mode": "exact", "budget": 5_000_000}
    started, release = Event(), Event()
    calls: list[int] = []

    def compute(
        context: PlanningContext,
        params: PlanParameters,
        *,
        seed: int,
        progress: Callable[[float, str], None],
    ) -> PlanResult:
        calls.append(seed)
        if len(calls) == 1:
            progress(0.25, "First attempt")
            started.set()
            assert release.wait(60)
        return context.make_plan(replace(params, mode="fast"))

    monkeypatch.setattr(PlanningContext, "make_exact_plan", compute)
    with TestClient(create_app(settings)) as first:
        try:
            accepted = first.post(f"{API}/plans", json=body, headers=owner)
            assert accepted.status_code == 202, accepted.text
            original = accepted.json()
            assert started.wait(10)
            assert first.get(original["status_url"], headers=owner).json()["status"] == "running"
            assert first.post(f"{API}/plans", json=body, headers=alias).json() == original

            # Start another app while the original worker is still running.
            with TestClient(create_app(settings)) as restarted:
                response = restarted.get(original["status_url"], headers=owner)
                assert response.status_code == 200, response.text
                interrupted = response.json()
                assert interrupted["status"] == "failed"
                assert interrupted["progress"] == 0.25
                assert interrupted["result_id"] is None
                problem = interrupted["error"]
                assert problem["type"].endswith("/job-interrupted")
                assert problem["title"] == "Job interrupted"
                assert (
                    problem["detail"]
                    == "The server restarted before this job finished. Submit it again."
                )
                stream = restarted.get(original["events_url"], headers=owner)
                event, data = stream.text.splitlines()[:2]
                assert event == "event: failed"
                assert json.loads(data.removeprefix("data: "))["error"] == problem
                assert restarted.get(original["status_url"], headers=other).status_code == 404
                assert restarted.get(original["events_url"], headers=other).status_code == 404
                assert restarted.delete(original["status_url"], headers=other).status_code == 404
                conflict = restarted.post(
                    f"{API}/plans", json={**body, "budget": 3_000_000}, headers=owner
                )
                assert conflict.status_code == 409
                response = restarted.post(f"{API}/plans", json=body, headers=owner)
                assert response.status_code == 202, response.text
                replacement = response.json()
                assert replacement["job_id"] != original["job_id"]
                finished = wait_succeeded(restarted, replacement["status_url"], owner)
                assert finished["result_type"] == "plan"
                replay = restarted.post(f"{API}/plans", json=body, headers=alias)
                assert replay.status_code == 200
                assert replay.json() == replacement
        finally:
            release.set()

    with TestClient(create_app(settings)) as restarted:
        replay = restarted.post(f"{API}/plans", json=body, headers=owner)
        assert replay.status_code == 200
        assert replay.json() == replacement
        assert restarted.get(replacement["status_url"], headers=owner).json() == finished
        assert (
            restarted.get(f"{API}/plans/{finished['result_id']}", headers=owner).status_code == 200
        )
        audit = restarted.get(f"{API}/audit", params={"entity": "plan"}, headers=owner).json()
        assert [(row["action"], row["entity_id"]) for row in audit["items"]] == [
            ("create", finished["result_id"])
        ]
    assert len(calls) == 2
