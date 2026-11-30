"""First-order exclusions, binding limits and compulsory whole-lot orders."""

from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

from optivoyage.demand.baseline import QUANTILE_COLUMNS
from optivoyage.optimize.diagnostics import allocation_diagnostics
from optivoyage.optimize.greedy import allocate_greedy
from optivoyage.optimize.milp import solve_portfolio
from optivoyage.scenarios import FactorLoadings, ScenarioSet


@pytest.fixture
def offer() -> pd.DataFrame:
    items = pd.DataFrame(
        {
            "item_id": ["one"],
            "offer_id": ["offer-1"],
            "product_id": ["p1"],
            "product_name": ["Suite"],
            "destination_id": ["goa"],
            "destination_name": ["Goa"],
            "supplier_id": ["supplier-1"],
            "supplier_name": ["Supplier"],
            "kind": ["hotel_room"],
            "travel_week": [pd.Timestamp("2026-12-07")],
            "unit_cost": [100.0],
            "selling_price": [260.0],
            "salvage_value": [0.0],
            "market_rate": [260.0],
            "lot_size": [2],
            "min_units": [0],
            "available_units": [4],
            "hist_same_week_last_year": [4.0],
            "sold_out_last_year": [False],
            "cal_event_intensity": [0.0],
            "refund_share": [0.0],
        }
    )
    items[QUANTILE_COLUMNS] = np.full((1, 7), 4.0)
    return items


def _scenarios() -> ScenarioSet:
    return ScenarioSet(
        ("one",),
        np.array([[0.0], [4.0]]),
        np.ones((2, 1)),
        np.ones((2, 1)),
        7,
        FactorLoadings.default(),
    )


def test_binding_counts_and_lot_rounding(offer: pd.DataFrame) -> None:
    results, excluded = allocation_diagnostics(offer, offer, offer, np.array([4]), 400, 1, 1)
    limits = {row.name: row for row in results}
    assert excluded == ()
    assert set(limits) == {
        "budget",
        "destination_share",
        "supplier_share",
        "offer_availability",
        "lot_rounding",
    }
    assert limits["budget"].binding
    assert limits["budget"].used == 400
    assert limits["destination_share"].used == 1
    assert "At cap: goa" in limits["destination_share"].detail
    assert limits["supplier_share"].binding
    assert "supplier-1" in limits["supplier_share"].detail
    assert limits["offer_availability"].binding
    assert limits["offer_availability"].used == 1
    results, excluded = allocation_diagnostics(offer, offer, offer, np.array([0]), 150, 1, 1)
    rounding = next(row for row in results if row.name == "lot_rounding")
    assert rounding.binding
    assert (rounding.used, rounding.slack) == (100, 50)
    assert excluded[0].reason == "budget_exhausted"
    reduced_availability = offer.assign(available_units=3)
    results, _ = allocation_diagnostics(
        reduced_availability, reduced_availability, reduced_availability, np.array([2]), 500, 1, 1
    )
    assert next(row.used for row in results if row.name == "lot_rounding") == 100


def test_empty_candidates_still_emit_all_limits(offer: pd.DataFrame) -> None:
    empty = offer.iloc[:0]
    constraints, excluded = allocation_diagnostics(
        empty, empty, empty, np.array([], dtype=np.int64), 500, 1, 1
    )
    assert len(constraints) == 5
    assert all(row.used == 0 for row in constraints)
    assert excluded == ()


@pytest.mark.parametrize(
    ("destination_share", "supplier_share", "changes", "reason"),
    [
        (0.1, 1, {}, "destination_cap"),
        (1, 0.1, {}, "supplier_cap"),
        (1, 1, {"selling_price": 90.0}, "negative_margin"),
        (1, 1, {"available_units": 1}, "no_availability"),
        (1, 1, {}, "other"),
    ],
)
def test_first_order_exclusion(
    offer: pd.DataFrame,
    destination_share: float,
    supplier_share: float,
    changes: dict[str, float],
    reason: str,
) -> None:
    offer = offer.assign(**changes)
    _, excluded = allocation_diagnostics(
        offer, offer, offer, np.array([0]), 500, destination_share, supplier_share
    )
    assert excluded[0].reason == reason
    assert excluded[0].detail


def test_exact_exclusion_uses_joint_loss_delta(offer: pd.DataFrame) -> None:
    scenarios = _scenarios()
    solution = solve_portfolio(offer, scenarios, 500, 0.5, 0.95, 1, 1)
    assert not solution.fallback
    np.testing.assert_array_equal(solution.quantities, [0])
    _, excluded = allocation_diagnostics(
        offer,
        offer,
        offer,
        solution.quantities,
        500,
        1,
        1,
        scenarios=scenarios,
        risk_aversion=0.5,
    )
    assert excluded[0].reason == "risk_penalty"
    assert excluded[0].expected_unit_margin == 30
    assert "100.00" in excluded[0].detail


def test_compulsory_lot_survives_negative_profit_and_solver_fallback(offer: pd.DataFrame) -> None:
    offer["selling_price"] = 90.0
    floor = np.array([2], dtype=np.int64)
    greedy = allocate_greedy(offer, 500, minimum_quantities=floor)
    np.testing.assert_array_equal(greedy.quantities, floor)
    scenarios = _scenarios()
    exact = solve_portfolio(offer, scenarios, 500, 0.5, 0.95, 1, 1, minimum_quantities=floor)
    assert not exact.fallback
    np.testing.assert_array_equal(exact.quantities, floor)
    with patch("optivoyage.optimize.milp.milp", side_effect=RuntimeError("solver unavailable")):
        fallback = solve_portfolio(offer, scenarios, 500, 0.5, 0.95, 1, 1, minimum_quantities=floor)
    assert fallback.fallback
    assert fallback.feasible
    np.testing.assert_array_equal(fallback.quantities, floor)
