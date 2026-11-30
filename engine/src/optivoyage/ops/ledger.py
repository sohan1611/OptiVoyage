"""Replay revealed inventory movements by product and travel week."""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from datetime import date
from typing import TYPE_CHECKING

from optivoyage.ops.models import SimActionKind, SimEvent

if TYPE_CHECKING:
    from optivoyage.ops.session import LineState


@dataclass(slots=True)
class _Movements:
    topped_up_units: int = 0
    sold_units: int = 0
    cancelled_units: int = 0
    released_units: int = 0
    resold_units: int = 0
    expired_units: int = 0
    salvaged_units: int = 0
    cost_inr: float = 0.0
    revenue_inr: float = 0.0


def _settlement(event: SimEvent) -> bool:
    return event.salvaged_units is not None or (
        event.kind == "markdown" and event.message == "Final unsold inventory recovered at salvage"
    )


def _inventory_event(event: SimEvent) -> bool:
    return (
        event.kind in {"booking", "cancellation", "release", "resale"}
        or (
            event.action == SimActionKind.TOP_UP
            or (
                event.action is None
                and event.kind == "action"
                and event.message == "Applied top_up"
            )
        )
        or _settlement(event)
    )


def _replay(state: "LineState", events: Iterable[SimEvent]) -> _Movements:
    initial = state.lots[0]
    values = _Movements()
    costs = [initial.bought * initial.unit_cost]
    for event in events:
        units, amount = event.units or 0, event.amount or 0.0
        match event.kind:
            case "booking":
                values.sold_units += units
            case "cancellation":
                values.sold_units -= units
                values.cancelled_units += units
            case "release":
                values.released_units += units
            case "resale":
                values.resold_units += units
            case "action":
                values.topped_up_units += units
                costs.append(-amount)
                continue
            case "markdown":
                salvaged = event.salvaged_units
                if salvaged is None:
                    # Legacy final markdowns recorded the total unsold quantity only.
                    salvaged = sum(lot.unsold for lot in state.lots if lot.salvage_value > 0)
                values.salvaged_units += salvaged
                values.expired_units += units - salvaged
        values.revenue_inr += amount
    values.cost_inr = sum(costs)
    return values


def _legacy_snapshot(state: "LineState", cancelled: int) -> _Movements:
    salvaged = (
        sum(lot.unsold for lot in state.lots if lot.salvage_value > 0) if state.settled else 0
    )
    return _Movements(
        topped_up_units=sum(lot.bought for lot in state.lots[1:]),
        sold_units=state.sold,
        cancelled_units=cancelled,
        released_units=sum(lot.released for lot in state.lots),
        resold_units=sum(lot.resold for lot in state.lots),
        expired_units=state.unsold - salvaged if state.settled else 0,
        salvaged_units=salvaged,
        cost_inr=sum(lot.bought * lot.unit_cost for lot in state.lots),
        revenue_inr=state.receipts,
    )


def inventory_ledger(
    states: "Sequence[LineState]",
    events: Iterable[SimEvent],
    projected_unsold: Iterable[float],
    *,
    revealed_week: date,
    static_plan_profit: float,
) -> dict[str, object]:
    """Project inventory events into unit/INR rows and KPI-compatible session totals.

    Older timelines lacked travel-week attribution. Use persisted lot balances
    when an old event could belong to several stays, and preserve the exact
    session cancellation count without guessing its allocation across those stays.
    """
    weeks_by_product: dict[str, list[date]] = defaultdict(list)
    for state in states:
        weeks_by_product[state.plan.product_id].append(state.plan.travel_week)
    assigned: dict[tuple[str, date], list[SimEvent]] = defaultdict(list)
    ambiguous: set[tuple[str, date]] = set()
    ambiguous_cancellations: set[tuple[str, date]] = set()
    total_cancelled = 0
    for event in events:
        if event.product_id is None or event.week > revealed_week or not _inventory_event(event):
            continue
        if event.kind == "cancellation":
            total_cancelled += event.units or 0
        if event.travel_week is not None:
            weeks = [event.travel_week]
        elif _settlement(event):
            weeks = [event.week]
        else:
            weeks = [week for week in weeks_by_product[event.product_id] if week >= event.week]
        if len(weeks) == 1:
            assigned[event.product_id, weeks[0]].append(event)
        else:
            keys = {(event.product_id, week) for week in weeks}
            ambiguous.update(keys)
            if event.kind == "cancellation":
                ambiguous_cancellations.update(keys)

    rows: list[dict[str, object]] = []
    movements: list[_Movements] = []
    purchased = remaining = 0
    projections: list[float] = []
    for state, projected_units in zip(states, projected_unsold, strict=True):
        plan = state.plan
        key = (plan.product_id, plan.travel_week)
        values = _replay(state, assigned[key])
        if key in ambiguous:
            values = _legacy_snapshot(state, values.cancelled_units)
        unsold = (
            plan.quantity
            + values.topped_up_units
            - values.sold_units
            - values.released_units
            - values.resold_units
            - values.expired_units
            - values.salvaged_units
        )
        realized_profit = values.revenue_inr - values.cost_inr
        rows.append(
            {
                "product_id": plan.product_id,
                "travel_week": plan.travel_week,
                "supplier_id": plan.supplier_id,
                "kind": plan.kind,
                **asdict(values),
                "purchased_units": plan.quantity,
                "cancelled_units": None
                if key in ambiguous_cancellations
                else values.cancelled_units,
                "cancellation_reason": (
                    "Earlier cancellation events were not tagged with a travel week."
                    if key in ambiguous_cancellations
                    else None
                ),
                "remaining_unsold_units": unsold,
                "projected_unsold_units": projected_units,
                "profit_inr": realized_profit,
            }
        )
        movements.append(values)
        purchased += plan.quantity
        remaining += unsold
        projections.append(projected_units)
    topped_up = sum(value.topped_up_units for value in movements)
    sold = sum(value.sold_units for value in movements)
    bought = purchased + topped_up
    return {
        "rows": rows,
        "totals": {
            "purchased_units": purchased,
            "topped_up_units": topped_up,
            "sold_units": sold,
            "cancelled_units": total_cancelled,
            "released_units": sum(value.released_units for value in movements),
            "resold_units": sum(value.resold_units for value in movements),
            "remaining_unsold_units": remaining,
            "expired_units": sum(value.expired_units for value in movements),
            "salvaged_units": sum(value.salvaged_units for value in movements),
            "projected_unsold_units": sum(projections),
            "cost_inr": sum(value.cost_inr for value in movements),
            "revenue_inr": sum(value.revenue_inr for value in movements),
            "profit_inr": sum(value.revenue_inr - value.cost_inr for value in movements),
            "static_plan_profit": static_plan_profit,
            "sell_through_to_date": sold / bought if bought else 0.0,
        },
    }
