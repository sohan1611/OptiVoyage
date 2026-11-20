"""Coordinate steps preserve expected profit and supplier lot constraints."""

from dataclasses import replace

import pytest

from optivoyage.pricing.curve import PricingInputs
from optivoyage.pricing.joint import coordinate_ascent


@pytest.mark.parametrize("quantity", [None, 0, 5, 80, 200])
def test_coordinate_ascent_is_monotone(inputs: PricingInputs, quantity: int | None) -> None:
    problem = replace(inputs, planned_quantity=quantity)
    path = coordinate_ascent(problem)
    assert 2 <= len(path) <= 11
    assert path[0].quantity == problem.capacity()
    assert [step.expected_profit for step in path] == sorted(step.expected_profit for step in path)
    assert path[-1].expected_profit >= path[0].expected_profit
    for step in path:
        assert step.quantity % problem.lot_size == 0
        assert step.quantity <= problem.available_units
        assert step.expected_profit == pytest.approx(
            problem.evaluate(step.price, step.quantity).expected_profit
        )
    assert path == coordinate_ascent(problem)
