"""Weekly inventory operations with a paired no-action ledger and resumable state."""

import hashlib
import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from math import ceil, floor
from typing import Any, Literal, Self

import numpy as np
import pandas as pd

from optivoyage.data.store import DatasetStore
from optivoyage.domain.time import week_start
from optivoyage.ops.forecast import PickupProfile, fit_pickup_profiles, pickup_point
from optivoyage.ops.market import MarketReveal
from optivoyage.ops.models import (
    AdvanceRequest,
    PickupPoint,
    PickupSeries,
    Record,
    SimActionKind,
    SimActionRequest,
    SimActionResult,
    SimAlert,
    SimEvent,
    SimKpis,
    SimSession,
    SimSessionRequest,
    finite,
    monday,
)
from optivoyage.pipeline.planning import PlanLine
from optivoyage.pricing.response import PriceResponse, fit_price_responses

MIN_PRICE_MULTIPLIER = 0.5
MAX_PRICE_MULTIPLIER = 1.5
WEEK = timedelta(weeks=1)
DEFAULT_ADVANCE = AdvanceRequest()
logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class VisibleOffer(Record):
    """A revealed offer with remaining unit availability and INR unit cost."""

    offer_id: str
    product_id: str
    travel_week: date
    offer_week: date
    unit_cost: float
    lot_size: int
    min_units: int
    remaining: int
    release_deadline: date
    refund_share: float


@dataclass(frozen=True, slots=True)
class InventoryLot(Record):
    """One purchase's unit conservation and refundable booking revenue in INR."""

    offer_id: str
    bought: int
    unsold: int
    sold: int
    released: int
    resold: int
    unit_cost: float
    salvage_value: float
    release_deadline: date
    refund_share: float
    booked_revenue: float = 0.0


@dataclass(frozen=True, slots=True)
class LineState(Record):
    """Immutable line ledger; market bookings include pre-session public pickup."""

    plan: PlanLine
    lots: tuple[InventoryLot, ...]
    price: float
    market_on_books: int = 0
    market_rate: float = 1.0
    receipts: float = 0.0
    settled: bool = False
    points: tuple[PickupPoint, ...] = ()
    initial_on_books: int = 0
    forecast_total: float = 0.0
    sales_retention: float = 1.0

    @property
    def unsold(self) -> int:
        """Return remaining units, including retained units already valued at final salvage."""
        return sum(lot.unsold for lot in self.lots)

    @property
    def sold(self) -> int:
        """Return outstanding customer bookings in units, net of cancellations."""
        return sum(lot.sold for lot in self.lots)

    @property
    def profit(self) -> float:
        """Return net receipts less all original and top-up purchase costs, in INR."""
        return self.receipts - sum(lot.bought * lot.unit_cost for lot in self.lots)


def _offers(frame: pd.DataFrame) -> tuple[VisibleOffer, ...]:
    return tuple(
        VisibleOffer(
            str(row.offer_id),
            str(row.product_id),
            pd.Timestamp(row.travel_week).date(),
            pd.Timestamp(row.offer_week).date(),
            float(row.unit_cost),
            int(row.block_size),
            int(row.min_units),
            int(row.available_units),
            pd.Timestamp(row.travel_week).date() - timedelta(days=int(row.release_days)),
            float(row.refund_share),
        )
        for row in frame.itertuples(index=False)
    )


def _lot(offer: VisibleOffer, units: int, salvage: float) -> InventoryLot:
    return InventoryLot(
        offer.offer_id,
        units,
        units,
        0,
        0,
        0,
        offer.unit_cost,
        min(salvage, 0.95 * offer.unit_cost),
        offer.release_deadline,
        offer.refund_share,
    )


def _unit_map(frame: pd.DataFrame) -> dict[tuple[str, date], int]:
    grouped = frame.groupby(["product_id", "stay_week"])["units"].sum()
    return {(str(p), pd.Timestamp(w).date()): int(v) for (p, w), v in grouped.items()}


