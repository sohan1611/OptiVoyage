from fastapi.testclient import TestClient

from optivoyage import __version__ as engine_version
from optivoyage_api import __version__
from optivoyage_api.errors import ProblemError
from optivoyage_api.main import create_app
from optivoyage_api.settings import Settings


def test_health(api_settings: Settings) -> None:
    with TestClient(create_app(api_settings)) as client:
        response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "version": __version__,
        "engine_version": engine_version,
        "environment": "test",
    }


def test_unknown_route(api_settings: Settings) -> None:
    with TestClient(create_app(api_settings)) as client:
        response = client.get("/api/v1/missing")
    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json() == {
        "type": "about:blank",
        "title": "Not Found",
        "status": 404,
        "detail": "Not Found",
        "instance": "/api/v1/missing",
    }


def test_validation_problem(api_settings: Settings) -> None:
    application = create_app(api_settings)

    @application.get("/api/v1/test-validation")
    def validate(count: int) -> dict[str, int]:
        return {"count": count}

    with TestClient(application) as client:
        response = client.get("/api/v1/test-validation", params={"count": "invalid"})
    assert response.status_code == 422
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert body["title"]
    assert body["status"] == 422
    assert body["instance"] == "/api/v1/test-validation"
    assert body["errors"][0]["loc"] == ["query", "count"]


def test_explicit_problem(api_settings: Settings) -> None:
    application = create_app(api_settings)

    @application.get("/api/v1/test-problem")
    def fail() -> None:
        raise ProblemError(409, "Inventory conflict", "Refresh the inventory.", "urn:inventory")

    with TestClient(application) as client:
        response = client.get("/api/v1/test-problem")
    assert response.status_code == 409
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json() == {
        "type": "urn:inventory",
        "title": "Inventory conflict",
        "status": 409,
        "detail": "Refresh the inventory.",
        "instance": "/api/v1/test-problem",
    }
