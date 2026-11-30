"""Production controls: bounded requests, rate limits, headers, CORS, readiness, backups."""

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from optivoyage_api.backup import export_database, restore_database
from optivoyage_api.db.models import Plan
from optivoyage_api.db.session import open_database
from optivoyage_api.main import create_app
from optivoyage_api.settings import Settings


@pytest.fixture
def limited(api_settings: Settings) -> Iterator[TestClient]:
    settings = api_settings.model_copy(
        update={
            "rate_limit_requests_per_minute": 4,
            "rate_limit_writes_per_minute": 2,
            "max_request_bytes": 2048,
            "cors_origins": ["https://web.example"],
        }
    )
    with TestClient(create_app(settings)) as client:
        yield client


def test_security_headers_and_request_ids(client: TestClient) -> None:
    response = client.get("/api/v1/meta", headers={"X-Request-ID": "trace-12345678"})
    headers = response.headers
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["referrer-policy"] == "no-referrer"
    assert "frame-ancestors 'none'" in headers["content-security-policy"]
    assert headers["x-request-id"] == "trace-12345678"
    assert "strict-transport-security" not in headers
    invented = client.get("/api/v1/health", headers={"X-Request-ID": "bad id\n"})
    assert len(invented.headers["x-request-id"]) == 32
    assert "content-security-policy" not in client.get("/api/docs").headers


def test_production_adds_hsts(api_settings: Settings) -> None:
    settings = api_settings.model_copy(update={"environment": "prod"})
    with TestClient(create_app(settings)) as client:
        assert "max-age" in client.get("/api/v1/health").headers["strict-transport-security"]


def test_oversized_bodies_are_rejected_before_parsing(limited: TestClient) -> None:
    response = limited.post("/api/v1/plans", content=b"x" * 4096)
    assert response.status_code == 413
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["title"] == "Payload Too Large"
    upload = limited.post(
        "/api/v1/imports/preview", files=[("files", ("a.csv", b"a\n" * 2000, "text/csv"))]
    )
    assert upload.status_code == 200


def test_rate_limits_writes_and_requests_but_not_health(limited: TestClient) -> None:
    origin = {"Origin": "https://web.example"}
    assert limited.post("/api/v1/plans", json={"budget": 1}).status_code == 201
    assert limited.post("/api/v1/plans", json={"budget": 1}).status_code == 201
    blocked = limited.post("/api/v1/plans", json={"budget": 1}, headers=origin)
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) >= 1
    assert blocked.headers["access-control-allow-origin"] == "https://web.example"
    assert limited.get("/api/v1/meta").status_code == 200
    assert limited.get("/api/v1/meta").status_code == 429
    for _ in range(5):
        assert limited.get("/api/v1/health").status_code == 200
    other = limited.get("/api/v1/meta", headers={"X-Forwarded-For": "203.0.113.9"})
    assert other.status_code == 200


def test_cors_allows_only_listed_origins_methods_and_headers(limited: TestClient) -> None:
    preflight = limited.options(
        "/api/v1/plans",
        headers={
            "Origin": "https://web.example",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,idempotency-key",
        },
    )
    assert preflight.status_code == 200
    assert "Authorization" in preflight.headers["access-control-allow-headers"]
    rejected = limited.options(
        "/api/v1/plans",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"},
    )
    assert rejected.status_code == 400
    put = limited.options(
        "/api/v1/plans",
        headers={"Origin": "https://web.example", "Access-Control-Request-Method": "PUT"},
    )
    assert put.status_code == 400


def test_readiness_is_separate_from_liveness(api_settings: Settings) -> None:
    application = create_app(api_settings)
    cold = TestClient(application)
    assert cold.get("/api/v1/health").status_code == 200
    not_ready = cold.get("/api/v1/ready")
    assert not_ready.status_code == 503
    assert not_ready.json()["checks"]["dataset"]["ok"] is False
    with TestClient(application) as client:
        body = client.get("/api/v1/ready").json()
        assert body["status"] == "ready"
        assert {name for name, check in body["checks"].items() if check["ok"]} == {
            "dataset",
            "database",
            "jobs",
        }
        assert set(body["jobs"]) == {"active", "succeeded", "failed", "canceled"}


def test_backup_restore_drill(client: TestClient, api_settings: Settings, tmp_path: Path) -> None:
    plan_id = client.post("/api/v1/plans", json={"budget": 50_000_000}).json()["plan_id"]
    source = client.app.state.database  # type: ignore[attr-defined]
    backup = tmp_path / "backup.jsonl"
    counts = export_database(source, backup)
    assert counts["plans"] >= 1
    assert json.loads(backup.read_text(encoding="utf-8").splitlines()[0])["format"]
    target = open_database(f"sqlite:///{tmp_path / 'restored.db'}")
    try:
        assert restore_database(target, backup) == counts
        with target.connect() as connection:
            restored = connection.execute(select(Plan).where(Plan.plan_id == plan_id)).first()
            assert restored is not None
            assert (
                connection.execute(select(func.count()).select_from(Plan)).scalar_one()
                == (counts["plans"])
            )
        with pytest.raises(ValueError, match="not empty"):
            restore_database(target, backup)
    finally:
        target.dispose()