class OpsSession:
    """Operate a saved plan with weekly reveals and deterministic common random rounding.

    The initial summary is an unrevealed start week; the first advance reveals
    that week, subsequent advances move seven days. All purchase costs are paid
    up front. Receipts include net bookings, refunds, resales and final salvage.
    Cancellation refunds use each lot's average outstanding booking price.
    """

    def __init__(
        self, store: DatasetStore, plan: Sequence[PlanLine], request: SimSessionRequest
    ) -> None:
        if store.allow_hidden:
            raise ValueError("Operations requires a public DatasetStore")
        self._dataset = store.path.name
        self._request = request
        self._start = request.start_week or (week_start(store.config.as_of).date() + WEEK)
        first = week_start(store.config.as_of).date() + WEEK
        if self._start < first:
            raise ValueError("start_week must be after the dataset as_of week")
        ordered = tuple(sorted(plan, key=lambda line: line.line_id))
        if len({line.line_id for line in ordered}) != len(ordered) or len(
            {(line.product_id, line.travel_week) for line in ordered}
        ) != len(ordered):
            raise ValueError("Plan lines and product/travel-week pairs must be unique")
        for line in ordered:
            monday(line.travel_week)
            if line.travel_week < self._start:
                raise ValueError("Every plan travel week must be on or after start_week")
            if line.travel_week > week_start(store.config.horizon_end).date():
                raise ValueError("Plan travel weeks must be within the dataset horizon")
            if type(line.quantity) is not int or line.quantity < 0 or line.lot_size <= 0:
                raise ValueError("Plan quantities must be nonnegative integers with positive lots")
            if line.quantity % line.lot_size:
                raise ValueError("Plan quantity must be a whole number of lots")
            for name in ("unit_cost", "selling_price", "salvage_value", "demand_p50"):
                finite(getattr(line, name), name, 0)
            if line.unit_cost <= 0 or line.selling_price <= 0:
                raise ValueError("Plan cost and selling price must be positive INR")
        self._end = max((line.travel_week for line in ordered), default=self._start)
        self._current = self._start
        self._revealed = first - WEEK
        self._has_advanced = False
        self._keys = {(line.product_id, line.travel_week) for line in ordered}
        public_offers = store.table("allotment_offers")
        public_offers = public_offers.loc[
            public_offers["product_id"].isin({line.product_id for line in ordered})
            & (public_offers["travel_week"] >= pd.Timestamp(self._start))
            & (public_offers["travel_week"] <= pd.Timestamp(self._end))
        ]
        self._offers = {
            offer.offer_id: offer
            for offer in _offers(public_offers)
            if (offer.product_id, offer.travel_week) in self._keys
        }
        self._offer_index: dict[tuple[str, date], tuple[str, ...]] = {}
        self._index_offers()
        public_bookings = _unit_map(store.table("bookings"))
        public_cancels = _unit_map(store.table("cancellations"))
        quotes = (
            store.table("rate_quotes")
            .sort_values("quote_week")
            .drop_duplicates(["product_id", "stay_week"], keep="last")
        )
        rates = {
            (str(row.product_id), pd.Timestamp(row.stay_week).date()): float(row.market_rate)
            for row in quotes.itertuples(index=False)
        }
        states = []
        self._profiles = fit_pickup_profiles(
            store,
            max_lead=max(
                1, (self._end - first).days // 7 + 1, store.config.dynamics.max_lead_weeks
            ),
        )
        for line in ordered:
            offer = self._offers.get(line.offer_id)
            if offer is None or (offer.product_id, offer.travel_week) != (
                line.product_id,
                line.travel_week,
            ):
                raise ValueError(f"Plan offer {line.offer_id!r} is missing from public offers")
            if not np.isclose(offer.unit_cost, line.unit_cost):
                raise ValueError(f"Plan cost differs from offer {line.offer_id!r}")
            if line.quantity > offer.remaining:
                raise ValueError(f"Plan exceeds offer {line.offer_id!r} availability")
            self._offers[offer.offer_id] = replace(offer, remaining=offer.remaining - line.quantity)
            key = (line.product_id, line.travel_week)
            states.append(
                LineState(
                    line,
                    (_lot(offer, line.quantity, line.salvage_value),),
                    line.selling_price,
                    max(0, public_bookings.get(key, 0) - public_cancels.get(key, 0)),
                    rates.get(key, line.selling_price),
                    initial_on_books=max(
                        0, public_bookings.get(key, 0) - public_cancels.get(key, 0)
                    ),
                    forecast_total=self._profiles[line.product_id].forecast_total(
                        (line.travel_week - week_start(store.config.as_of).date()).days // 7,
                        max(0, public_bookings.get(key, 0) - public_cancels.get(key, 0)),
                        line.demand_p50,
                        line.demand_p90,
                    ),
                    sales_retention=self._profiles[line.product_id].retention_at(
                        (line.travel_week - week_start(store.config.as_of).date()).days // 7
                    ),
                )
            )
        self._lines = tuple(states)
        self._static = self._lines
        self._forecast_cache: dict[str, tuple[LineState, date, float]] = {}
        self._responses = fit_price_responses(store)
        self._alerts: tuple[SimAlert, ...] = ()
        self._events: tuple[SimEvent, ...] = ()
        identity = json.dumps(
            {
                "dataset": self._dataset,
                "request": request.to_dict(),
                "plan": [state.to_dict()["plan"] for state in states],
            },
            sort_keys=True,
        )
        self._id = "sim-" + hashlib.sha256(identity.encode()).hexdigest()[:24]
        self._market = MarketReveal(store)

    @property
    def line_states(self) -> tuple[LineState, ...]:
        """Return immutable purchase ledgers, including units retained after final salvage."""
        return self._lines

    @property
    def alerts(self) -> tuple[SimAlert, ...]:
        """Return deterministic alerts including prior-week accepted/dismissed history."""
        return self._alerts

    @property
    def events(self) -> tuple[SimEvent, ...]:
        """Return weekly audit events in deterministic creation order."""
        return self._events

    def _profile(self, state: LineState) -> PickupProfile:
        return self._profiles[state.plan.product_id]

    def _response(self, state: LineState) -> PriceResponse:
        return replace(
            self._responses[(state.plan.destination_id, state.plan.kind)],
            market_rate=state.market_rate,
        )

    def _remaining(self, state: LineState, price: float | None = None) -> float:
        if state.settled:
            return 0.0
        cached = self._forecast_cache.get(state.plan.line_id)
        if (
            price is None
            and cached is not None
            and cached[0] is state
            and cached[1] == self._current
        ):
            return cached[2]
        reference_week = self._current if self._has_advanced else self._revealed
        lead = max(0, (state.plan.travel_week - reference_week).days // 7)
        profile = self._profile(state)
        response = self._response(state)
        ratio = response.conversion(price or state.price) / max(
            response.conversion(state.plan.selling_price), 1e-12
        )
        remaining = profile.remaining(lead, state.forecast_total, state.market_on_books) * ratio
        if price is None:
            self._forecast_cache[state.plan.line_id] = (state, self._current, remaining)
        return remaining

    def _surplus(self, state: LineState) -> float:
        return max(0.0, state.unsold - self._inventory_needed(state))

    def _retention(self, state: LineState) -> float:
        return state.sales_retention

    def _inventory_needed(self, state: LineState) -> float:
        retention = self._retention(state)
        return self._remaining(state) / retention if retention > 0 else 0.0

    def kpis(self) -> SimKpis:
        """Return cash profit after all purchase costs, projected unsold units and net sales."""
        sold = sum(state.sold for state in self._lines)
        bought = sum(lot.bought for state in self._lines for lot in state.lots)
        return SimKpis(
            sum(state.receipts for state in self._lines),
            sum(state.profit for state in self._lines),
            sum(state.profit for state in self._static),
            sold,
            sum(self._surplus(state) for state in self._lines),
            sold / bought if bought else 0.0,
        )

    def summary(self) -> SimSession:
        """Return only the frozen session transport fields, without persistence internals."""
        return SimSession(
            self._id,
            self._request.plan_id,
            self._current,
            self._start,
            self._end,
            "finished" if self._has_advanced and self._current >= self._end else "running",
            self.kpis(),
            len(self._lines),
        )

    def pickup(self, line_id: str) -> PickupSeries:
        """Return only revealed pickup points for the specified saved-plan line."""
        return PickupSeries(self._line(line_id).points)

    def _line(self, line_id: str) -> LineState:
        return next((state for state in self._lines if state.plan.line_id == line_id), None) or (
            self._missing_line(line_id)
        )

    @staticmethod
    def _missing_line(line_id: str) -> LineState:
        raise KeyError(f"Unknown plan line {line_id!r}")

    def _emit(
        self,
        state: LineState,
        kind: Literal[
            "booking", "cancellation", "alert", "action", "release", "resale", "markdown"
        ],
        units: int | None,
        amount: float | None,
        message: str,
    ) -> None:
        self._events += (
            SimEvent(self._current, kind, state.plan.product_id, units, amount, message),
        )

    def _trade(self, state: LineState, units: int, *, cancel: bool) -> tuple[LineState, int, float]:
        remaining, cash, lots = units, 0.0, []
        for lot in state.lots:
            count = min(remaining, lot.sold if cancel else lot.unsold)
            amount = count * (lot.booked_revenue / lot.sold if cancel and lot.sold else state.price)
            cash += -amount if cancel else amount
            lots.append(
                replace(
                    lot,
                    unsold=lot.unsold + (count if cancel else -count),
                    sold=lot.sold + (-count if cancel else count),
                    booked_revenue=max(0.0, lot.booked_revenue + (-amount if cancel else amount)),
                )
            )
            remaining -= count
        return (
            replace(state, lots=tuple(lots), receipts=state.receipts + cash),
            units - remaining,
            cash,
        )

    def _step_line(
        self,
        state: LineState,
        bookings: Mapping[tuple[str, date], int],
        cancels: Mapping[tuple[str, date], int],
        rates: Mapping[tuple[str, date], float],
        *,
        trade: bool,
        audit: bool,
    ) -> LineState:
        if state.plan.travel_week < self._current:
            return state
        key = (state.plan.product_id, state.plan.travel_week)
        units = bookings.get(key, 0)
        cancelled = cancels.get(key, 0)
        lead = (state.plan.travel_week - self._current).days // 7
        state = replace(
            state,
            market_on_books=max(0, state.market_on_books + units - cancelled),
            market_rate=rates.get(key, state.market_rate),
            sales_retention=self._profile(state).retention_at(lead),
        )
        if not trade:
            return state
        response = self._response(state)
        adjusted = (
            units
            * response.conversion(state.price)
            / max(response.conversion(state.plan.selling_price), 1e-12)
        )
        digest = hashlib.sha256(f"{state.plan.line_id}:{self._current}".encode()).digest()
        rng = np.random.default_rng([self._request.seed, int.from_bytes(digest[:8], "little")])
        demand = max(0, floor(adjusted + float(rng.random())))
        state, accepted, cash = self._trade(state, min(demand, state.unsold), cancel=False)
        if audit and accepted:
            self._emit(
                state, "booking", accepted, cash, "Inventory booked at current selling price"
            )
        # Market cancellations include customers served before this inventory existed.
        # Attribute them without replacement across the outstanding market bookings.
        pool = max(state.sold, state.market_on_books + cancelled)
        own_cancelled = (
            int(rng.hypergeometric(state.sold, pool - state.sold, min(cancelled, pool)))
            if cancelled and state.sold
            else 0
        )
        state, returned, refund = self._trade(state, own_cancelled, cancel=True)
        if audit and returned:
            self._emit(
                state,
                "cancellation",
                returned,
                refund,
                "Cancelled bookings refunded; units returned",
            )
        point = pickup_point(
            self._profile(state), lead, state.forecast_total, state.market_on_books
        )
        state = replace(state, points=(*state.points, point))
        if lead == 0 and not state.settled:
            recovery = sum(lot.unsold * lot.salvage_value for lot in state.lots)
            state = replace(state, receipts=state.receipts + recovery, settled=True)
            if audit and state.unsold:
                self._emit(
                    state,
                    "markdown",
                    state.unsold,
                    recovery,
                    "Final unsold inventory recovered at salvage",
                )
        return state

    def _reveal(self, week: date, *, trade: bool) -> None:
        self._current = week
        frames = self._market.reveal(week)
        self._offers.update(
            {
                offer.offer_id: offer
                for offer in _offers(frames["allotment_offers"])
                if (offer.product_id, offer.travel_week) in self._keys
            }
        )
        self._index_offers()
        bookings = _unit_map(frames["bookings"])
        cancels = _unit_map(frames["cancellations"])
        rates = {
            (str(row.product_id), pd.Timestamp(row.stay_week).date()): float(row.market_rate)
            for row in frames["rate_quotes"].itertuples(index=False)
        }
        self._lines = tuple(
            self._step_line(s, bookings, cancels, rates, trade=trade, audit=trade)
            for s in self._lines
        )
        self._static = tuple(
            self._step_line(s, bookings, cancels, rates, trade=trade, audit=False)
            for s in self._static
        )
        self._revealed = week

    def advance(self, request: AdvanceRequest = DEFAULT_ADVANCE) -> SimSession:
        """Reveal one to eight weeks, stopping at the final travel week without peeking.

        With a later explicit start, intervening market facts update on-books and
        visible offers but do not trade inventory or generate pickup points.
        Advancing a finished clock is idempotent.
        """
        for _ in range(request.weeks):
            if self.summary().status == "finished":
                break
            target = self._current + WEEK if self._has_advanced else self._start
            self._alerts = tuple(
                replace(a, status="dismissed") if a.status == "open" else a for a in self._alerts
            )
            while self._revealed + WEEK < target:
                self._reveal(self._revealed + WEEK, trade=False)
            self._reveal(target, trade=True)
            self._has_advanced = True
            self._make_alerts()
        return self.summary()

    def _index_offers(self) -> None:
        index: dict[tuple[str, date], list[str]] = {}
        for offer in self._offers.values():
            index.setdefault((offer.product_id, offer.travel_week), []).append(offer.offer_id)
        self._offer_index = {key: tuple(ids) for key, ids in index.items()}

    def _current_offer(self, state: LineState) -> VisibleOffer | None:
        candidates = [
            offer
            for offer in (
                self._offers[offer_id]
                for offer_id in self._offer_index.get(
                    (state.plan.product_id, state.plan.travel_week), ()
                )
            )
            if offer.offer_week <= self._current <= offer.offer_week + WEEK
            and self._current < offer.travel_week
            and offer.remaining >= max(offer.lot_size, offer.min_units)
        ]
        return max(candidates, key=lambda o: (o.offer_week, o.offer_id), default=None)

    def _expected(self, state: LineState) -> float:
        remaining = self._remaining(state)
        retention = self._retention(state)
        value = state.profit
        for lot in state.lots:
            sales = min(lot.unsold * retention, remaining)
            value += sales * state.price + (lot.unsold - sales) * lot.salvage_value
            remaining -= sales
            if state.settled:
                value -= lot.unsold * lot.salvage_value
        return value

    def _perform(
        self, state: LineState, action: SimActionKind, params: Mapping[str, object]
    ) -> tuple[LineState, VisibleOffer | None, int, float]:
        allowed = {
            SimActionKind.REPRICE: {"price_multiplier"},
            SimActionKind.RELEASE: {"units"},
            SimActionKind.RESELL: {"units", "discount"},
            SimActionKind.TOP_UP: {"units"},
            SimActionKind.HOLD: set(),
        }
        if set(params) - allowed[action]:
            raise ValueError(
                f"Unsupported parameters for {action}: {sorted(set(params) - allowed[action])}"
            )
        if action == SimActionKind.HOLD:
            return state, None, 0, 0.0
        if self._current > state.plan.travel_week:
            raise ValueError("The line travel week has passed")
        if action == SimActionKind.REPRICE:
            if state.settled:
                raise ValueError("Cannot reprice a settled travel week")
            multiplier = self._number(params, "price_multiplier", 0.95)
            finite(multiplier, "price_multiplier", MIN_PRICE_MULTIPLIER, MAX_PRICE_MULTIPLIER)
            price = state.price * multiplier
            finite(
                price / state.plan.selling_price,
                "cumulative price multiplier",
                MIN_PRICE_MULTIPLIER,
                MAX_PRICE_MULTIPLIER,
            )
            return replace(state, price=price), None, 0, 0.0
        default_units = max(0, floor(self._surplus(state)))
        offer = self._current_offer(state) if action == SimActionKind.TOP_UP else None
        if action == SimActionKind.TOP_UP:
            if offer is None:
                raise ValueError("No current revealed offer with remaining availability")
            shortage = max(0.0, self._inventory_needed(state) - state.unsold)
            default_units = (
                min(
                    max(offer.min_units, ceil(shortage / offer.lot_size) * offer.lot_size),
                    offer.remaining // offer.lot_size * offer.lot_size,
                )
                if shortage
                else 0
            )
        units = self._units(params, default_units)
        if units <= 0:
            raise ValueError("Action requires positive units; no projected surplus or shortage")
        if action == SimActionKind.TOP_UP and offer is not None:
            if units > offer.remaining or units < offer.min_units or units % offer.lot_size:
                raise ValueError(
                    "Top-up units must meet lot/minimum bounds and remaining offer availability"
                )
            lot = _lot(offer, units, state.plan.salvage_value)
            return (
                replace(state, lots=(*state.lots, lot)),
                replace(offer, remaining=offer.remaining - units),
                units,
                -units * offer.unit_cost,
            )
        if units > state.unsold:
            raise ValueError("Action exceeds current unsold inventory")
        discount = self._number(params, "discount", 0.2)
        finite(discount, "discount", 0, 1)
        lots, remaining, cash = [], units, 0.0
        for lot in state.lots:
            eligible = action == SimActionKind.RESELL or self._current < lot.release_deadline
            count = min(remaining, lot.unsold) if eligible else 0
            amount = count * (
                state.price * (1 - discount)
                if action == SimActionKind.RESELL
                else lot.unit_cost * lot.refund_share
            )
            if state.settled:
                amount -= count * lot.salvage_value
            cash += amount
            lots.append(
                replace(
                    lot,
                    unsold=lot.unsold - count,
                    released=lot.released + (count if action == SimActionKind.RELEASE else 0),
                    resold=lot.resold + (count if action == SimActionKind.RESELL else 0),
                )
            )
            remaining -= count
        if remaining:
            raise ValueError("Insufficient inventory before the release deadline")
        return replace(state, lots=tuple(lots), receipts=state.receipts + cash), None, units, cash

    @staticmethod
    def _number(params: Mapping[str, object], key: str, default: float) -> float:
        value = params.get(key, default)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{key} must be numeric")
        return float(value)

    @staticmethod
    def _units(params: Mapping[str, object], default: int) -> int:
        value = params.get("units", default)
        if type(value) is not int:
            raise ValueError("units must be a positive integer")
        return value

    def _parameters(self, alert: SimAlert) -> dict[str, object]:
        return (
            {"price_multiplier": 1.05 if alert.kind == "pickup_surge" else 0.95}
            if alert.recommended_action == SimActionKind.REPRICE
            else {}
        )

    def _alert_state(self, alert: SimAlert) -> LineState:
        return next(
            s
            for s in self._lines
            if (s.plan.product_id, s.plan.travel_week) == (alert.product_id, alert.travel_week)
        )

    def recommendation(self, alert_id: str) -> SimActionRequest:
        """Return executable default parameters for one currently recommended action."""
        alert = next((a for a in self._alerts if a.alert_id == alert_id), None)
        if alert is None:
            raise KeyError(f"Unknown alert {alert_id!r}")
        if alert.status != "open" or alert.week != self._current:
            raise ValueError("Recommendation requires an open current-week alert")
        return SimActionRequest(alert_id, alert.recommended_action, self._parameters(alert))

    def _make_alerts(self) -> None:
        for state in self._lines:
            if state.plan.travel_week < self._current or not state.points:
                continue
            point = state.points[-1]
            signals: list[
                tuple[
                    Literal["pickup_lag", "pickup_surge", "release_deadline", "unsold_stock"],
                    Literal["info", "warning", "critical"],
                    SimActionKind,
                ]
            ] = []
            if point.lead >= 2 and point.bookings_on_hand < point.expected_p25:
                signals.append(("pickup_lag", "warning", SimActionKind.REPRICE))
            if point.bookings_on_hand > point.expected_p75:
                topup = (
                    self._current_offer(state) is not None
                    and self._inventory_needed(state) > state.unsold
                )
                action = SimActionKind.TOP_UP if topup else SimActionKind.REPRICE
                signals.append(
                    ("pickup_surge", "info", action if not state.settled else SimActionKind.HOLD)
                )
            if self._surplus(state) > 0:
                if any(
                    lot.unsold and self._current < lot.release_deadline <= self._current + WEEK
                    for lot in state.lots
                ):
                    signals.append(("release_deadline", "warning", SimActionKind.RELEASE))
                if point.lead <= 1:
                    signals.append(("unsold_stock", "critical", SimActionKind.RESELL))
            for kind, severity, action in signals:
                identity = f"{self._id}:{self._current}:{state.plan.line_id}:{kind}"
                alert = SimAlert(
                    "alert-" + hashlib.sha256(identity.encode()).hexdigest()[:24],
                    self._current,
                    kind,
                    state.plan.product_id,
                    state.plan.product_name,
                    state.plan.travel_week,
                    severity,
                    f"{kind.replace('_', ' ')}: market on books {point.bookings_on_hand}; projected unsold {self._surplus(state):.1f} units",
                    action,
                    0.0,
                )
                try:
                    candidate, _, _, _ = self._perform(state, action, self._parameters(alert))
                    impact = self._expected(candidate) - self._expected(state)
                except ValueError as exc:
                    logger.warning("Recommendation unavailable for %s: %s", state.plan.line_id, exc)
                    alert = replace(
                        alert,
                        recommended_action=SimActionKind.HOLD,
                        message=f"{alert.message}; hold: {exc}",
                    )
                    impact = 0.0
                alert = replace(alert, expected_impact=impact)
                self._alerts += (alert,)
                self._emit(state, "alert", None, impact, alert.message)

    def apply(self, request: SimActionRequest) -> SimActionResult:
        """Apply an open current-week alert action atomically; invalid actions leave state intact.

        Repricing is bounded both per action and against the original plan price.
        Release is strictly before each lot's deadline; resale discount is [0,1].
        Top-ups require whole lots from a currently revealed, unexpired offer.
        """
        alert = next((a for a in self._alerts if a.alert_id == request.alert_id), None)
        message, impact, applied = "Unknown alert", 0.0, False
        if alert is not None:
            state = self._alert_state(alert)
            message = "Alert is closed or belongs to a previous week"
            if alert.status == "open" and alert.week == self._current:
                try:
                    params = (
                        self._parameters(alert)
                        if request.action == alert.recommended_action
                        else {}
                    )
                    params.update(request.parameters or {})
                    updated, offer, units, cash = self._perform(state, request.action, params)
                    impact = self._expected(updated) - self._expected(state)
                except ValueError as exc:
                    message = str(exc)
                else:
                    self._lines = tuple(
                        updated if s.plan.line_id == state.plan.line_id else s for s in self._lines
                    )
                    if offer is not None:
                        self._offers[offer.offer_id] = offer
                    status: Literal["accepted", "dismissed"] = (
                        "dismissed" if request.action == SimActionKind.HOLD else "accepted"
                    )
                    self._alerts = tuple(
                        replace(a, status=status) if a.alert_id == alert.alert_id else a
                        for a in self._alerts
                    )
                    event_kinds: dict[
                        SimActionKind, Literal["action", "release", "resale", "markdown"]
                    ] = {
                        SimActionKind.RELEASE: "release",
                        SimActionKind.RESELL: "resale",
                        SimActionKind.REPRICE: "markdown",
                    }
                    kind = event_kinds.get(request.action, "action")
                    message, applied = f"Applied {request.action}", True
                    self._emit(updated, kind, units, cash, message)
        return SimActionResult(
            request.alert_id, request.action, applied, impact, message, self.kpis()
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize all revealed state, fitted public models and ledgers; omit hidden futures."""
        return {
            "version": 1,
            "dataset": self._dataset,
            "request": self._request.to_dict(),
            "session_id": self._id,
            "start_week": self._start.isoformat(),
            "end_week": self._end.isoformat(),
            "current_week": self._current.isoformat(),
            "revealed_week": self._revealed.isoformat(),
            "has_advanced": self._has_advanced,
            "lines": [s.to_dict() for s in self._lines],
            "static": [s.to_dict() for s in self._static],
            "offers": [o.to_dict() for o in self._offers.values()],
            "profiles": [
                {"product_id": k, "value": v.to_dict()} for k, v in self._profiles.items()
            ],
            "responses": [
                {
                    "destination": k[0],
                    "kind": k[1],
                    "value": {
                        "a": v.a,
                        "b": v.b,
                        "market_rate": v.market_rate,
                        "sample_size": v.sample_size,
                    },
                }
                for k, v in self._responses.items()
            ],
            "alerts": [a.to_dict() for a in self._alerts],
            "events": [e.to_dict() for e in self._events],
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any], store: DatasetStore) -> Self:
        """Resume JSON state against its original public dataset without refitting or peeking."""
        if value["version"] != 1 or value["dataset"] != store.path.name or store.allow_hidden:
            raise ValueError("State requires version 1 and the original public dataset")
        self = cls.__new__(cls)
        self._dataset, self._id = value["dataset"], value["session_id"]
        self._request = SimSessionRequest.from_dict(value["request"])
        self._start, self._end, self._current, self._revealed = (
            date.fromisoformat(value[key])
            for key in ("start_week", "end_week", "current_week", "revealed_week")
        )
        self._has_advanced = value["has_advanced"]
        self._lines = tuple(LineState.from_dict(s) for s in value["lines"])
        self._static = tuple(LineState.from_dict(s) for s in value["static"])
        self._forecast_cache = {}
        self._offers = {o.offer_id: o for o in (VisibleOffer.from_dict(o) for o in value["offers"])}
        self._keys = {(s.plan.product_id, s.plan.travel_week) for s in self._lines}
        self._index_offers()
        self._profiles = {
            p["product_id"]: PickupProfile.from_dict(p["value"]) for p in value["profiles"]
        }
        self._responses = {
            (p["destination"], p["kind"]): PriceResponse(**p["value"]) for p in value["responses"]
        }
        self._alerts = tuple(SimAlert.from_dict(a) for a in value["alerts"])
        self._events = tuple(SimEvent.from_dict(e) for e in value["events"])
        self._market = MarketReveal(store)
        return self
