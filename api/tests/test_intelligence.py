"""Real forecast, opportunity and evaluated bundle responses on isolated datasets."""

import json
from dataclasses import replace
from time import perf_counter

import pytest
from fastapi.testclient import TestClient

from optivoyage.data.store import DatasetStore, ensure_dataset
from optivoyage.demand.backtest import run_backtest
from optivoyage.demand.evaluation import evaluate_forecast
from optivoyage.demand.lgbm import ForecasterOptions, LightGBMQuantileForecaster
from optivoyage.demand.registry import save_model
from optivoyage_api.main import create_app
from optivoyage_api.schemas.intelligence import (
    DemandHeatmap,
    ItemForecast,
    ModelMetrics,
    OpportunityPage,
)
from optivoyage_api.settings import Settings


@pytest.fixture(scope="module")
def evaluated_settings(tmp_path_factory: pytest.TempPathFactory) -> Settings:
    root = tmp_path_factory.mktemp("intelligence")
    store = ensure_dataset("tiny", root)
    options: ForecasterOptions = {
        "backend": "fourier",
        "n_jobs": 2,
        "num_boost_round": 15,
        "early_stopping_rounds": 5,
    }
    report = run_backtest(store, model_options=options)
    report = evaluate_forecast(replace(store, allow_hidden=True), report)
    from optivoyage.features.modeling import build_modeling_table

    model = LightGBMQuantileForecaster(**options).fit(build_modeling_table(store))
    save_model(store, model, report)
    return Settings(
        environment="test",
        preset="tiny",
        forecaster="lightgbm",
        artifacts_dir=root,
        database_url=f"sqlite:///{root / 'plans.db'}",
        _env_file=None,
    )


def test_m2_responses_use_observed_only_store(
    evaluated_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    def forbidden(self: DatasetStore, name: str) -> None:
        pytest.fail(f"Serving must never request hidden table {name}")

    monkeypatch.setattr(DatasetStore, "hidden", forbidden)
    application = create_app(evaluated_settings)
    with TestClient(application) as client:
        context = application.state.planning_context
        assert not context.store.allow_hidden
        response = client.get("/api/v1/forecasts/heatmap")
        assert response.status_code == 200
        heatmap = DemandHeatmap.model_validate(response.json())
        assert len(heatmap.cells) == len(heatmap.weeks) * len(heatmap.destinations)
        assert client.get("/api/v1/forecasts/heatmap").json() == response.json()
        product_id = str(context.products.iloc[0]["product_id"])
        response = client.get(f"/api/v1/forecasts/items/{product_id}")
        assert response.status_code == 200
        item = ItemForecast.model_validate(response.json())
        history_rows = context.history_frame["product_id"] == product_id
        assert len(item.history) == min(104, int(history_rows.sum()))
        assert len(item.forecast) == len(heatmap.weeks)
        assert item.driver_week == item.forecast[0].stay_week
        assert len(item.drivers) == 5
        selected_week = item.forecast[2].stay_week
        selected = client.get(
            f"/api/v1/forecasts/items/{product_id}",
            params={"driver_week": selected_week.isoformat()},
        )
        assert selected.status_code == 200
        assert ItemForecast.model_validate(selected.json()).driver_week == selected_week
        response = client.get("/api/v1/models/metrics")
        assert response.status_code == 200
        metrics = ModelMetrics.model_validate(response.json())
        persisted = json.loads(
            (context.store.path / "models" / item.model.version / "backtest.json").read_text(
                encoding="utf-8"
            )
        )
        for field in (
            "wape",
            "pinball",
            "unconstraining_recovery",
            "unconstraining_wape",
            "raw_bookings_wape",
        ):
            assert getattr(metrics, field) == persisted[field]
        assert metrics.model == item.model
        assert client.get("/api/v1/models/metrics").json() == response.json()
        assert len(application.state.intelligence_cache._responses) == 2


def test_opportunities_match_engine(client: TestClient) -> None:
    response = client.get(
        "/api/v1/opportunities",
        params={"destination_id": "goa", "kind": "hotel_room", "limit": 2, "offset": 1},
    )
    assert response.status_code == 200
    actual = OpportunityPage.model_validate(response.json())
    expected = client.app.state.planning_context.opportunities("goa", "hotel_room", 2, 1)
    assert actual == OpportunityPage.model_validate(expected)
    assert len(actual.items) == 2
    assert actual.total > 2
    selected = client.get(
        "/api/v1/opportunities",
        params={
            "item_ids": [item.item_id for item in actual.items],
            "offer_ids": [actual.items[1].offer_id],
        },
    )
    assert selected.status_code == 200
    page = OpportunityPage.model_validate(selected.json())
    assert page.total == 1
    assert page.items == actual.items[1:]


@pytest.mark.parametrize(
    ("path", "status"),
    [
        ("/forecasts/items/unknown", 404),
        ("/forecasts/items/unknown?driver_week=invalid", 422),
        ("/opportunities?limit=501", 422),
        ("/opportunities?offset=-1", 422),
        ("/opportunities?kind=unknown", 422),
    ],
)
def test_intelligence_problems(client: TestClient, path: str, status: int) -> None:
    response = client.get("/api/v1" + path)
    assert response.status_code == status
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["status"] == status


def test_missing_metrics_are_actionable(client: TestClient) -> None:
    response = client.get("/api/v1/models/metrics")
    assert response.status_code == 503
    assert response.headers["content-type"] == "application/problem+json"
    assert "Train and evaluate" in response.json()["detail"]


@pytest.mark.slow
def test_api_small_intelligence_latency(small_lightgbm_settings: Settings) -> None:
    application = create_app(small_lightgbm_settings)
    with TestClient(application) as client:
        product_id = str(application.state.planning_context.products.iloc[0]["product_id"])
        item_path = f"/api/v1/forecasts/items/{product_id}"
        assert client.get("/api/v1/forecasts/heatmap").status_code == 200
        assert client.get(item_path).status_code == 200
        for path, limit_ms in (("/api/v1/forecasts/heatmap", 300), (item_path, 200)):
            started = perf_counter()
            response = client.get(path)
            elapsed = (perf_counter() - started) * 1000
            assert response.status_code == 200
            assert elapsed < limit_ms, f"{path} took {elapsed:.1f} ms"
        # A product not requested yet: no response cache, explainer already built.
        other = str(application.state.planning_context.products.iloc[1]["product_id"])
        started = perf_counter()
        response = client.get(f"/api/v1/forecasts/items/{other}")
        elapsed = (perf_counter() - started) * 1000
        assert response.status_code == 200
        assert elapsed < 200, f"uncached item forecast took {elapsed:.1f} ms"
