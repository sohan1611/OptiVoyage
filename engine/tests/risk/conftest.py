"""Deterministic INR economics, public event metadata and joint risk inputs."""

import numpy as np
import pandas as pd
import pytest

from optivoyage.risk import ScenarioInputs
from optivoyage.scenarios import FactorLoadings, QuantileMarginals


@pytest.fixture
def risk_case() -> tuple[pd.DataFrame, np.ndarray, ScenarioInputs]:
    items = pd.DataFrame(
        {
            "item_id": ["a", "b", "c", "d"],
            "line_id": ["line-a", "line-b", "line-c", "line-d"],
            "destination_id": ["goa", "kochi", "dubai", "singapore"],
            "region": ["india", "india", "gulf", "asia"],
            "supplier_id": ["s1", "s1", "s2", "s2"],
            "unit_cost": [60.0, 65.0, 80.0, 75.0],
            "selling_price": [120.0, 130.0, 150.0, 145.0],
            "market_rate": [110.0, 140.0, 140.0, 150.0],
            "salvage_value": 15.0,
            "lot_size": 1,
            "min_units": 0,
            "available_units": 100,
            "currency": ["INR", "INR", "USD", "USD"],
            "payment_terms": ["prepaid", "prepaid", "deferred", "prepaid"],
            "travel_week": pd.Timestamp("2027-07-05"),
            "refund_share": 0.8,
            "release_days": 14,
        }
    )
    marginals = QuantileMarginals.from_quantiles(
        tuple(items["item_id"]), values=np.tile([4, 8, 14, 22, 35, 48, 65], (4, 1))
    )
    events = pd.DataFrame(
        {
            "event_id": ["largest", "overlap", "outside", "elsewhere"],
            "start_date": pd.to_datetime(["2027-07-05", "2027-07-05", "2027-08-01", "2027-07-05"]),
            "end_date": pd.to_datetime(["2027-07-11", "2027-07-11", "2027-08-07", "2027-07-11"]),
            "scope": ["destination", "all", "all", "destination"],
            "scope_value": ["goa", None, None, "paris"],
            "intensity": [1.0, 0.2, 3.0, 3.0],
        }
    )
    fx = pd.DataFrame(
        {
            "currency": "USD",
            "week": pd.to_datetime(["2026-10-26", "2026-11-02", "2026-11-09", "2026-11-16"]),
            "inr_per_unit": [85.0, 85.5, 85.3, 85.6],
        }
    )
    inputs = ScenarioInputs(
        marginals,
        items.copy(),
        FactorLoadings.default(),
        cancellation_rates=0.15,
        fx=fx,
        as_of=pd.Timestamp("2026-11-16"),
        calendar_events=events,
        plan_id="plan-example",
        in_sample_seed=19,
    )
    return items, np.array([40, 35, 30, 20]), inputs
