"""Monotone alternating optimization of lot quantities and selling prices."""

from dataclasses import dataclass

from optivoyage.pricing.curve import PricingInputs, optimal_point


@dataclass(frozen=True, slots=True)
class JointStep:
    """One accepted price in INR, integer unit quantity and expected INR profit."""

    iteration: int
    price: float
    quantity: int
    expected_profit: float


def coordinate_ascent(inputs: PricingInputs) -> tuple[JointStep, ...]:
    """Alternate newsvendor units and optimal price for at most ten profitable updates.

    The initial planned quantity, or current-price newsvendor quantity, is recorded.
    Each coordinate is accepted only if profit does not decrease. Stop when an
    iteration improves profit by less than 0.1% of its prior absolute value.
    """
    quantity = inputs.capacity()
    price = inputs.current_price
    if not 0.7 * inputs.market_rate <= price <= 1.4 * inputs.market_rate:
        raise ValueError("Initial selling price must lie within 0.7 to 1.4 times market")
    point = inputs.evaluate(price, quantity)
    path = [JointStep(0, price, quantity, point.expected_profit)]
    for iteration in range(1, 11):
        previous = path[-1].expected_profit
        candidate_quantity = inputs.quantity_at(price)
        candidate = inputs.evaluate(price, candidate_quantity)
        if candidate.expected_profit >= point.expected_profit:
            quantity, point = candidate_quantity, candidate
        candidate = optimal_point(inputs, quantity)
        if candidate.expected_profit >= point.expected_profit:
            price, point = candidate.price, candidate
        path.append(JointStep(iteration, price, quantity, point.expected_profit))
        if point.expected_profit - previous < 0.001 * max(abs(previous), 1e-9):
            break
    return tuple(path)
