"""Real forecast, opportunity and evaluated bundle responses on isolated datasets."""

import json
from dataclasses import replace
from datetime import timedelta
from time import perf_counter
from typing import cast

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from optivoyage.data.store import DatasetStore, ensure_dataset
from optivoyage.demand.backtest import run_backtest
from optivoyage.demand.baseline import QUANTILE_COLUMNS
from optivoyage.demand.evaluation import evaluate_forecast
from optivoyage.demand.lgbm import ForecasterOptions, LightGBMQuantileForecaster
from optivoyage.demand.registry import save_model
from optivoyage.demand.remaining import estimate_remaining
from optivoyage.domain.time import deadline_status, week_start
from optivoyage.pipeline.planning import PlanningContext
from optivoyage_api.main import create_app
from optivoyage_api.schemas.intelligence import (
    DemandHeatmap,
    ItemForecast,
    ModelMetrics,
    Opportunity,
    OpportunityPage,
    SupplierScorecard,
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
        expected_origin = week_start(context.store.config.as_of).date()
        assert item.model.training_data_end == expected_origin
        assert item.model.forecast_origin == expected_origin
        assert item.model.dataset_revision == context.store.path.name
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

        for field in ("remaining_demand", "remaining_demand_unavailable_reason"):
            del persisted[field]
        for group in ("by_lead", "by_dest_type"):
            for segment in persisted[group]:
                for field in ("baseline_wape_seasonal_naive", "bias", "low_support"):
                    del segment[field]
        legacy = ModelMetrics.model_validate(persisted)
        assert legacy.wape == metrics.wape
        assert legacy.unconstraining_recovery == metrics.unconstraining_recovery
        assert legacy.remaining_demand is None
        assert legacy.remaining_demand_unavailable_reason is None
        for segment in (*legacy.by_lead, *legacy.by_dest_type):
            assert segment.baseline_wape_seasonal_naive is None
            assert segment.bias is None
            assert segment.low_support is False


def test_opportunities_match_engine(client: TestClient) -> None:
    response = client.get(
        "/api/v1/opportunities",
        params={"destination_id": "goa", "kind": "hotel_room", "limit": 2, "offset": 1},
    )
    assert response.status_code == 200
    actual = OpportunityPage.model_validate(response.json())
    context = cast(PlanningContext, client.app.state.planning_context)
    expected = context.opportunities("goa", "hotel_room", 2, 1)
    fields = {"order_deadline", "deadline_status"}
    assert actual.model_dump(exclude={"items": {"__all__": fields}}) == (
        OpportunityPage.model_validate(expected).model_dump(exclude={"items": {"__all__": fields}})
    )
    for item in actual.items:
        assert item.buy_by is not None
        assert item.order_deadline == item.buy_by + timedelta(days=6)
        assert item.deadline_status == deadline_status(
            item.order_deadline, context.store.config.as_of
        )
    without_quote = Opportunity.at(
        replace(expected.items[0], buy_by=None), context.store.config.as_of
    )
    assert without_quote.order_deadline is None
    assert without_quote.deadline_status is None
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


def test_item_provenance_uses_visible_transactions_and_planning_estimate(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    context = cast(PlanningContext, client.app.state.planning_context)
    candidate = context.items.sort_values("travel_week").iloc[-1]
    product, selected = str(candidate["product_id"]), pd.Timestamp(candidate["travel_week"])
    cutoff = pd.Timestamp(context.store.config.as_of)
    path = f"/api/v1/forecasts/items/{product}"
    params = {"driver_week": selected.date().isoformat()}
    original = client.get(path, params=params)
    assert original.status_code == 200, original.text
    item = ItemForecast.model_validate(original.json())
    assert item.as_of == cutoff.date()
    assert item.driver_availability.available is False
    assert item.driver_availability.reason
    assert all(event.source for event in item.events)
    assert len(item.series) == len(item.history) + len(item.forecast)
    assert any(
        point.censoring_corrected for point in item.series if point.reconstructed_demand is not None
    ) == any(point.unconstrained > point.bookings for point in item.history)

    tables = {}
    totals = {}
    for table, event in (("bookings", "booking_week"), ("cancellations", "cancel_week")):
        frame = context.store.table(table)
        totals[table] = frame.loc[
            (frame["product_id"] == product)
            & (frame["stay_week"] == selected)
            & (frame[event] <= cutoff),
            "units",
        ].sum()
        future = frame.iloc[[0]].assign(product_id=product, stay_week=selected, units=10_000)
        future[event] = selected
        tables[table] = pd.concat([frame, future], ignore_index=True)
    read_table = DatasetStore.table
    monkeypatch.setattr(
        DatasetStore,
        "table",
        lambda store, name: tables[name] if name in tables else read_table(store, name),
    )
    context._read_cache.clear()
    context._transaction_cache.clear()
    assert client.get(path, params=params).json() == original.json()
    rebuilt = PlanningContext.build(context.store, forecaster="baseline")
    assert (
        ItemForecast.model_validate(rebuilt.item_forecast(product, selected.date())).series
        == item.series
    )
    recent = next(point for point in item.series if point.stay_week == selected.date())
    observed = totals["bookings"] - totals["cancellations"]
    assert recent.observed_net_bookings == observed
    assert recent.on_books == max(0, observed)
    assert recent.reconstructed_demand is None
    assert recent.reconstruction_reason
    assert all(
        value == candidate[quantile]
        for quantile, value in recent.remaining_demand.model_dump().items()
    )
    assert item.pickup_curve.points[-1].observed_net_bookings == observed
    assert item.pickup_curve.points[-1].historical_sample_count > 0
    assert (
        item.pickup_curve.points[-1].weeks_before_travel
        == (selected - week_start(cutoff)).days // 7
    )


def test_uncached_item_forecasts_do_not_reread_searches(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    context = cast(PlanningContext, client.app.state.planning_context)
    horizon = context.forecast_frame.set_index(["product_id", "stay_week"])
    planned = context.items.set_index(["product_id", "travel_week"])
    unplanned = horizon.index.difference(planned.index)
    products = unplanned.get_level_values("product_id").unique()[:2]
    assert len(products) == 2

    read_table = DatasetStore.table

    def read_without_searches(store: DatasetStore, name: str) -> pd.DataFrame:
        assert name != "searches", "Item forecast reread the search facts after startup"
        return read_table(store, name)

    monkeypatch.setattr(DatasetStore, "table", read_without_searches)
    for product in products:
        selected = unplanned[unplanned.get_level_values("product_id") == product][0][1]
        response = client.get(
            f"/api/v1/forecasts/items/{product}",
            params={"driver_week": selected.date().isoformat()},
        )
        assert response.status_code == 200, response.text
        item = ItemForecast.model_validate(response.json())
        point = next(point for point in item.series if point.stay_week == item.driver_week)
        inputs = pd.DataFrame(
            {
                "product_id": [product],
                "travel_week": [selected],
                "q50": [horizon.loc[(product, selected), "q50"]],
                "on_books": [point.on_books],
            }
        )
        expected = estimate_remaining(
            inputs, context.pickup_profiles, as_of=pd.Timestamp(context.store.config.as_of)
        )[0]
        assert point.remaining_demand.model_dump() == pytest.approx(
            dict(zip(QUANTILE_COLUMNS, expected, strict=True))
        )


def test_supplier_scorecards_filter_and_report_plan_spend(client: TestClient) -> None:
    plan_response = client.post("/api/v1/plans", json={"budget": 50_000_000})
    assert plan_response.status_code == 201, plan_response.text
    plan = plan_response.json()
    first = plan["lines"][0]
    identifier = first["supplier_id"]
    rows = client.get(
        "/api/v1/suppliers",
        params={
            "destination_id": first["destination_id"],
            "kind": first["kind"],
            "plan_id": plan["plan_id"],
        },
    )
    assert rows.status_code == 200, rows.text
    scores = [SupplierScorecard.model_validate(row) for row in rows.json()]
    assert all(
        row.destination_ids == [first["destination_id"]] and row.kinds == [first["kind"]]
        for row in scores
    )
    score = next(row for row in scores if row.supplier_id == identifier)
    assert score.open_offer_count > 0
    assert score.median_discount is not None
    assert score.observed_fill_rate is None
    assert score.observed_reliability is None
    assert score.reliability_reason
    assert score.plan_exposure is not None
    lines = [line for line in plan["lines"] if line["supplier_id"] == identifier]
    assert score.plan_exposure.line_count == len(lines)
    assert score.plan_exposure.spend_share == pytest.approx(
        sum(line["spend"] for line in lines) / plan["metrics"]["spend"]
    )
    detail = client.get(f"/api/v1/suppliers/{identifier}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["product_count"] >= score.product_count
    assert detail.json()["plan_exposure"] is None
    assert detail.json()["plan_exposure_reason"]
    assert client.get("/api/v1/suppliers/unknown").status_code == 404
    assert client.get("/api/v1/suppliers", params={"plan_id": "unknown"}).status_code == 404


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
