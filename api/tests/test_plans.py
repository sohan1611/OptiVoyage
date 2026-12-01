"""Contract-shaped catalog responses, plan retrieval and error handling."""

from time import perf_counter
from typing import cast

import pytest
from fastapi.testclient import TestClient

from optivoyage.demand.lgbm import LightGBMQuantileForecaster
from optivoyage.pipeline.planning import PlanningContext
from optivoyage_api.main import create_app
from optivoyage_api.schemas.models import DestinationList, MetaResponse, PlanResponse, ProductPage
from optivoyage_api.settings import Settings


def test_meta_and_catalog(client: TestClient) -> None:
    metadata = client.get("/api/v1/meta")
    assert metadata.status_code == 200
    meta = MetaResponse.model_validate(metadata.json())
    assert meta.default_budget == 50_000_000
    assert meta.dataset.preset == "tiny"
    assert meta.dataset.simulated is True
    assert "simulator" in meta.dataset.source
    assert meta.build.profile == "normal"
    assert meta.build.compute_mode == "live"
    assert meta.build.engine_version == meta.engine_version
    assert not meta.capabilities["assistant"].available
    assert not meta.capabilities["accounts"].available
    assert all(
        value.available and value.reason is None and value.alternative is None
        for name, value in meta.capabilities.items()
        if name not in {"assistant", "accounts"}
    )
    destinations = client.get("/api/v1/catalog/destinations")
    assert destinations.status_code == 200
    items = DestinationList.model_validate(destinations.json()).items
    assert len(items) == meta.counts.destinations
    assert sum(item.open_offer_count for item in items) == meta.counts.open_offers
    response = client.get(
        "/api/v1/catalog/products",
        params={"destination_id": "goa", "kind": "hotel_room", "limit": 1},
    )
    assert response.status_code == 200
    page = ProductPage.model_validate(response.json())
    assert page.limit == 1
    assert page.offset == 0
    assert page.total > 1
    assert len(page.items) == 1
    assert page.items[0].destination_id == "goa"
    assert page.items[0].origin is None
    assert client.get("/api/v1/catalog/products", params={"offset": 10000}).json()["items"] == []


def test_create_and_get_plan(client: TestClient) -> None:
    response = client.post("/api/v1/plans", json={"budget": 50_000_000})
    assert response.status_code == 201
    plan = PlanResponse.model_validate(response.json())
    assert plan.request.risk_aversion == 0.5
    assert plan.metrics.spend <= 50_000_000
    assert plan.solver.requested == "fast"
    assert plan.solver.status == "heuristic"
    assert plan.solver.actual == plan.metrics.method == "greedy_lagrangian"
    assert plan.empty_reason is None
    for field in ("var_95", "cvar_95", "prob_loss"):
        assert response.json()["metrics"][field] is None
    assert plan.metrics.candidates_considered > len(plan.lines) > 0
    assert client.get(f"/api/v1/plans/{plan.plan_id}").json() == response.json()
    filtered = client.post(
        "/api/v1/plans",
        json={
            "budget": 1_000_000,
            "destination_ids": ["goa"],
            "kinds": ["hotel_room"],
            "horizon_start": "2026-12-07",
            "horizon_end": "2027-01-04",
        },
    )
    assert filtered.status_code == 201
    assert all(
        line["destination_id"] == "goa" and line["kind"] == "hotel_room"
        for line in filtered.json()["lines"]
    )


def test_live_plan_uses_sale_price_calibration_setting(api_settings: Settings) -> None:
    baseline_settings = api_settings.model_copy(update={"sale_price_calibration": False})
    calibrated_settings = api_settings.model_copy(update={"sale_price_calibration": True})
    baseline_app = create_app(baseline_settings)
    with TestClient(baseline_app):
        baseline = cast(PlanningContext, baseline_app.state.planning_context).items.set_index(
            "item_id"
        )
    calibrated_app = create_app(calibrated_settings)
    with TestClient(calibrated_app) as value:
        adjusted = cast(PlanningContext, calibrated_app.state.planning_context).items.set_index(
            "item_id"
        )
        assert not adjusted["selling_price"].equals(baseline["selling_price"])
        assert adjusted["unit_cost"].equals(baseline["unit_cost"])
        assert adjusted["salvage_value"].equals(baseline["salvage_value"])
        response = value.post("/api/v1/plans", json={"budget": 50_000_000})
        assert response.status_code == 201
        plan = PlanResponse.model_validate(response.json())
        assert plan.lines
        for line in plan.lines:
            assert line.selling_price == adjusted.loc[line.line_id, "selling_price"]


