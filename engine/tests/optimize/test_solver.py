"""Native solver work limits and reproducible single-thread controls."""

from unittest.mock import patch

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, OptimizeResult

from optivoyage.optimize.solver import deterministic_milp


def test_work_limits_do_not_depend_on_elapsed_construction_time() -> None:
    with patch(
        "optivoyage.optimize.solver.scipy_milp", return_value=OptimizeResult(status=0)
    ) as solve:
        deterministic_milp(
            np.array([1.0]),
            integrality=np.array([1]),
            bounds=Bounds([0], [10]),
            constraints=LinearConstraint([[1]], [0], [10]),
            options={"time_limit": 0.001, "mip_rel_gap": 0.005},
        )
    options = solve.call_args.kwargs["options"]
    assert options["threads"] == 1
    assert options["random_seed"] == 7
    assert options["node_limit"] == 500
    assert options["simplex_iteration_limit"] == 200_000
    assert options["time_limit"] >= 300
    assert options["mip_rel_gap"] == 0.005
