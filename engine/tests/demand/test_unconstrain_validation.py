"""Small-preset ground-truth recovery with search logs present and removed."""

from dataclasses import replace
from pathlib import Path

import pytest

from optivoyage.data import DatasetStore, write_dataset
from optivoyage.demand.evaluation import evaluate_unconstraining
from optivoyage.demand.unconstrain import unconstrain
from optivoyage.domain.time import week_start
from optivoyage.twin.simulator import TwinOutput


@pytest.mark.slow
def test_unconstrain_small_recovery(tmp_path: Path, small_twin: TwinOutput) -> None:
    write_dataset(small_twin, tmp_path)
    store = DatasetStore.open(tmp_path, "small", allow_hidden=True)
    report = evaluate_unconstraining(store)
    assert report.search is not None
    assert 0.90 <= report.search.recovery_ratio <= 1.10
    assert report.search.wape <= 0.5 * report.raw_bookings.wape
    assert report.search.overall_wape < report.raw_bookings.overall_wape


@pytest.mark.slow
def test_unconstrain_small_em_without_searches(tmp_path: Path, small_twin: TwinOutput) -> None:
    observed = dict(small_twin.observed)
    observed["searches"] = observed["searches"].iloc[:0].copy()
    write_dataset(replace(small_twin, observed=observed), tmp_path)
    store = DatasetStore.open(tmp_path, "small", allow_hidden=True)
    result = unconstrain(store)
    assert result["method"].eq("em").all()
    # Evaluate against the original censor cohort, including items missed by the
    # public-capacity proxy after logs were removed.
    mask = (
        small_twin.observed["searches"]
        .groupby(["product_id", "stay_week"])["sold_out_searches"]
        .max()
        .gt(0)
    )
    joined = result.set_index(["product_id", "stay_week"]).join(
        store.hidden("ground_truth_demand").set_index(["product_id", "stay_week"])
    )
    censored = joined.loc[
        mask & (mask.index.get_level_values("stay_week") <= week_start(store.config.as_of))
    ]
    recovery = censored["unconstrained_demand"].sum() / censored["true_demand"].sum()
    assert 0.80 <= recovery <= 1.20
    report = evaluate_unconstraining(store)
    assert report.search is None
    assert 0.80 <= report.em.recovery_ratio <= 1.20
