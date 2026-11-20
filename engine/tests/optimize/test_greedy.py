"""Randomized lot feasibility and comparison to a tiny integer oracle."""

from itertools import product

import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from optivoyage.demand.baseline import QUANTILE_COLUMNS
from optivoyage.optimize.distributions import QuantileDistributions
from optivoyage.optimize.greedy import allocate_greedy
from optivoyage.optimize.newsvendor import expected_profit


def instance(seed: int, n: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    frame = pd.DataFrame(
        {
            "item_id": [f"item-{i}" for i in range(n)],
            "destination_id": rng.integers(0, 3, n).astype(str),
            "supplier_id": rng.integers(0, 3, n).astype(str),
            "unit_cost": rng.integers(1, 15, n).astype(float),
            "selling_price": rng.integers(10, 30, n).astype(float),
            "salvage_value": np.zeros(n),
            "lot_size": rng.integers(1, 4, n),
            "min_units": rng.integers(0, 7, n),
            "available_units": rng.integers(0, 13, n),
        }
    )
    frame[QUANTILE_COLUMNS] = np.sort(rng.uniform(0, 15, (n, 7)), axis=1)
    return frame


def assert_feasible(frame: pd.DataFrame, q: np.ndarray, budget: float, d: float, s: float) -> None:
    spend = frame["unit_cost"].to_numpy() * q
    assert spend.sum() <= budget
    assert (q % frame["lot_size"].to_numpy() == 0).all()
    assert ((q == 0) | (q >= frame["min_units"].to_numpy())).all()
    assert (q <= frame["available_units"].to_numpy()).all()
    assert (q >= 0).all()
    for column, share in (("destination_id", d), ("supplier_id", s)):
        assert (pd.Series(spend).groupby(frame[column]).sum() <= share * budget).all()


@settings(max_examples=220, deadline=None)
@given(
    seed=st.integers(0, 1_000_000),
    n=st.integers(1, 15),
    budget=st.integers(1, 1000),
    destination_share=st.sampled_from([0.25, 0.5, 1.0]),
    supplier_share=st.sampled_from([0.2, 0.6, 1.0]),
)
def test_random_feasibility(
    seed: int, n: int, budget: int, destination_share: float, supplier_share: float
) -> None:
    frame = instance(seed, n)
    allocation = allocate_greedy(frame, budget, destination_share, supplier_share)
    assert_feasible(frame, allocation.quantities, budget, destination_share, supplier_share)


@settings(max_examples=200, deadline=None)
@given(
    seed=st.integers(0, 1_000_000),
    n=st.integers(1, 3),
    budget=st.integers(1, 120),
    share=st.sampled_from([0.25, 0.5, 1.0]),
)
def test_tiny_matches_brute_force(seed: int, n: int, budget: int, share: float) -> None:
    frame = instance(seed, n)
    dist = QuantileDistributions(frame[QUANTILE_COLUMNS].to_numpy())
    c, p, v = (
        frame[column].to_numpy() for column in ("unit_cost", "selling_price", "salvage_value")
    )
    actual = allocate_greedy(frame, budget, share, share)
    best = 0.0
    choices = [
        [
            0,
            *range(
                ((int(row.min_units) + int(row.lot_size) - 1) // int(row.lot_size))
                * int(row.lot_size)
                or int(row.lot_size),
                int(row.available_units) + 1,
                int(row.lot_size),
            ),
        ]
        for row in frame.itertuples()
    ]
    for quantities in product(*choices):
        q = np.array(quantities)
        spend = q * c
        if spend.sum() > budget:
            continue
        if any(
            (pd.Series(spend).groupby(frame[column]).sum() > budget * share).any()
            for column in ("destination_id", "supplier_id")
        ):
            continue
        best = max(best, float(expected_profit(dist, q, p, c, v).sum()))
    assert float(expected_profit(dist, actual.quantities, p, c, v).sum()) == pytest.approx(
        best, abs=1e-8
    )


def test_deterministic_ties_and_first_block() -> None:
    frame = instance(1, 4)
    frame["unit_cost"], frame["selling_price"], frame["lot_size"] = 1.0, 2.0, 2
    frame["min_units"], frame["available_units"] = 5, 10
    frame[QUANTILE_COLUMNS] = 100.0
    q = allocate_greedy(frame, 7).quantities
    np.testing.assert_array_equal(q, [6, 0, 0, 0])
    assert allocate_greedy(frame, 5).quantities.sum() == 0
    shuffled = frame.sample(frac=1, random_state=4)
    result = allocate_greedy(shuffled, 7).quantities
    assert shuffled.iloc[np.flatnonzero(result)[0]]["item_id"] == "item-0"