@pytest.mark.parametrize(
    ("method", "path", "body", "status"),
    [
        ("GET", "/plans/unknown", None, 404),
        ("POST", "/plans", {"budget": 0}, 422),
        ("POST", "/plans", {"budget": 1, "max_destination_share": -0.01}, 422),
        (
            "POST",
            "/plans",
            {"budget": 1, "horizon_start": "2027-01-04", "horizon_end": "2026-12-07"},
            422,
        ),
        ("GET", "/catalog/products?kind=invalid", None, 422),
        ("GET", "/catalog/products?limit=501", None, 422),
    ],
)
def test_problems(
    client: TestClient, method: str, path: str, body: dict | None, status: int
) -> None:
    response = client.request(method, "/api/v1" + path, json=body)
    assert response.status_code == status
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["status"] == status


def test_lru_eviction(client: TestClient) -> None:
    first = client.post("/api/v1/plans", json={"budget": 1}).json()["plan_id"]
    second = client.post("/api/v1/plans", json={"budget": 1}).json()["plan_id"]
    for _ in range(48):
        assert client.post("/api/v1/plans", json={"budget": 1}).status_code == 201
    assert client.get(f"/api/v1/plans/{first}").status_code == 200
    assert client.post("/api/v1/plans", json={"budget": 1}).status_code == 201
    assert second not in client.app.state.plan_cache._plans
    assert client.get(f"/api/v1/plans/{second}").status_code == 200
    assert client.get(f"/api/v1/plans/{first}").status_code == 200


@pytest.mark.slow
def test_small_warm_plan(small_lightgbm_settings: Settings) -> None:
    application = create_app(small_lightgbm_settings)
    with TestClient(application) as client:
        assert isinstance(application.state.planning_context.forecaster, LightGBMQuantileForecaster)
        assert client.post("/api/v1/plans", json={"budget": 50_000_000}).status_code == 201
        started = perf_counter()
        response = client.post("/api/v1/plans", json={"budget": 50_000_000})
        elapsed = (perf_counter() - started) * 1000
        assert response.status_code == 201
        assert elapsed < 300, f"Warm plan took {elapsed:.1f} ms"


@pytest.mark.parametrize(
    ("payload", "field"),
    [
        ('{"budget": -1}', "budget"),
        ('{"budget": 0}', "budget"),
        ('{"budget": true}', "budget"),
        ('{"budget": NaN}', "budget"),
        ('{"budget": Infinity}', "budget"),
        ('{"budget": 1e100}', "budget"),
        ('{"budget": 100000, "horizon_start": "2026-12-08"}', "horizon_start"),
        ('{"budget": 100000, "horizon_start": "2026-12-07T00:00:00"}', "horizon_start"),
        ('{"budget": 100000, "destination_ids": ["unknown"]}', "destination_ids"),
        ('{"budget": 100000, "risk_aversion": 101}', "risk_aversion"),
        ('{"budget": 100000, "alpha": 0.996}', "alpha"),
    ],
)
def test_plan_input_boundaries(client: TestClient, payload: str, field: str) -> None:
    response = client.post(
        "/api/v1/plans", content=payload, headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 422, response.text
    assert response.headers["Content-Type"] == "application/problem+json"
    assert field in response.json()["detail"]


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        ({"budget": 1}, "budget_below_cheapest_lot"),
        ({"budget": 50_000_000, "max_supplier_share": 0}, "caps_exclude_everything"),
        ({"budget": 50_000_000, "destination_ids": []}, "no_open_offers"),
    ],
)
def test_empty_plans_explain_unspent_budget(
    client: TestClient, body: dict[str, object], reason: str
) -> None:
    response = client.post("/api/v1/plans", json=body)
    assert response.status_code == 201, response.text
    plan = response.json()
    assert plan["lines"] == []
    assert plan["empty_reason"] == reason
    assert plan["metrics"]["expected_roi"] is None


def test_build_sha_precedence(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("RENDER_GIT_COMMIT", raising=False)
    monkeypatch.setenv("OPTIVOYAGE_BUILD_SHA", "local-build")
    assert client.get("/api/v1/meta").json()["build"]["git_sha"] == "local-build"
    monkeypatch.setenv("RENDER_GIT_COMMIT", "deployed-build")
    assert client.get("/api/v1/meta").json()["build"]["git_sha"] == "deployed-build"
