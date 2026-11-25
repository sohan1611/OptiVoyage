"""Measure a baked Linux API image using sequential HTTP workloads and sampled RSS.

Run inside the image via stdin, overriding its entry point with Python. Results go to
stdout; server logs go to stderr. No artifacts are written to the host repository.
"""

import json
import os
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

BASE = f"http://127.0.0.1:{os.environ.get('PORT', '8000')}/api/v1"
TIMEOUT = 1800


def request(
    path: str, body: dict[str, Any] | None = None, *, expected_status: int | None = None
) -> dict[str, Any]:
    """Send one JSON request to the local API and propagate HTTP or decoding failures."""
    payload = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        BASE + path, data=payload, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        if exc.code != expected_status:
            raise
        return json.load(exc)


def await_job(accepted: dict[str, Any]) -> dict[str, Any]:
    """Wait for a queued job to finish, including queue and persistence time in the result."""
    deadline = time.monotonic() + TIMEOUT
    while time.monotonic() < deadline:
        job = request(f"/jobs/{accepted['job_id']}")
        if job["status"] == "succeeded":
            return job
        if job["status"] in {"failed", "cancelled"}:
            raise RuntimeError(f"Job failed: {job}")
        time.sleep(0.1)
    raise TimeoutError("Job did not finish")


def tree_rss(pid: int) -> int:
    """Sum resident KiB across the API process tree from Linux procfs, excluding this harness."""
    processes: dict[int, tuple[int, int]] = {}
    for status in Path("/proc").glob("[0-9]*/status"):
        try:
            fields = dict(
                line.split(":", 1) for line in status.read_text().splitlines() if ":" in line
            )
            processes[int(status.parent.name)] = (
                int(fields["PPid"]),
                int(fields.get("VmRSS", "0 kB").split()[0]),
            )
        except (FileNotFoundError, ProcessLookupError):
            continue  # A short-lived process exited during the sample.
    selected = {pid}
    while True:
        children = {child for child, (parent, _) in processes.items() if parent in selected}
        added = children - selected
        if not added:
            break
        selected.update(added)
    return sum(rss for child, (_, rss) in processes.items() if child in selected)


class Sampler:
    """Sample live API process-tree RSS every 20 ms, resetting the peak between phases."""

    def __init__(self, pid: int) -> None:
        self.pid = pid
        self.peak = 0
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.sample, daemon=True)
        self.violations: list[str] = []

    def sample(self) -> None:
        while not self.stop.is_set():
            with self.lock:
                self.peak = max(self.peak, tree_rss(self.pid))
            self.stop.wait(0.02)

    def measure(
        self, phase: str, operation: Callable[[], Any], *, since: float | None = None
    ) -> Any:
        with self.lock:
            self.peak = tree_rss(self.pid)
        started = time.perf_counter() if since is None else since
        result = operation()
        with self.lock:
            peak = max(self.peak, tree_rss(self.pid))
        print(
            f"| {os.environ['OPTIVOYAGE_PRESET']} | {phase} | {time.perf_counter() - started:.2f} | {peak / 1024:.1f} |",
            flush=True,
        )
        ceiling = 430
        if os.environ.get("OPTIVOYAGE_PROFILE") == "free" and peak / 1024 > ceiling:
            self.violations.append(f"{phase}: {peak / 1024:.1f} MiB exceeds {ceiling} MiB")
        return result


def main() -> None:
    """Start the real container server and measure startup, plans, risk and a complete backtest."""
    if not os.environ.get("OPTIVOYAGE_BAKED_PRESET"):
        raise RuntimeError("Build the image with OPTIVOYAGE_BAKE_PRESET=tiny or small first")
    started = time.perf_counter()
    process = subprocess.Popen(
        [sys.executable, "-m", "optivoyage_api", "--bootstrap", "--host", "0.0.0.0"],
        stdout=sys.stderr,
    )
    sampler = Sampler(process.pid)
    sampler.thread.start()

    def ready() -> None:
        deadline = time.monotonic() + TIMEOUT
        while process.poll() is None and time.monotonic() < deadline:
            try:
                if request("/health")["status"] == "ok":
                    return
            except (urllib.error.URLError, TimeoutError):
                time.sleep(0.05)
        raise RuntimeError(f"API failed readiness; exit code: {process.poll()}")

    try:
        print("| Preset | Phase | Wall seconds | Peak RSS MiB |", flush=True)
        print("| --- | --- | ---: | ---: |", flush=True)
        sampler.measure("startup", ready, since=started)
        fast = sampler.measure(
            "fast plan", lambda: request("/plans", {"budget": 50_000_000, "mode": "fast"})
        )
        sampler.measure(
            "exact plan",
            lambda: await_job(request("/plans", {"budget": 50_000_000, "mode": "exact"})),
        )
        sampler.measure(
            "risk 10,000 scenarios",
            lambda: request(
                "/risk/simulate", {"plan_id": fast["plan_id"], "seed": 7, "n_scenarios": 10_000}
            ),
        )
        if os.environ.get("OPTIVOYAGE_PROFILE") == "free":

            def baked_backtest() -> None:
                report = request("/backtests/latest")
                if not report["results"]:
                    raise RuntimeError("The baked report has no comparison results")
                problem = request(
                    "/backtests", {"budget": 50_000_000, "seed": 7}, expected_status=503
                )
                if problem.get("status") != 503 or not problem.get("detail"):
                    raise RuntimeError("Fresh backtests must return an actionable problem")

            sampler.measure("baked backtest + refused job", baked_backtest)

            def baked_explanations() -> None:
                request("/models/metrics")
                catalog = request("/catalog/products?limit=500")
                for product in catalog["items"]:
                    path = f"/forecasts/items/{product['product_id']}"
                    forecast = request(path)
                    if not forecast["drivers"]:
                        raise RuntimeError("The baked item has no forecast drivers")
                    for week in forecast["forecast"]:
                        if week["stay_week"] != forecast["driver_week"]:
                            request(path + "?driver_week=" + week["stay_week"])

            sampler.measure("baked explanations + metrics", baked_explanations)

            def baked_frontier() -> None:
                job = await_job(request("/plans/frontier", {"budget": 50_000_000}))
                frontier = request(f"/plans/frontier/{job['result_id']}")
                for point in frontier["points"]:
                    request(f"/plans/{point['plan_id']}")

            sampler.measure("baked frontier + linked plans", baked_frontier)
        else:
            sampler.measure(
                "backtest (all defaults)",
                lambda: await_job(request("/backtests", {"budget": 50_000_000, "seed": 7})),
            )
    finally:
        sampler.stop.set()
        sampler.thread.join(timeout=2)
        if process.poll() is None:
            process.send_signal(signal.SIGTERM)
            try:
                process.wait(timeout=30)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
    if sampler.violations:
        print(
            "Free profile memory limits exceeded: " + "; ".join(sampler.violations), file=sys.stderr
        )
        raise SystemExit(1)


if __name__ == "__main__":
    main()
