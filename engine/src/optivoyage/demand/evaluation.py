"""Explicitly opted-in ground-truth validation of completed-item demand recovery."""

from dataclasses import asdict, dataclass, replace
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

from optivoyage.data.store import DatasetStore
from optivoyage.demand.unconstrain import unconstrain
from optivoyage.domain.time import week_start

if TYPE_CHECKING:
    from optivoyage.demand.backtest import BacktestReport


@dataclass(frozen=True, slots=True)
class UnconstrainingMetrics:
    """Unit-free errors on censored completed stays, plus all-completed-stay WAPE."""

    recovery_ratio: float
    wape: float
    median_absolute_percentage_error: float
    overall_wape: float
    censored_items: int


@dataclass(frozen=True, slots=True)
class UnconstrainingReport:
    """Search/EM and raw-booking errors on identical observed censoring cohorts.

    When some products have no search logs, search is unavailable and auto reports
    the mixed product-specific estimator. Only completed stays are compared with
    full-lifecycle hidden demand. Empty/zero-demand cohorts have zero error and a
    recovery ratio of one when both estimate and truth are zero.
    """

    search: UnconstrainingMetrics | None
    em: UnconstrainingMetrics
    auto: UnconstrainingMetrics
    raw_bookings: UnconstrainingMetrics
    log_price_slope: float

    def to_dict(self) -> dict[str, object]:
        """Return JSON-compatible nested metric dictionaries with dimensionless ratios."""
        return asdict(self)


def _metrics(joined: pd.DataFrame, column: str) -> UnconstrainingMetrics:
    truth = joined["true_demand"].to_numpy(dtype=np.float64)
    estimate = joined[column].to_numpy(dtype=np.float64)
    mask = joined["censored"].to_numpy(dtype=np.bool_)
    actual, predicted = truth[mask], estimate[mask]
    absolute = np.abs(predicted - actual)
    total = float(actual.sum())
    positive = actual > 0
    return UnconstrainingMetrics(
        recovery_ratio=float(predicted.sum()) / total if total else 1.0,
        wape=float(absolute.sum()) / total if total else 0.0,
        median_absolute_percentage_error=(
            float(np.median(absolute[positive] / actual[positive])) if positive.any() else 0.0
        ),
        overall_wape=float(np.abs(estimate - truth).sum()) / float(truth.sum())
        if truth.sum()
        else 0.0,
        censored_items=int(mask.sum()),
    )


def evaluate_unconstraining(store_with_hidden: DatasetStore) -> UnconstrainingReport:
    """Validate unit demand against hidden truth; requires explicit allow_hidden=True.

    Both estimators and raw bookings use auto's observed censoring cohort, without
    consulting truth to classify items. Products with absent logs use the documented
    capacity proxy. EM can also run when logs exist, using only their censor flags.
    """
    truth = store_with_hidden.hidden("ground_truth_demand")
    automatic = unconstrain(store_with_hidden)
    complete = automatic.loc[automatic["stay_week"] <= week_start(store_with_hidden.config.as_of)]
    joined = complete.merge(truth, on=["product_id", "stay_week"], validate="one_to_one")
    if len(joined) != len(complete):
        raise ValueError("Ground truth is missing completed observed items")
    em = unconstrain(store_with_hidden, "em")
    joined = joined.merge(
        em[["product_id", "stay_week", "unconstrained_demand"]].rename(
            columns={"unconstrained_demand": "em_demand"}
        ),
        on=["product_id", "stay_week"],
        validate="one_to_one",
    )
    auto_metrics = _metrics(joined, "unconstrained_demand")
    search = auto_metrics if automatic["method"].eq("search").all() else None
    return UnconstrainingReport(
        search=search,
        em=_metrics(joined, "em_demand"),
        auto=auto_metrics,
        raw_bookings=_metrics(joined, "observed_bookings"),
        log_price_slope=float(automatic.attrs["log_price_slope"]),
    )


def evaluate_forecast(
    store_with_hidden: DatasetStore, report: "BacktestReport"
) -> "BacktestReport":
    """Add hidden-demand WAPE on exactly the backtest rows; requires allow_hidden=True.

    Hidden demand is used solely for scoring completed test stays. Repeated items
    across origins/leads retain their original weights, and recovery metrics use
    the completed-stay censoring cohort from evaluate_unconstraining.
    """
    truth = store_with_hidden.hidden("ground_truth_demand")
    rows = report.predictions.merge(
        truth[["product_id", "stay_week", "true_demand"]],
        on=["product_id", "stay_week"],
        how="left",
        validate="many_to_one",
    )
    if rows["true_demand"].isna().any():
        raise ValueError("Ground truth is missing forecast test rows")
    actual = rows["true_demand"].to_numpy(float)
    total = float(actual.sum())
    error = float(np.abs(rows["q50"].to_numpy(float) - actual).sum())
    recovery = evaluate_unconstraining(store_with_hidden)
    return replace(
        report,
        ground_truth_wape=error / total if total else 0.0,
        unconstraining_recovery=recovery.auto.recovery_ratio,
        unconstraining_wape=recovery.auto.wape,
        raw_bookings_wape=recovery.raw_bookings.wape,
    )
