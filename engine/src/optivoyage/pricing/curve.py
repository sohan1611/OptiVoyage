"""Capacity-aware price curves integrating all seven forecast quantiles."""

from dataclasses import asdict, dataclass, field, replace
from datetime import date
from math import ceil, floor, isfinite

import numpy as np
from scipy.optimize import minimize_scalar

from optivoyage.optimize.distributions import WEIGHTS, QuantileDistributions
from optivoyage.optimize.newsvendor import newsvendor_quantity
from optivoyage.pricing.response import PriceResponse

PRICE_FLOOR_MULTIPLIER = 0.7
PRICE_CAP_MULTIPLIER = 1.4


@dataclass(frozen=True, slots=True)
class PricingPoint:
    """Selling price, unit demand, capacity-limited revenue and profit in INR."""

    price: float
    conversion: float
    expected_demand: float
    expected_revenue: float
    expected_profit: float
    in_support: bool | None = None
    within_guardrails: bool = False

    def to_dict(self) -> dict[str, object]:
        """Return exactly the scalar pricing-point contract fields."""
        return asdict(self)


@dataclass(frozen=True, slots=True)
class MarkdownStep:
    """Conditional selling price in INR at an integer number of days before travel."""

    days_before: int
    price: float
    trigger: str

    def to_dict(self) -> dict[str, object]:
        """Return exactly the markdown-step contract fields."""
        return asdict(self)


@dataclass(frozen=True, slots=True)
class PriceSupportBand:
    """Minimum and maximum observed selling price in INR/unit for the fitted response."""

    min: float
    max: float


@dataclass(frozen=True, slots=True)
class PricingCurve:
    """One product/week price decision, INR economics and dimensionless elasticity."""

    product_id: str
    travel_week: date
    unit_cost: float
    market_rate: float
    current_price: float
    optimal_price: float
    elasticity: float
    points: tuple[PricingPoint, ...]
    markdown_ladder: tuple[MarkdownStep, ...]
    break_even_price: float | None
    break_even_reason: str | None
    price_floor: float
    price_cap: float
    support_band: PriceSupportBand | None
    support_reason: str | None

    def to_dict(self) -> dict[str, object]:
        """Return JSON-ready fields matching the pricing-curve contract one to one."""
        result = asdict(self)
        result["travel_week"] = self.travel_week.isoformat()
        result["points"] = [point.to_dict() for point in self.points]
        result["markdown_ladder"] = [step.to_dict() for step in self.markdown_ladder]
        return result


@dataclass(frozen=True, slots=True)
class PricingInputs:
    """One forecast's seven unit quantiles at current price, plus observed INR economics.

    Planned quantity fixes capacity when supplied. Otherwise a feasible lot-rounded
    newsvendor purchase at the current price is held fixed throughout the curve.
    Salvage stays fixed while selling prices change; supplier limits bind purchases.
    """

    product_id: str
    travel_week: date
    market_rate: float
    current_price: float
    unit_cost: float
    salvage_value: float
    quantiles: tuple[float, ...]
    response: PriceResponse
    planned_quantity: int | None = None
    lot_size: int = 1
    min_units: int = 0
    available_units: int = 1_000_000
    sales_retention: float = 1.0
    distribution: QuantileDistributions = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        values = (self.market_rate, self.current_price, self.unit_cost, self.salvage_value)
        if not all(isfinite(value) for value in values) or min(values[:3]) <= 0:
            raise ValueError("Prices and cost must be finite and positive INR/unit")
        if not 0 <= self.salvage_value < self.unit_cost:
            raise ValueError("salvage_value must be nonnegative and below unit_cost")
        if self.travel_week.weekday() != 0:
            raise ValueError("travel_week must be a Monday")
        if self.lot_size <= 0 or self.min_units < 0 or self.available_units < 0:
            raise ValueError("Lot size must be positive; purchase bounds must be nonnegative")
        if self.planned_quantity is not None and self.planned_quantity < 0:
            raise ValueError("planned_quantity must be nonnegative units")
        if self.response.market_rate != self.market_rate:
            raise ValueError("Response and pricing inputs must use the same market_rate")
        object.__setattr__(
            self,
            "distribution",
            QuantileDistributions(
                np.asarray([self.quantiles], dtype=np.float64), self.sales_retention
            ),
        )

    def demand_scale(self, price: float) -> float:
        """Return the conversion ratio rescaling every unit demand quantile at price."""
        baseline = self.response.conversion(self.current_price)
        if baseline <= 0:
            raise ValueError("Current-price conversion must be positive to rescale demand")
        return self.response.conversion(price) / baseline

    def quantity_at(self, price: float) -> int:
        """Return feasible newsvendor units at INR price, choosing adjacent whole lots."""
        scale = self.demand_scale(price)
        distribution = QuantileDistributions(
            self.distribution.quantiles * scale, self.sales_retention
        )
        target = float(
            newsvendor_quantity(distribution, price, self.unit_cost, self.salvage_value)[0]
        )
        lot = self.lot_size
        first = max(lot, ceil(self.min_units / lot) * lot)
        upper = self.available_units // lot * lot
        candidates = {0}
        for quantity in (first, floor(target / lot) * lot, ceil(target / lot) * lot, upper):
            if first <= quantity <= upper:
                candidates.add(quantity)
        return max(
            sorted(candidates),
            key=lambda quantity: self.evaluate(price, quantity).expected_profit,
        )

    def capacity(self) -> int:
        """Return supplied planned units or current-price newsvendor purchase units."""
        return (
            self.planned_quantity
            if self.planned_quantity is not None
            else self.quantity_at(self.current_price)
        )

    def price_bounds(self) -> tuple[float, float]:
        """Return the existing market-relative optimization limits in INR per unit."""
        return PRICE_FLOOR_MULTIPLIER * self.market_rate, PRICE_CAP_MULTIPLIER * self.market_rate

    def evaluate(self, price: float, quantity: int) -> PricingPoint:
        """Integrate E[min(D(p),q)] and salvage of unsold units on 401 forecast knots."""
        scale = self.demand_scale(price)
        demand = float(self.distribution.mean()[0]) * scale
        sales = float(np.minimum(self.distribution.grid[0] * scale, quantity) @ WEIGHTS)
        revenue = price * sales
        profit = revenue + self.salvage_value * (quantity - sales) - self.unit_cost * quantity
        return PricingPoint(price, self.response.conversion(price), demand, revenue, profit)


