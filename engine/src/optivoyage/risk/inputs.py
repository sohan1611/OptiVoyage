"""Explicit inputs for fresh portfolio risk draws, independent of fitted allocations."""

from dataclasses import dataclass

import pandas as pd
from numpy.typing import ArrayLike

from optivoyage.scenarios import FactorLoadings, QuantileMarginals, ScenarioSet, generate
from optivoyage.scenarios.cancellations import CancellationRates


@dataclass(frozen=True, slots=True)
class ScenarioInputs:
    """Generation inputs in marginal item order, plus public event and plan metadata.

    Items may cover a superset of purchased lines. Supply the optimizer's seed
    when available to reject accidental reuse of its random sample. plan_id is
    carried through verbatim; an empty identifier denotes an unattached report.
    """

    marginals: QuantileMarginals
    items: pd.DataFrame
    loadings: FactorLoadings
    cancellation_rates: CancellationRates | ArrayLike | None = None
    price_sigma: float = 0.05
    fx: pd.DataFrame | None = None
    cancellation_concentration: float | None = None
    as_of: pd.Timestamp | None = None
    calendar_events: pd.DataFrame | None = None
    plan_id: str = ""
    in_sample_seed: int | None = None

    def draw(self, *, n_scenarios: int, seed: int) -> ScenarioSet:
        """Generate fresh S x N draws, retaining gross units for paired cancellation stresses."""
        if self.in_sample_seed is not None and seed == self.in_sample_seed:
            raise ValueError("Risk seed must differ from the optimizer's in-sample seed")
        return generate(
            self.marginals,
            self.items,
            self.loadings,
            n_scenarios=n_scenarios,
            seed=seed,
            cancellation_rates=self.cancellation_rates,
            price_sigma=self.price_sigma,
            fx=self.fx,
            retain_gross_demand=True,
            cancellation_concentration=self.cancellation_concentration,
            as_of=self.as_of,
        )
