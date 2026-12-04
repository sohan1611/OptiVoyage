"""Lossless tiny planning inputs and explicit resource limits for free hosting."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from optivoyage.data import ensure_dataset
from optivoyage.demand import registry
from optivoyage.pipeline.planning import PlanningContext
from optivoyage_api.__main__ import prepare_artifacts
from optivoyage_api.db.session import open_database
from optivoyage_api.main import create_app
from optivoyage_api.schemas.intelligence import ItemForecast
from optivoyage_api.schemas.m4 import BacktestReport, BacktestRequest
from optivoyage_api.security import identity
from optivoyage_api.services import baked, memory
from optivoyage_api.services.backtests import BacktestStore
from optivoyage_api.services.baked import BakedManifest
from optivoyage_api.services.demo_bake import evaluate_bundle, save_demo
from optivoyage_api.services.free_profile import RESTRICTIONS
from optivoyage_api.services.memory import ComputeGate
from optivoyage_api.services.snapshot import load_snapshot, save_snapshot
from optivoyage_api.settings import Settings


@pytest.fixture(scope="module")
def prepared(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, PlanningContext]:
    root = tmp_path_factory.mktemp("free-profile")
    store = ensure_dataset("tiny", root)
    from optivoyage.demand.lgbm import ForecasterOptions

    options: ForecasterOptions = {
        "backend": "fourier",
        "n_jobs": 1,
        "num_boost_round": 20,
        "early_stopping_rounds": 5,
    }
    registry.train_and_save(store, model_options=options)
    observed = PlanningContext.build(store, forecaster="lightgbm").model_metrics()
    assert observed["remaining_demand"] is not None
    assert observed["unconstraining_recovery"] is None
    evaluate_bundle(store)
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
    save_demo(context, root)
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
        assert job["status"] not in {"failed", "canceled"}, job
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
    monkeypatch.setattr(PlanningContext, "item_forecast", forbidden)
    monkeypatch.setattr(PlanningContext, "frontier", forbidden)
    monkeypatch.setattr(entrypoint, "load_latest", forbidden)
    monkeypatch.setattr(registry, "train_and_save", forbidden)
    config = settings(root, "free", tmp_path / "free.db")
    prepare_artifacts(config)
    with TestClient(create_app(config)) as client:
        assert client.get("/api/v1/health").status_code == 200
        assert client.get("/api/v1/forecasts/heatmap").status_code == 200
        assert client.get("/api/v1/models/metrics").status_code == 200
        product_id = client.app.state.planning_context.forecast_frame.iloc[0]["product_id"]
        assert client.get(f"/api/v1/forecasts/items/{product_id}").status_code == 200
        for _ in range(2):
            response = client.post("/api/v1/plans/frontier", json={"budget": 50_000_000})
            assert response.status_code == 202, response.text
            frontier = wait_frontier(client, response.json()["job_id"])
            assert len(frontier["points"]) == 6
            for point in frontier["points"]:
                assert client.get(f"/api/v1/plans/{point['plan_id']}").status_code == 200
        report = client.get("/api/v1/backtests/latest").json()
        assert report == BacktestReport.model_validate_json(
            (root / "free-backtest.json").read_text(encoding="utf-8")
        ).model_dump(mode="json")
        assert report["request"]["decision_lead_weeks"] == 12
        before = list(client.app.state.jobs._records)
        caps = client.get("/api/v1/meta").json()["capabilities"]
        for feature, path, body in [
            ("fresh_backtest", "/backtests", {"budget": 50_000_000, "seed": 7}),
            ("custom_frontier", "/plans/frontier", {"budget": 25_000_000}),
            (
                "oversized_risk",
                "/risk/simulate",
                {"plan_id": "unused", "seed": 7, "n_scenarios": 10_001},
            ),
            (
                "stress_tests",
                "/risk/simulate",
                {"plan_id": "unused", "seed": 7, "stress_ids": ["destination-demand"]},
            ),
        ]:
            response = client.post("/api/v1" + path, json=body)
            assert response.status_code == 503, response.text
            assert response.headers["content-type"] == "application/problem+json"
            assert caps[feature]["available"] is False
            assert caps[feature]["reason"] == response.json()["detail"]
        with client.app.state.compute_gate:
            response = client.post("/api/v1/plans", json={"budget": 50_000_000})
            assert response.status_code == 503
            assert response.json()["detail"] == caps["concurrent_compute"]["reason"]
        assert client.get("/api/v1/forecasts/items/unused").status_code == 404
        assert list(client.app.state.jobs._records) == before
    forbidden.assert_not_called()


def test_free_startup_seeds_shared_report_alongside_existing_demo_report(
    prepared: tuple[Path, PlanningContext], tmp_path: Path
) -> None:
    root, _ = prepared
    config = settings(root, "free", tmp_path / "persistent.db")
    baked = BacktestReport.model_validate_json((root / "free-backtest.json").read_bytes())
    demo = baked.model_copy(update={"generated_at": baked.generated_at + timedelta(seconds=1)})
    database = open_database(config.database_url)
    try:
        demo_id = BacktestStore(database).put(demo)
    finally:
        database.dispose()

    shared_ids = []
    for _ in range(2):
        app = create_app(config)
        with TestClient(app) as client:
            assert client.get("/api/v1/ready").status_code == 200
            reports: BacktestStore = app.state.backtests
            assert reports.get(demo_id) == demo
            context = identity.use(identity.Principal("personal", "person", "admin", "accounts"))
            try:
                shared_id, shared = reports.latest_with_id()
                assert shared == baked
                shared_ids.append(shared_id)
            finally:
                identity.reset(context)
    assert shared_ids[0] == shared_ids[1]


def wait_frontier(client: TestClient, identifier: str) -> dict[str, object]:
    import time

    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        job = client.get(f"/api/v1/jobs/{identifier}").json()
        if job["status"] == "succeeded":
            return dict(client.get(f"/api/v1/plans/frontier/{job['result_id']}").json())
        assert job["status"] not in {"failed", "canceled"}, job
        time.sleep(0.01)
    raise AssertionError("Frontier did not finish")


@pytest.mark.parametrize("position", [0, 1, -1])
@pytest.mark.parametrize("last_week", [False, True])
def test_baked_explanations_equal_fresh_normal_results(
    prepared: tuple[Path, PlanningContext], tmp_path: Path, position: int, last_week: bool
) -> None:
    root, context = prepared
    product_id = sorted(context.forecast_frame["product_id"].unique())[position]
    week = (
        context.forecast_frame.loc[context.forecast_frame["product_id"] == product_id, "stay_week"]
        .max()
        .date()
        if last_week
        else None
    )
    context._read_cache.clear()
    expected = ItemForecast.model_validate(context.item_forecast(product_id, week))
    assert len(expected.drivers) == 5
    with TestClient(create_app(settings(root, "free", tmp_path / "explanation.db"))) as client:
        response = client.get(
            f"/api/v1/forecasts/items/{product_id}",
            params={"driver_week": week.isoformat()} if week is not None else {},
        )
        assert response.status_code == 200, response.text
        assert response.json() == expected.model_dump(mode="json")


def test_free_item_forecast_remains_available_without_baked_explanations(
    prepared: tuple[Path, PlanningContext],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from optivoyage_api.services.baked import BakedStore, unavailable

    root, context = prepared
    product_id = str(context.products.iloc[0]["product_id"])

    def missing(self: BakedStore, identifier: str, week: date | None) -> ItemForecast:
        raise unavailable("unbaked_explanations")

    monkeypatch.setattr(BakedStore, "item", missing)
    with TestClient(create_app(settings(root, "free", tmp_path / "unbaked-product.db"))) as client:
        response = client.get(f"/api/v1/forecasts/items/{product_id}")
        assert response.status_code == 200, response.text
        item = ItemForecast.model_validate(response.json())
        assert item.drivers == []
        assert not item.driver_availability.available
        assert item.driver_availability.reason
        assert item.series
        assert item.pickup_curve.points


def test_default_frontier_equals_fresh_normal_results(
    prepared: tuple[Path, PlanningContext], tmp_path: Path
) -> None:
    root, _ = prepared
    results = []
    for profile in ("normal", "free"):
        with TestClient(create_app(settings(root, profile, tmp_path / f"{profile}.db"))) as client:
            response = client.post("/api/v1/plans/frontier", json={"budget": 50_000_000})
            assert response.status_code == 202, response.text
            frontier = wait_frontier(client, response.json()["job_id"])
            plans = []
            for point in frontier["points"]:
                plan = client.get(f"/api/v1/plans/{point['plan_id']}").json()
                plan.pop("plan_id")
                plan.pop("created_at")
                plan["metrics"].pop("solve_ms")
                plans.append(plan)
                point.pop("plan_id")
            frontier.pop("frontier_id")
            results.append((frontier, plans))
    assert results[0] == results[1]


def test_evaluated_baked_bundle_serves_identical_metrics(
    prepared: tuple[Path, PlanningContext], tmp_path: Path
) -> None:
    root, _ = prepared
    results = []
    for profile in ("normal", "free"):
        with TestClient(
            create_app(settings(root, profile, tmp_path / f"metrics-{profile}.db"))
        ) as client:
            response = client.get("/api/v1/models/metrics")
            assert response.status_code == 200, response.text
            for field in ("unconstraining_recovery", "unconstraining_wape", "raw_bookings_wape"):
                assert isinstance(response.json()[field], (int, float))
            results.append(response.json())
    assert results[0] == results[1]


@pytest.mark.parametrize(
    "patch",
    [
        {"budget": 25_000_000},
        {"risk_aversions": [0, 1]},
        {"budget_multipliers": [0.5, 1]},
        {"alpha": 0.9},
        {"max_destination_share": 0.5},
        {"max_supplier_share": 0.5},
        {"destination_ids": ["goa"]},
        {"kinds": ["hotel_room"]},
        {"horizon_start": "2026-11-30"},
    ],
)
def test_custom_frontier_is_a_free_hosting_limit_before_queueing(
    prepared: tuple[Path, PlanningContext], tmp_path: Path, patch: dict[str, object]
) -> None:
    root, _ = prepared
    with TestClient(create_app(settings(root, "free", tmp_path / "custom.db"))) as client:
        response = client.post("/api/v1/plans/frontier", json={"budget": 50_000_000, **patch})
        assert response.status_code == 503
        assert response.headers["content-type"] == "application/problem+json"
        assert "Free-hosting limit" in response.json()["detail"]
        assert not client.app.state.jobs._records
        meta = client.get("/api/v1/meta").json()
        assert meta["build"]["compute_mode"] == "baked"
        capability = meta["capabilities"]["custom_frontier"]
        assert capability["available"] is False
        assert capability["reason"] == response.json()["detail"]
        assert capability["alternative"] in capability["reason"]


def test_unbaked_explanations_have_clear_limits(
    prepared: tuple[Path, PlanningContext], tmp_path: Path
) -> None:
    root, context = prepared
    product_id = context.forecast_frame.iloc[0]["product_id"]
    with TestClient(create_app(settings(root, "free", tmp_path / "unbaked.db"))) as client:
        assert client.get("/api/v1/forecasts/items/unknown").status_code == 404
        response = client.get(f"/api/v1/forecasts/items/{product_id}?driver_week=2000-01-03")
        assert response.status_code == 503
        meta = client.get("/api/v1/meta").json()
        assert (
            meta["capabilities"]["unbaked_explanation_weeks"]["reason"] == response.json()["detail"]
        )


def test_free_restrictions_match_every_advertised_capability(
    prepared: tuple[Path, PlanningContext], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, context = prepared
    product = context.forecast_frame.iloc[0]["product_id"]
    forecast = f"/api/v1/forecasts/items/{product}?driver_week=2000-01-03"
    with TestClient(create_app(settings(root, "free", tmp_path / "capabilities.db"))) as client:
        meta = client.get("/api/v1/meta").json()["capabilities"]
        cases = {
            "custom_frontier": ("POST", "/api/v1/plans/frontier", {"budget": 1_000_000}),
            "unbaked_explanations": ("GET", forecast, None),
            "unbaked_explanation_weeks": ("GET", forecast, None),
            "fresh_backtest": ("POST", "/api/v1/backtests", {"budget": 1_000_000, "seed": 7}),
            "oversized_risk": ("POST", "/api/v1/risk/simulate", {"n_scenarios": 10_001}),
            "stress_tests": (
                "POST",
                "/api/v1/risk/simulate",
                {
                    "stress_ids": [client.get("/api/v1/risk/stress-tests").json()[0]["stress_id"]],
                },
            ),
            "concurrent_compute": ("POST", "/api/v1/plans", {"budget": 1_000_000}),
        }
        assert cases.keys() == RESTRICTIONS.keys() | {"concurrent_compute"}
        assert cases.keys() <= meta.keys()
        plan = client.post("/api/v1/plans", json={"budget": 1_000_000}).json()
        for capability, (method, url, body) in cases.items():
            if capability == "unbaked_explanations":
                with monkeypatch.context() as patch:
                    patch.setattr(baked, "item_filename", lambda _: "absent.json")
                    response = client.get(url)
            elif capability == "concurrent_compute":
                with client.app.state.compute_gate:
                    response = client.request(method, url, json=body)
            else:
                if url.endswith("/risk/simulate"):
                    body = {**(body or {}), "plan_id": plan["plan_id"], "seed": 7}
                response = client.request(method, url, json=body)
            assert meta[capability]["available"] is False
            assert response.status_code == 503, (capability, response.text)
            assert response.json()["detail"] == meta[capability]["reason"]


def test_baked_coverage_and_explicit_default_multiplier(
    prepared: tuple[Path, PlanningContext], tmp_path: Path
) -> None:
    root, context = prepared
    manifest = BakedManifest.model_validate_json((root / "demo" / "manifest.json").read_bytes())
    assert manifest.products == context.forecast_frame["product_id"].nunique()
    assert manifest.explanations == len(context.forecast_frame)
    assert len(list((root / "demo" / "items").glob("*.json"))) == manifest.products
    with TestClient(create_app(settings(root, "free", tmp_path / "defaults.db"))) as client:
        response = client.post(
            "/api/v1/plans/frontier", json={"budget": 50_000_000, "budget_multipliers": [1]}
        )
        assert response.status_code == 202, response.text
        assert len(wait_frontier(client, response.json()["job_id"])["points"]) == 6


def test_missing_demo_artifacts_require_rebuild(prepared: tuple[Path, PlanningContext]) -> None:
    root, _ = prepared
    path = root / "demo" / "manifest.json"
    original = path.read_bytes()
    path.unlink()
    try:
        with pytest.raises(RuntimeError, match="rebuild"):
            prepare_artifacts(settings(root, "free", root / "missing-demo.db"))
    finally:
        path.write_bytes(original)


def test_free_demo_endpoints_never_import_tree_dependencies(
    prepared: tuple[Path, PlanningContext], tmp_path: Path
) -> None:
    import subprocess
    import sys

    root, _ = prepared
    program = """