def optimal_point(inputs: PricingInputs, quantity: int) -> PricingPoint:
    """Maximize expected INR profit on the market-relative grid, refining its best interval."""
    prices = np.linspace(*inputs.price_bounds(), 41)
    points = [inputs.evaluate(float(price), quantity) for price in prices]
    best_index = max(range(len(points)), key=lambda index: points[index].expected_profit)
    best = points[best_index]
    lower, upper = prices[max(0, best_index - 1)], prices[min(40, best_index + 1)]
    refined = minimize_scalar(
        lambda price: -inputs.evaluate(float(price), quantity).expected_profit,
        bounds=(float(lower), float(upper)),
        method="bounded",
        options={"xatol": inputs.market_rate * 1e-9},
    )
    if refined.success:
        candidate = inputs.evaluate(float(refined.x), quantity)
        if candidate.expected_profit > best.expected_profit:
            best = candidate
    return best


def markdown_ladder(price: float, salvage_value: float) -> tuple[MarkdownStep, ...]:
    """Return conditional INR markdown prices at the standard offsets before travel."""
    start = max(price, salvage_value)
    return tuple(
        MarkdownStep(
            days,
            max(salvage_value, start - fraction * (start - salvage_value)),
            f"Pickup below {pickup}% of expected at {days} days before travel",
        )
        for days, fraction, pickup in (
            (60, 0.0, 50),
            (30, 0.25, 70),
            (14, 0.5, 80),
            (7, 0.75, 90),
            (3, 1.0, 95),
        )
    )


def pricing_curve(inputs: PricingInputs) -> PricingCurve:
    """Return 41 price points from 0.7 to 1.4 times market, optimal profit and markdowns.

    Forecast demand at the current selling price is rescaled by conversion for
    every quantile. Revenue excludes salvage; profit includes salvage on unsold
    capacity and the full purchase cost. Markdown prices end at the salvage floor.
    """
    quantity = inputs.capacity()
    lower, upper = inputs.price_bounds()
    support = inputs.response.observed_price_bounds
    points = tuple(
        replace(
            inputs.evaluate(float(price), quantity),
            in_support=None if support is None else bool(support[0] <= price <= support[1]),
            within_guardrails=bool(lower <= price <= upper),
        )
        for price in np.linspace(lower, upper, 41)
    )
    best = optimal_point(inputs, quantity)
    sales = best.expected_revenue / best.price
    net_cost = quantity * inputs.unit_cost - (quantity - sales) * inputs.salvage_value
    return PricingCurve(
        inputs.product_id,
        inputs.travel_week,
        inputs.unit_cost,
        inputs.market_rate,
        inputs.current_price,
        best.price,
        inputs.response.elasticity(best.price),
        points,
        markdown_ladder(best.price, inputs.salvage_value),
        net_cost / sales if sales > 0 else None,
        None if sales > 0 else "No expected sales at the recommended price.",
        lower,
        upper,
        PriceSupportBand(*support) if support is not None else None,
        None if support is not None else "No observed selling prices supported a response fit.",
    )
