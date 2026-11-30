"""Explicit limits and artifact reuse for the free demo instance."""

from contextlib import AbstractContextManager, nullcontext
from typing import cast

from fastapi import Request

from optivoyage_api.errors import ProblemError
from optivoyage_api.schemas.m4 import BacktestReport
from optivoyage_api.schemas.models import Capability
from optivoyage_api.services.backtests import BacktestStore
from optivoyage_api.services.jobs import Progress
from optivoyage_api.services.memory import COMPUTE_BUSY, ComputeGate, release_memory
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


BAKED_ALTERNATIVE = "Use the baked defaults or upgrade to a 2 GB instance with the normal profile."
BACKTEST_ALTERNATIVE = "Use the precomputed comparison on the Proof screen."
RISK_ALTERNATIVE = "Submit at most 10,000 scenarios without stress overlays."
RISK_LIMIT = (
    "Risk simulations support at most 10,000 scenarios without stress overlays on free hosting."
)
RESTRICTIONS = {
    "custom_frontier": (
        "Custom budget-risk frontier parameters were not baked.",
        BAKED_ALTERNATIVE,
    ),
    "unbaked_explanations": ("This item's forecast explanation was not baked.", BAKED_ALTERNATIVE),
    "unbaked_explanation_weeks": (
        "This forecast explanation week was not baked.",
        BAKED_ALTERNATIVE,
    ),
    "fresh_backtest": (
        f"Fresh backtests are disabled on free hosting. {BACKTEST_ALTERNATIVE} Upgrade to a 2 GB instance with the normal profile to enable them.",
        BACKTEST_ALTERNATIVE,
    ),
    "stress_tests": (RISK_LIMIT, RISK_ALTERNATIVE),
    "oversized_risk": (RISK_LIMIT, RISK_ALTERNATIVE),
}


def restriction_detail(feature: str) -> str:
    """Return the same free-profile restriction text for metadata and problem responses."""
    reason, alternative = RESTRICTIONS[feature]
    return (
        f"Free-hosting limit: {reason} {alternative}"
        if alternative == BAKED_ALTERNATIVE
        else reason
    )


def capabilities(request: Request) -> dict[str, Capability]:
    """Describe free-profile restrictions for clients building computation controls."""
    free = request.app.state.settings.profile == "free"
    result = {
        feature: Capability(
            available=not free,
            reason=restriction_detail(feature) if free else None,
            alternative=alternative if free else None,
        )
        for feature, (_, alternative) in RESTRICTIONS.items()
    }
    result["concurrent_compute"] = Capability(
        available=not free,
        reason=COMPUTE_BUSY if free else None,
        alternative="Retry after the running computation finishes." if free else None,
    )
    return result


def require_paid(request: Request, feature: str) -> None:
    """Reject unavailable computations before importing or allocating their heavy inputs."""
    if request.app.state.settings.profile == "free":
        raise ProblemError(
            503,
            "Free demo limit",
            restriction_detail(feature),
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
    reports.put(BacktestReport.model_validate_json(path.read_text(encoding="utf-8")), shared=True)
