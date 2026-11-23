"""Net-demand draws preserve calibration and retain cancellation stress exposure."""

import numpy as np
import pandas as pd

from optivoyage.demand.scenarios import RemainingScenarioInputs
from optivoyage.risk.models import StressTest
from optivoyage.risk.stress import apply_stress
from optivoyage.scenarios import FactorLoadings, QuantileMarginals


def test_net_marginals_are_not_cancelled_twice_and_stress_remains_effective() -> None:
    items = pd.DataFrame({"item_id": ["p"], "destination_id": ["d"], "region": ["r"]})
    inputs = RemainingScenarioInputs(
        QuantileMarginals.from_quantiles(["p"], values=[[90] * 7]),
        items,
        FactorLoadings.default(),
        cancellation_rates=0.1,
    )
    draws = inputs.draw(n_scenarios=100, seed=7)
    np.testing.assert_array_equal(draws.demand, 90)
    np.testing.assert_allclose(draws.gross_demand, 100)
    stressed = apply_stress(
        StressTest(
            "cancel",
            "Cancellations",
            "Double cancellation exposure",
            "cancellation_spike",
            {"multiplier": 2},
        ),
        draws,
        inputs,
        items,
        np.array([100]),
    )
    np.testing.assert_allclose(stressed.demand, 80)
