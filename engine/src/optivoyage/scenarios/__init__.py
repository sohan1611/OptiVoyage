"""Reproducible joint demand, cancellation, price and currency scenarios."""

from optivoyage.scenarios.cancellations import (
    CancellationRates,
    draw_cancellations,
    estimate_cancellation_rates,
    lead_buckets,
)
from optivoyage.scenarios.dependence import FactorLoadings, fit_loadings
from optivoyage.scenarios.generator import ScenarioSet, generate
from optivoyage.scenarios.marginals import QuantileMarginals

__all__ = [
    "CancellationRates",
    "FactorLoadings",
    "QuantileMarginals",
    "ScenarioSet",
    "draw_cancellations",
    "estimate_cancellation_rates",
    "fit_loadings",
    "generate",
    "lead_buckets",
]
