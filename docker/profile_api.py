"""Sample in-process API RSS on a host with psutil installed and prepared tiny artifacts."""

import argparse
import json
import os
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any


def main() -> None:
    """Measure sequential API phases without including artifact generation or training."""
    import psutil

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--profile", choices=["normal", "free"], default="normal")
    args = parser.parse_args()
    os.environ["OPTIVOYAGE_PROFILE"] = args.profile
    os.environ["OPTIVOYAGE_PRESET"] = "tiny"
    process = psutil.Process()
    peak = 0
    lock = threading.Lock()
    stop = threading.Event()
    violations: list[str] = []

    def sample() -> None:
        nonlocal peak
        while not stop.is_set():
            with lock:
                peak = max(peak, process.memory_info().rss)
            stop.wait(0.005)

    def measure(phase: str, operation: Callable[[], Any]) -> Any:
        nonlocal peak
        with lock:
            peak = process.memory_info().rss
        started = time.perf_counter()
        result = operation()
        with lock:
            measured = max(peak, process.memory_info().rss)
        print(
            json.dumps(
                {
                    "profile": args.profile,
                    "phase": phase,
                    "wall_s": round(time.perf_counter() - started, 2),
                    "peak_rss_mib": round(measured / 1048576, 1),
                }
            ),
            flush=True,
        )
        ceiling = 400 if phase == "exact plan" else 430
        if args.profile == "free" and measured / 1048576 > ceiling:
            violations.append(f"{phase}: {measured / 1048576:.1f} MiB exceeds {ceiling} MiB")
        return result

    sampler = threading.Thread(target=sample, daemon=True)
    sampler.start()
    client = None
    try:

        def startup() -> Any:
            from fastapi.testclient import TestClient

            from optivoyage_api.main import create_app
            from optivoyage_api.settings import Settings

            settings = Settings(
                preset="tiny",
                forecaster="lightgbm",
                artifacts_dir=args.root,
                database_url=f"sqlite:///{(args.root / 'optivoyage.db').as_posix()}",
                job_workers=1,
                _env_file=None,
            )
            value = TestClient(create_app(settings))
            value.__enter__()
            assert value.get("/api/v1/health").status_code == 200
            return value

        client = measure("startup", startup)

        def request(path: str, body: dict[str, Any] | None = None) -> Any:
            response = (
                client.get("/api/v1" + path)
                if body is None
                else client.post("/api/v1" + path, json=body)
            )
            if response.status_code >= 400:
                if args.profile == "free" and path == "/backtests" and response.status_code == 503:
                    assert client.get("/api/v1/backtests/latest").status_code == 200
                    return response.json()
                response.raise_for_status()
            result = response.json()
            if response.status_code == 202:
                deadline = time.monotonic() + 1800
                while time.monotonic() < deadline:
                    job = client.get("/api/v1/jobs/" + result["job_id"]).json()
                    if job["status"] == "succeeded":
                        return job
                    if job["status"] in ("failed", "cancelled"):
                        raise RuntimeError(str(job))
                    time.sleep(0.01)
                raise TimeoutError("Job did not complete")
            return result

        fast = measure(
            "fast plan", lambda: request("/plans", {"budget": 50_000_000, "mode": "fast"})
        )
        measure("exact plan", lambda: request("/plans", {"budget": 50_000_000, "mode": "exact"}))
        measure(
            "risk 10,000 scenarios",
            lambda: request(
                "/risk/simulate", {"plan_id": fast["plan_id"], "seed": 7, "n_scenarios": 10_000}
            ),
        )
        measure(
            "backtest" if args.profile == "normal" else "baked backtest + refused job",
            lambda: request("/backtests", {"budget": 50_000_000, "seed": 7}),
        )
        heavy = [
            name
            for name in ("lightgbm", "shap", "prophet", "sklearn", "duckdb")
            if name in sys.modules
        ]
        print(json.dumps({"loaded_heavy_modules": heavy}), flush=True)
        if args.profile == "free" and heavy:
            raise RuntimeError("Free runtime unexpectedly loaded training/explanation dependencies")
        context = client.app.state.planning_context
        frames = {
            name: round(getattr(context, name).memory_usage(deep=True).sum() / 1048576, 2)
            for name in ["items", "horizon_features", "history_frame", "forecast_frame"]
        }
        frames["features"] = round(
            context.features.frame.memory_usage(deep=True).sum() / 1048576, 2
        )
        print(json.dumps({"retained_frames_mib": frames}), flush=True)
    finally:
        if client is not None:
            client.__exit__(None, None, None)
        stop.set()
        sampler.join(timeout=2)
    if violations:
        print("Free profile memory limits exceeded: " + "; ".join(violations), file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
