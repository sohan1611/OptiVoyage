"""Scenario-optimal incremental values of release-back and surplus resale rights."""

from dataclasses import asdict, dataclass, replace
from datetime import date

import numpy as np
import pandas as pd
from numpy.typing import ArrayLike, NDArray

from optivoyage.optimize._portfolio import prepare_data, scenario_profits
from optivoyage.scenarios import ScenarioSet


@dataclass(frozen=True, slots=True)
class LineOptionValue:
    """INR option gains above existing salvage; combined value avoids double counting."""

    line_id: str
    release_back_value: float
    resale_value: float
    combined_value: float

    def to_dict(self) -> dict[str, object]:
        """Return a line's standalone and jointly exercisable expected INR gains."""
        return asdict(self)


@dataclass(frozen=True, slots=True)
class OptionValues:
    """Per-line and additive portfolio values of optional surplus recovery in INR."""

    per_line: tuple[LineOptionValue, ...]
    release_back_value: float
    resale_value: float
    total_value: float

    def to_dict(self) -> dict[str, object]:
        """Return native monetary totals and a JSON array of line valuations."""
        return {
            "per_line": [line.to_dict() for line in self.per_line],
            "release_back_value": self.release_back_value,
            "resale_value": self.resale_value,
            "total_value": self.total_value,
        }


def value_options(
    items: pd.DataFrame,
    quantities: ArrayLike,
    scenarios: ScenarioSet,
    *,
    as_of: date | pd.Timestamp,
    resale_discount: ArrayLike = 0.5,
) -> OptionValues:
    """Value flexibility on N lines and S scenarios using INR/unit offer terms.

    Release refunds refund_share times the contracted INR unit cost, available
    through travel_week minus release_days (inclusive). Resale pays (1-discount)
    times each scenario selling price. Each option may be declined, and surplus
    earns at least existing salvage. Exercise uses perfect scenario information
    at the deadline, so these are upper-bound values absent a booking-path model.
    Standalone values are not additive: total_value uses the best recovery right
    per scenario. Quantities and scalar/N-vector discounts follow item row order.
    """
    required = {"refund_share", "release_days", "travel_week"}
    if not required.issubset(items.columns):
        raise ValueError("Option valuation requires refund_share, release_days and travel_week")
    data = prepare_data(items, scenarios)
    _, baseline = scenario_profits(data, quantities)
    refund, release_days = (
        items[column].to_numpy(float) for column in ("refund_share", "release_days")
    )
    discount = np.asarray(resale_discount, dtype=np.float64)
    if discount.ndim > 1 or (discount.ndim == 1 and len(discount) != len(items)):
        raise ValueError("resale_discount must be a scalar or N-vector in item order")
    if not np.isfinite(discount).all() or ((discount < 0) | (discount > 1)).any():
        raise ValueError("resale_discount must lie within [0, 1]")
    if not np.isfinite(refund).all() or ((refund < 0) | (refund > 1)).any():
        raise ValueError("refund_share must lie within [0, 1]")
    if (
        not np.isfinite(release_days).all()
        or (release_days < 0).any()
        or (release_days != np.floor(release_days)).any()
    ):
        raise ValueError("release_days must contain nonnegative integer days")
    weeks = pd.to_datetime(items["travel_week"])
    cutoff = pd.Timestamp(as_of)
    if weeks.isna().any() or pd.isna(cutoff):
        raise ValueError("Option valuation requires valid travel_week and as_of dates")
    eligible = np.asarray(cutoff <= weeks - pd.to_timedelta(release_days, unit="D"))
    release_recovery = np.where(eligible, refund * data.cost, 0.0)
    resale_recovery = (data.margin + data.salvage) * (1 - discount)

    def gain(recovery: NDArray[np.float64]) -> NDArray[np.float64]:
        # A higher refund may make withholding a low-price retail sale optimal.
        # Evaluate the change in the shared recourse expression; sunk cost cancels.
        extra = np.maximum(0, recovery - data.salvage)
        flexible = replace(data, margin=data.margin - extra, purchase=data.purchase - extra)
        _, profit = scenario_profits(flexible, quantities)
        return np.maximum(0, profit - baseline)

    release_gain = gain(release_recovery)
    resale_gain = gain(resale_recovery)
    release_values = release_gain.mean(axis=0)
    resale_values = resale_gain.mean(axis=0)
    combined = np.maximum(release_gain, resale_gain).mean(axis=0)
    line_ids = items.get("line_id", items["item_id"])
    if line_ids.isna().any() or line_ids.astype(str).duplicated().any():
        raise ValueError("Plan line IDs must be unique and nonmissing")
    lines = tuple(
        LineOptionValue(
            str(line_ids.iloc[i]),
            float(release_values[i]),
            float(resale_values[i]),
            float(combined[i]),
        )
        for i in range(len(items))
    )
    return OptionValues(
        lines, float(release_values.sum()), float(resale_values.sum()), float(combined.sum())
    )
