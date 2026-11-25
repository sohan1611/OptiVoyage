"""Memory measurements finish reporting every phase before failing their ceiling checks."""

import runpy
from pathlib import Path
from unittest.mock import Mock

import pytest
from starlette.requests import Request

from optivoyage_api.services import free_profile
from optivoyage_api.settings import Settings


def test_container_harness_reports_all_phases_before_failing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    namespace = runpy.run_path(
        str(Path(__file__).resolve().parents[3] / "docker" / "measure_api.py")
    )
    globals_ = namespace["main"].__globals__
    process = Mock(pid=123)
    process.poll.return_value = None
    monkeypatch.setattr(globals_["subprocess"], "Popen", Mock(return_value=process))
    monkeypatch.setitem(globals_, "tree_rss", lambda pid: 450 * 1024)
    monkeypatch.setenv("OPTIVOYAGE_PROFILE", "free")
    monkeypatch.setenv("OPTIVOYAGE_PRESET", "tiny")
    monkeypatch.setenv("OPTIVOYAGE_BAKED_PRESET", "tiny")
    paths: list[str] = []

    def request(
        path: str, body: dict[str, object] | None = None, *, expected_status: int | None = None
    ) -> dict[str, object]:
        paths.append(path)
        if path == "/health":
            return {"status": "ok"}
        if path == "/plans":
            assert body is not None
            return {"job_id": "job"} if body["mode"] == "exact" else {"plan_id": "plan"}
        if path == "/backtests/latest":
            return {"results": [{"strategy": "proportional"}]}
        if path == "/backtests":
            assert expected_status == 503
            return {"status": 503, "detail": "Fresh backtests are disabled"}
        if path == "/catalog/products?limit=500":
            return {"items": [{"product_id": "product"}]}
        if path.startswith("/forecasts/items/"):
            return {
                "drivers": [{"feature": "demand"}],
                "driver_week": "2026-11-23",
                "forecast": [{"stay_week": "2026-11-23"}, {"stay_week": "2026-11-30"}],
            }
        if path == "/plans/frontier/frontier":
            return {"points": [{"plan_id": "linked-plan"}]}
        return {}

    monkeypatch.setitem(globals_, "request", request)
    monkeypatch.setitem(
        globals_, "await_job", lambda accepted: {"status": "succeeded", "result_id": "frontier"}
    )
    with pytest.raises(SystemExit) as exit_info:
        namespace["main"]()
    assert exit_info.value.code == 1
    output = capsys.readouterr()
    for phase in (
        "startup",
        "fast plan",
        "exact plan",
        "risk 10,000 scenarios",
        "baked backtest + refused job",
        "baked explanations + metrics",
        "baked frontier + linked plans",
    ):
        assert f"| tiny | {phase} |" in output.out
    assert "/risk/simulate" in paths
    assert "/backtests/latest" in paths
    assert "/models/metrics" in paths
    assert "/forecasts/items/product?driver_week=2026-11-30" in paths
    assert "/plans/linked-plan" in paths
    assert "exceeds 400 MiB" not in output.err
    assert "exceeds 430 MiB" in output.err
    process.wait.assert_called_once_with(timeout=30)


@pytest.mark.parametrize("profile", ["normal", "free"])
def test_planning_cleanup_only_reclaims_at_free_phase_boundaries(
    monkeypatch: pytest.MonkeyPatch, profile: str
) -> None:
    from types import SimpleNamespace

    release, progress = Mock(), Mock()
    monkeypatch.setattr(free_profile, "release_memory", release)
    settings = Settings(profile=profile, preset="tiny", _env_file=None)
    request = Request(
        {"type": "http", "app": SimpleNamespace(state=SimpleNamespace(settings=settings))}
    )
    callback = free_profile.planning_progress(request, progress)
    if profile == "normal":
        assert callback is progress
    for value in (0.05, 0.15, 0.3, 0.75, 0.95):
        callback(value, "Progress")
    assert progress.call_count == 5
    assert release.call_count == (3 if profile == "free" else 0)