import builtins
import json
import sys
import time
from pathlib import Path

original_import = builtins.__import__
blocked = {"shap", "lightgbm", "prophet", "sklearn", "duckdb"}
def guarded_import(name, *args, **kwargs):
    if name.split(".")[0] in blocked:
        raise AssertionError("Free runtime imported " + name)
    return original_import(name, *args, **kwargs)
builtins.__import__ = guarded_import

from fastapi.testclient import TestClient
from optivoyage_api.main import create_app
from optivoyage_api.settings import Settings

root = Path(sys.argv[1])
product = json.loads(next((root / "demo" / "items").glob("*.json")).read_text())["forecast"]["product"]["product_id"]
config = Settings(preset="tiny", profile="free", baked_preset="tiny", forecaster="lightgbm",
                  artifacts_dir=root, database_url="sqlite:///" + Path(sys.argv[2]).as_posix(), _env_file=None)
with TestClient(create_app(config)) as client:
    for path in ("/health", "/models/metrics", "/forecasts/items/" + product):
        response = client.get("/api/v1" + path)
        assert response.status_code == 200, response.text
    accepted = client.post("/api/v1/plans/frontier", json={"budget": 50_000_000})
    assert accepted.status_code == 202, accepted.text
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        job = client.get(accepted.json()["status_url"]).json()
        assert job["status"] not in {"failed", "canceled"}, job
        if job["status"] == "succeeded":
            result = client.get("/api/v1/plans/frontier/" + job["result_id"])
            assert result.status_code == 200, result.text
            break
        time.sleep(0.01)
    else:
        raise AssertionError("Baked frontier job timed out")
assert not blocked.intersection(sys.modules)
"""
    result = subprocess.run(
        [sys.executable, "-c", program, str(root), str(tmp_path / "isolated.db")],
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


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
