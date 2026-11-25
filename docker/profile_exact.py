"""Trace Python allocations and sampled RSS around exact planning operations."""

import argparse
import asyncio
import functools
import json
import os
import sys
import threading
import time
import tracemalloc
from dataclasses import asdict
from pathlib import Path
from typing import Any


def main() -> None:
    """Profile prepared tiny inputs; tracing overhead is excluded from the separate API benchmark."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--result", type=Path)
    args = parser.parse_args()
    os.environ.update(OPTIVOYAGE_PRESET="tiny", OPTIVOYAGE_PROFILE="free")
    from starlette.requests import Request

    from optivoyage.demand.scenarios import RemainingScenarioInputs
    from optivoyage.optimize import milp
    from optivoyage.pipeline import planning
    from optivoyage_api.main import create_app
    from optivoyage_api.services.free_profile import planning_progress
    from optivoyage_api.settings import Settings

    if sys.platform == "linux":

        def get_rss() -> int:
            fields = dict(
                line.split(":", 1)
                for line in Path("/proc/self/status").read_text().splitlines()
                if ":" in line
            )
            return int(fields["VmRSS"].split()[0]) * 1024
    else:
        import psutil

        process = psutil.Process()

        def get_rss() -> int:
            return process.memory_info().rss

    active: list[dict[str, Any]] = []
    records = []
    stop = threading.Event()
    lock = threading.Lock()

    def sample() -> None:
        while not stop.wait(0.002):
            rss = get_rss()
            with lock:
                for record in active:
                    record["peak"] = max(record["peak"], rss)

    def instrument(module: Any, name: str) -> None:
        original = getattr(module, name)

        @functools.wraps(original)
        def measured(*values: Any, **kwargs: Any) -> Any:
            before = get_rss()
            python_before = tracemalloc.get_traced_memory()[0]
            tracemalloc.reset_peak()
            record = {"operation": name, "before": before, "peak": before}
            started = time.perf_counter()
            with lock:
                active.append(record)
            try:
                result = original(*values, **kwargs)
                if name == "_build_model":
                    record["matrix"] = {
                        "shape": result.matrix.shape,
                        "nnz": result.matrix.nnz,
                        "bytes": result.matrix.data.nbytes
                        + result.matrix.indices.nbytes
                        + result.matrix.indptr.nbytes,
                    }
                if name == "milp":
                    record["result_arrays_bytes"] = sum(
                        value.nbytes for value in result.values() if hasattr(value, "nbytes")
                    )
                return result
            finally:
                record["seconds"] = round(time.perf_counter() - started, 3)
                current, peak = tracemalloc.get_traced_memory()
                record["python_delta_mib"] = round((current - python_before) / 1048576, 2)
                record["python_peak_growth_mib"] = round((peak - python_before) / 1048576, 2)
                record["after"] = get_rss()
                record["peak"] = max(record["peak"], record["after"])
                if name in ("prepare_data", "_reference_cut", "milp", "_finish_solution"):
                    record["top_live_python_allocations"] = [
                        str(value) for value in tracemalloc.take_snapshot().statistics("lineno")[:5]
                    ]
                with lock:
                    active.remove(record)
                for key in ("before", "after", "peak"):
                    record[key + "_rss_mib"] = round(record.pop(key) / 1048576, 2)
                records.append(record)

        setattr(module, name, measured)

    for name in ("prepare_data", "_build_model", "_reference_cut", "milp", "_finish_solution"):
        instrument(milp, name)
    instrument(RemainingScenarioInputs, "draw")
    instrument(planning, "evaluate_portfolio")
    config = Settings(
        preset="tiny",
        profile="free",
        forecaster="lightgbm",
        artifacts_dir=args.root,
        database_url=f"sqlite:///{(args.root / 'profile-exact.db').as_posix()}",
        _env_file=None,
    )
    application = create_app(config)

    async def run() -> None:
        async with application.router.lifespan_context(application):
            context = application.state.planning_context
            print(
                json.dumps(
                    {
                        "ready_rss_mib": round(get_rss() / 1048576, 2),
                        "highs_modules_loaded": [name for name in sys.modules if "highs" in name],
                    }
                ),
                flush=True,
            )
            thread = threading.Thread(target=sample, daemon=True)
            tracemalloc.start()
            thread.start()
            try:
                result = context.make_exact_plan(
                    planning.PlanParameters(50_000_000),
                    seed=7,
                    progress=planning_progress(
                        Request({"type": "http", "app": application}), lambda value, message: None
                    ),
                )
            finally:
                stop.set()
                thread.join(timeout=2)
                tracemalloc.stop()
            if args.result:
                payload = asdict(result)
                payload["metrics"].pop("solve_ms")
                args.result.write_text(
                    json.dumps(payload, default=str, sort_keys=True), encoding="utf-8"
                )

    asyncio.run(run())
    for record in records:
        print(json.dumps(record), flush=True)


if __name__ == "__main__":
    main()
