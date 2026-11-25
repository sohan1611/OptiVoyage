"""Explicit limits and artifact reuse for the free demo instance."""

from contextlib import AbstractContextManager, nullcontext
from typing import cast

from fastapi import Request

from optivoyage_api.errors import ProblemError
from optivoyage_api.schemas.m4 import BacktestReport
from optivoyage_api.services.backtests import BacktestStore
from optivoyage_api.services.jobs import Progress
from optivoyage_api.services.memory import ComputeGate, release_memory
from optivoyage_api.settings import Settings


def compute(request: Request) -> AbstractContextManager[None]:
    """Serialize large allocations only in the free profile; normal requests stay unchanged."""
    if request.app.state.settings.profile == "free":
        return cast(ComputeGate, request.app.state.compute_gate)
    return nullcontext()


def planning_progress(request: Request, progress: Progress) -> Progress:
    """Release completed phase buffers before scenarios, solving and final evaluation on free hosts."""
    if request.app.state.settings.profile != "free":
        return progress

    def report(value: float, message: str) -> None:
        if value in (0.15, 0.3, 0.75):
            release_memory()
        progress(value, message)

    return report


def require_paid(request: Request, operation: str, alternative: str) -> None:
    """Reject unavailable computations before importing or allocating their heavy inputs."""
    if request.app.state.settings.profile == "free":
        raise ProblemError(
            503,
            "Free demo limit",
            f"{operation} are disabled on free hosting. {alternative} Upgrade to a 2 GB instance with the normal profile to enable them.",
        )


def restore_backtest(settings: Settings, reports: BacktestStore) -> None:
    """Restore the build-time report into an empty ephemeral database without computation."""
    try:
        reports.latest()
        return
    except ProblemError as exc:
        if exc.status != 404:
            raise
    path = settings.artifacts_dir / "free-backtest.json"
    if not path.is_file():
        raise RuntimeError(
            "Free hosting requires a precomputed backtest. Rebuild the image with OPTIVOYAGE_PROFILE=free."
        )
    reports.put(BacktestReport.model_validate_json(path.read_text(encoding="utf-8")))
