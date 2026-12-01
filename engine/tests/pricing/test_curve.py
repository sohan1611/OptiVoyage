"""Full-distribution economics, price optimality and conditional liquidation prices."""

from dataclasses import FrozenInstanceError, replace

import numpy as np
import pytest

from optivoyage.optimize.distributions import WEIGHTS
from optivoyage.pricing.curve import PricingInputs, markdown_ladder, pricing_curve


def test_curve_grid_and_refined_optimal_profit(inputs: PricingInputs) -> None:
    curve = pricing_curve(inputs)
    assert len(curve.points) == 41
    assert [point.price for point in curve.points] == pytest.approx(np.linspace(700, 1_400, 41))
    assert all(
        left.conversion > right.conversion
        for left, right in zip(curve.points, curve.points[1:], strict=False)
    )
    optimum = inputs.evaluate(curve.optimal_price, inputs.capacity())
    assert optimum.expected_profit >= max(point.expected_profit for point in curve.points)
    for point in curve.points:
        scale = inputs.response.conversion(point.price) / inputs.response.conversion(
            inputs.current_price
        )
        sales = float(np.minimum(inputs.distribution.grid[0] * scale, inputs.capacity()) @ WEIGHTS)
        assert point.expected_demand == pytest.approx(inputs.distribution.mean()[0] * scale)
        assert point.expected_revenue == pytest.approx(point.price * sales)
        assert point.expected_profit == pytest.approx(
            point.expected_revenue
            + inputs.salvage_value * (inputs.capacity() - sales)
            - inputs.unit_cost * inputs.capacity()
        )


def test_binding_capacity_raises_optimal_price(inputs: PricingInputs) -> None:
    unconstrained = pricing_curve(replace(inputs, planned_quantity=1_000))
    binding = pricing_curve(replace(inputs, planned_quantity=5))
    assert binding.optimal_price >= unconstrained.optimal_price


def test_conservative_tail_keeps_guardrails_and_lot_capacity(inputs: PricingInputs) -> None:
    candidate = replace(
        inputs,
        response=replace(
            inputs.response,
            support_edge=1.20,
            tail_slope=-4,
            observed_price_bounds=(900, 1_200),
        ),
    )
    curve = pricing_curve(candidate)
    assert curve.points[0].price == pytest.approx(700)
    assert curve.points[-1].price == pytest.approx(1_400)
    assert curve.points[0].price <= curve.optimal_price <= curve.points[-1].price
    assert curve.price_floor <= curve.optimal_price <= curve.price_cap
    assert curve.support_band is not None
    assert (curve.support_band.min, curve.support_band.max) == (900, 1_200)
    assert all(point.within_guardrails for point in curve.points)
    assert all(point.in_support == (900 <= point.price <= 1_200) for point in curve.points)
    expected_sales = (
        candidate.evaluate(curve.optimal_price, candidate.capacity()).expected_revenue
        / curve.optimal_price
    )
    assert curve.break_even_price == pytest.approx(
        (
            candidate.unit_cost * candidate.capacity()
            - candidate.salvage_value * (candidate.capacity() - expected_sales)
        )
        / expected_sales
    )
    assert candidate.capacity() == inputs.capacity()


def test_markdowns_nonincreasing_and_above_salvage(inputs: PricingInputs) -> None:
    curve = pricing_curve(inputs)
    ladder = curve.markdown_ladder
    assert ladder == markdown_ladder(curve.optimal_price, inputs.salvage_value)
    assert [step.days_before for step in ladder] == [60, 30, 14, 7, 3]
    assert [step.price for step in ladder] == sorted([step.price for step in ladder], reverse=True)
    assert all(
        step.price >= inputs.salvage_value and "Pickup below" in step.trigger for step in ladder
    )
    assert ladder[-1].price == inputs.salvage_value


def test_not_only_median_and_feasible_lots(inputs: PricingInputs) -> None:
    narrow = replace(inputs, quantiles=(45.0,) * 7, planned_quantity=50)
    wide = replace(inputs, planned_quantity=50)
    assert (
        narrow.evaluate(inputs.current_price, 50).expected_profit
        != wide.evaluate(inputs.current_price, 50).expected_profit
    )
    for candidate in (inputs, replace(inputs, min_units=17), replace(inputs, available_units=3)):
        quantity = candidate.capacity()
        assert quantity % candidate.lot_size == 0
        assert quantity <= candidate.available_units
        assert quantity == 0 or quantity >= candidate.min_units


def test_zero_capacity_and_immutable_records(inputs: PricingInputs) -> None:
    curve = pricing_curve(replace(inputs, planned_quantity=0))
    assert all(point.expected_profit == point.expected_revenue == 0 for point in curve.points)
    assert curve.break_even_price is None
    assert curve.break_even_reason
    assert curve.support_band is None
    assert curve.support_reason
    with pytest.raises(FrozenInstanceError):
        curve.optimal_price = 1  # type: ignore[misc]
