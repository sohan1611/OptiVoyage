"""Joint draws from calibrated net demand with separate cancellation stress exposure."""

from dataclasses import dataclass, replace

import numpy as np

from optivoyage.risk.inputs import ScenarioInputs
from optivoyage.scenarios import CancellationRates, ScenarioSet


@dataclass(frozen=True, slots=True)
class RemainingScenarioInputs(ScenarioInputs):
    """Net remaining-unit marginals; observed cancellation rates inform stress exposure."""

    def draw(self, *, n_scenarios: int, seed: int) -> ScenarioSet:
        """Sample calibrated net units without a second cancellation deduction.

        Retained counterfactual gross units reconstruct the observed cancellation
        exposure as net/(1-rate), so cancellation stress remains meaningful while
        baseline net quantiles and their empirical uncertainty are preserved.
        """
        result = ScenarioInputs.draw(
            replace(self, cancellation_rates=None), n_scenarios=n_scenarios, seed=seed
        )
        rates = self.cancellation_rates
        if isinstance(rates, CancellationRates):
            ordered = (
                self.items.set_index("item_id").loc[list(self.marginals.item_ids)].reset_index()
            )
            rates = rates.for_items(ordered)
        values = np.asarray(0.0 if rates is None else rates, dtype=np.float64)
        if not np.isfinite(values).all() or (values < 0).any() or (values >= 1).any():
            raise ValueError("Net-demand cancellation exposure must be finite and within [0,1)")
        gross = np.asarray(result.demand / (1 - values), dtype=np.float32)
        return replace(
            result,
            gross_demand=gross,
            sales_retention=np.asarray(
                np.broadcast_to(
                    self.items.set_index("item_id")
                    .loc[list(self.marginals.item_ids), "sales_retention"]
                    .to_numpy(float)
                    if "sales_retention" in self.items
                    else 1.0,
                    result.demand.shape,
                ),
                dtype=np.float32,
            ),
            meta={
                **result.meta,
                "cancellations": bool((values > 0).any()),
                "net_demand_calibrated": True,
            },
        )
