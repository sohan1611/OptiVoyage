"""Nested Gaussian factors fitted to paired backtest probability integral transforms."""

import logging
from dataclasses import dataclass, field, replace
from math import sqrt
from typing import Self

import numpy as np
import pandas as pd
from scipy.special import ndtri

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class FactorLoadings:
    """Reported pair correlations and derived nonnegative normal-factor amplitudes.

    Pair counts are ordered market, region, destination. Negative incremental
    variances are clipped, then proportionally scaled to keep idiosyncratic
    variance at least 0.05. Reported correlations retain the raw estimates.
    """

    rho_g: float = 0.05
    rho_r: float = 0.15
    rho_d: float = 0.35
    pairs_g: int = 0
    pairs_r: int = 0
    pairs_d: int = 0
    used_default: bool = False
    decision_lead: int | None = None
    a_g: float = field(init=False)
    a_r: float = field(init=False)
    a_d: float = field(init=False)

    def __post_init__(self) -> None:
        correlations = np.array([self.rho_g, self.rho_r, self.rho_d])
        if not np.isfinite(correlations).all() or (np.abs(correlations) > 1).any():
            raise ValueError("Factor correlations must be finite and within [-1, 1]")
        if min(self.pairs_g, self.pairs_r, self.pairs_d) < 0:
            raise ValueError("Pair counts must be nonnegative")
        variances = np.maximum(np.diff(np.r_[0.0, correlations]), 0)
        variances *= min(1.0, 0.95 / max(float(variances.sum()), 1e-15))
        for name, variance in zip(("a_g", "a_r", "a_d"), variances, strict=True):
            object.__setattr__(self, name, sqrt(float(variance)))

    @classmethod
    def default(cls) -> Self:
        """Return market/region/destination correlations 0.05/0.15/0.35 without fitted pairs."""
        return cls(used_default=True)

    @property
    def residual(self) -> float:
        """Return the independent item standard deviation on the normal-score scale."""
        return sqrt(max(0.0, 1 - self.a_g**2 - self.a_r**2 - self.a_d**2))


def fit_loadings(pit: pd.DataFrame, items: pd.DataFrame) -> FactorLoadings:
    """Fit nested correlations from stay-week x product PITs with >=3 paired observations.

    Items supply product_id, destination_id and region. Select the decision lead
    with most valid rows (smallest lead breaks ties), then the latest origin for
    repeated product/stay rows. Each distinct finite pair counts once; all three
    classes require at least 30 pairs, otherwise all default loadings are used.
    """
    if pit.empty:
        logger.warning("No PIT observations; using default scenario factor loadings")
        return FactorLoadings.default()
    required = {"product_id", "stay_week", "decision_lead", "pit"}
    if not required.issubset(pit.columns):
        raise ValueError(f"PIT data requires columns {sorted(required)}")
    if not {"product_id", "destination_id", "region"}.issubset(items.columns):
        raise ValueError("Items require product_id, destination_id and region for PIT fitting")
    catalog = items[["product_id", "destination_id", "region"]].drop_duplicates()
    if catalog.isna().any().any() or catalog["product_id"].duplicated().any():
        raise ValueError("Each product must have exactly one destination and region")
    if (catalog.groupby("destination_id", observed=True)["region"].nunique() > 1).any():
        raise ValueError("Each destination must belong to one region")
    values = pit.loc[pit["product_id"].isin(catalog["product_id"])].copy()
    valid = values["decision_lead"].notna() & values["stay_week"].notna()
    values = values.loc[valid]
    if ((values["pit"] < 0) | (values["pit"] > 1)).any():
        raise ValueError("PIT probabilities must lie within [0, 1]")
    if "origin" in values:
        values = values.sort_values("origin")
    values = values.drop_duplicates(["decision_lead", "stay_week", "product_id"], keep="last")
    values = values.loc[np.isfinite(values["pit"])]
    if values.empty:
        logger.warning("No valid matched PIT observations; using default scenario factor loadings")
        return FactorLoadings.default()
    lead = int(values["decision_lead"].value_counts().sort_index().idxmax())
    values = values.loc[values["decision_lead"] == lead]
    values["score"] = ndtri(values["pit"].to_numpy(float).clip(1e-6, 1 - 1e-6))
    wide = values.pivot(index="stay_week", columns="product_id", values="score")
    correlations = wide.corr(min_periods=3).to_numpy(float)
    ordered = catalog.set_index("product_id").loc[wide.columns]
    destinations = ordered["destination_id"].to_numpy()
    regions = ordered["region"].to_numpy()
    left, right = np.triu_indices(len(ordered), k=1)
    paired = correlations[left, right]
    same_destination = destinations[left] == destinations[right]
    same_region = regions[left] == regions[right]
    classes = (~same_region, same_region & ~same_destination, same_destination)
    counts = tuple(int(np.count_nonzero(mask & np.isfinite(paired))) for mask in classes)
    if min(counts) < 30:
        logger.warning(
            "Insufficient PIT pairs %s (need 30 per class); using default loadings", counts
        )
        return replace(
            FactorLoadings.default(),
            pairs_g=counts[0],
            pairs_r=counts[1],
            pairs_d=counts[2],
            decision_lead=lead,
        )
    estimates = tuple(float(paired[mask & np.isfinite(paired)].mean()) for mask in classes)
    return FactorLoadings(
        estimates[0],
        estimates[1],
        estimates[2],
        counts[0],
        counts[1],
        counts[2],
        decision_lead=lead,
    )
