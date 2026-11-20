"""Deterministic purchasing explanations based on observed business signals."""

from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True, slots=True)
class ReasonCode:
    """A stable reason identifier and a short numerical business explanation."""

    code: str
    label: str


def reason_codes(
    *,
    p50: float,
    last_year: float,
    sold_out_last_year: bool,
    cost: float,
    market_rate: float,
    price: float,
    event_intensity: float,
    refund_share: float,
) -> tuple[ReasonCode, ...]:
    """Return reasons in fixed code order; prices are INR/unit and shares dimensionless."""
    result = []
    if isfinite(last_year) and last_year >= 0 and p50 >= 1.2 * last_year:
        result.append(
            ReasonCode(
                "DEMAND_SURGE",
                f"Forecast bookings {p50 / last_year - 1:.0%} above last year"
                if last_year > 0
                else f"Forecast {p50:.0f} bookings versus 0 last year",
            )
        )
    if sold_out_last_year:
        result.append(ReasonCode("SELLOUT_HISTORY", "Sold out in this week 1 year ago"))
    if cost <= 0.85 * market_rate:
        result.append(
            ReasonCode(
                "RATE_BELOW_CURVE", f"Supplier rate {1 - cost / market_rate:.0%} below market"
            )
        )
    if event_intensity >= 0.3:
        result.append(ReasonCode("EVENT", f"Travel-week event intensity {event_intensity:.0%}"))
    if refund_share >= 0.5:
        result.append(ReasonCode("SAFE_SALVAGE", f"Supplier refunds {refund_share:.0%} of cost"))
    if cost > 0 and (price - cost) / cost >= 0.3:
        result.append(
            ReasonCode("HIGH_MARGIN", f"Selling markup {(price - cost) / cost:.0%} on cost")
        )
    return tuple(result)
