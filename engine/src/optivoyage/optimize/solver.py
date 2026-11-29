"""Reproducible single-thread MILP controls shared by portfolio and oracle solves."""

import warnings
from collections.abc import Mapping
from typing import cast

from numpy.typing import ArrayLike
from scipy.optimize import Bounds, LinearConstraint, OptimizeResult
from scipy.optimize import milp as scipy_milp


def effective_time_limit(seconds: float) -> float:
    """Return the actual per-invocation safety limit in seconds."""
    return max(300.0, 5 * seconds)


def deterministic_milp(
    c: ArrayLike,
    *,
    integrality: ArrayLike,
    bounds: Bounds,
    constraints: LinearConstraint,
    options: Mapping[str, float | int | bool],
) -> OptimizeResult:
    """Solve with one thread, a fixed seed and deterministic node/iteration work limits.

    The caller's seconds become a generous safety net (at least 300 seconds),
    while 500 branch-and-bound nodes are the primary stop. SciPy forwards the
    explicit native thread/seed/iteration options to HiGHS unchanged.
    """
    configured = dict(options)
    configured.update(
        threads=1,
        random_seed=7,
        parallel=False,
        node_limit=500,
        simplex_iteration_limit=200_000,
        time_limit=effective_time_limit(float(options.get("time_limit", 60))),
    )
    with warnings.catch_warnings():
        # These native HiGHS options are intentionally forwarded by SciPy.
        warnings.filterwarnings(
            "ignore", message="Unrecognized options detected.*", category=RuntimeWarning
        )
        return cast(
            OptimizeResult,
            scipy_milp(
                c,
                integrality=integrality,
                bounds=bounds,
                constraints=constraints,
                options=configured,
            ),
        )
