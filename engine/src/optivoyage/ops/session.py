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
from numpy.typing import NDArray
from scipy.optimize import minimize_scalar
from scipy.stats import binom

from optivoyage.data.store import DatasetStore
from optivoyage.domain.time import week_start
from optivoyage.ops.forecast import (
    PickupProfile,
    fit_pickup_profiles,
    fit_price_support,
    pickup_point,
)
from optivoyage.ops.ledger import inventory_ledger
from optivoyage.ops.market import RESALE_DEPTH_SHARE, RESALE_FILL_PROBABILITY, MarketReveal
from optivoyage.ops.models import (
    ActionDeltas,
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
from optivoyage.optimize.distributions import WEIGHTS, QuantileDistributions
from optivoyage.pipeline.planning import PlanLine
from optivoyage.pricing.response import (
    DEFAULT_PRICE_EXTRAPOLATION,
    PriceExtrapolation,
    PriceResponse,
    fit_price_responses,
)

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
        self,
        store: DatasetStore,
        plan: Sequence[PlanLine],
        request: SimSessionRequest,
        *,
        price_extrapolation: PriceExtrapolation = DEFAULT_PRICE_EXTRAPOLATION,
        plan_budget: float | None = None,
    ) -> None:
        if store.allow_hidden:
            raise ValueError("Operations requires a public DatasetStore")
        self._dataset = store.path.name
        self._request = request
        self._plan_budget = plan_budget
        self._revision = 0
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
        booking_frame = store.table("bookings")
        public_bookings = _unit_map(booking_frame)
        public_prices = {
            (str(row.product_id), pd.Timestamp(row.stay_week).date()): float(row.avg_price)
            for row in booking_frame.sort_values("booking_week").itertuples(index=False)
        }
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
        self._market_prices = {
            state.plan.line_id: public_prices.get(
                (state.plan.product_id, state.plan.travel_week), state.plan.selling_price
            )
            for state in states
        }
        self._resale_depth: dict[str, int] = {}
        self._resale_used: dict[str, int] = {}
        self._forecast_cache: dict[str, tuple[LineState, date, float]] = {}
        self._demand_cache: dict[str, tuple[date, int, QuantileDistributions]] = {}
        self._recommended_parameters: dict[str, dict[str, object]] = {}
        self._action_history: dict[str, list[tuple[date, str, float]]] = {}
        self._kpis_cache: (
            tuple[tuple[LineState, ...], tuple[LineState, ...], date, SimKpis] | None
        ) = None
        self._responses = fit_price_responses(store, extrapolation=price_extrapolation)
        self._price_support = fit_price_support(store)
        self._alerts: tuple[SimAlert, ...] = ()
        self._events: tuple[SimEvent, ...] = ()
        identity = json.dumps(
            {
                "dataset": self._dataset,
                "request": request.to_dict(),
                "plan": [state.to_dict()["plan"] for state in states],
                **(
                    {"price_extrapolation": price_extrapolation}
                    if price_extrapolation != "baseline"
                    else {}
                ),
            },
            sort_keys=True,
        )
        self._id = "sim-" + hashlib.sha256(identity.encode()).hexdigest()[:24]
        self._store = store
        self._market: MarketReveal | None = MarketReveal(store)

    def _execution_market(self) -> MarketReveal:
        """Restore private market access on the first execution step."""
        if self._market is None:
            market = MarketReveal(self._store)
            market.reveal(self._revealed)
            self._market = market
        return self._market

    @property
    def line_states(self) -> tuple[LineState, ...]:
        """Return immutable purchase ledgers, including units retained after final salvage."""
        return self._lines

    @property
    def alerts(self) -> tuple[SimAlert, ...]:
        """Return deterministic alerts including prior-week accepted/dismissed history."""
        return self._alerts

    def prioritized_alerts(self) -> tuple[SimAlert, ...]:
        """List open alerts by descending priority, then closed alerts by newest week."""
        return tuple(
            sorted(
                self._alerts,
                key=lambda alert: (
                    alert.status != "open",
                    -(alert.priority or 0.0) if alert.status == "open" else 0.0,
                    -alert.week.toordinal(),
                    alert.alert_id,
                ),
            )
        )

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

    def _reference_price(self, state: LineState) -> float:
        return self._market_prices.get(state.plan.line_id, state.plan.selling_price)

    @staticmethod
    def _resale_price(state: LineState, discount: float) -> float:
        return min(state.price, state.market_rate) * (1 - discount)

    def _resale_available(self, state: LineState) -> int:
        if self._current >= state.plan.travel_week:
            return 0
        return max(
            0,
            self._resale_depth.get(state.plan.line_id, 0)
            - self._resale_used.get(state.plan.line_id, 0),
        )

    def _supported_price(self, state: LineState) -> bool:
        lower, upper = self._price_support.get(
            (state.plan.destination_id, state.plan.kind), (0.0, 0.0)
        )
        return lower <= state.price / state.market_rate <= upper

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
        response = self._response(state)
        ratio = response.conversion(price or state.price) / max(
            response.conversion(self._reference_price(state)), 1e-12
        )
        remaining = float(self._distribution(state).quantiles[0, 3]) * ratio
        if price is None:
            self._forecast_cache[state.plan.line_id] = (state, self._current, remaining)
        return remaining

    def _distribution(self, state: LineState) -> QuantileDistributions:
        reference = self._current if self._has_advanced else self._revealed
        cached = self._demand_cache.get(state.plan.line_id)
        if cached is not None and cached[:2] == (reference, state.market_on_books):
            return cached[2]
        lead = max(0, (state.plan.travel_week - reference).days // 7)
        quantiles = self._profile(state).quantiles(
            lead, state.forecast_total, state.market_on_books
        )
        distribution = QuantileDistributions(quantiles)
        self._demand_cache[state.plan.line_id] = (
            reference,
            state.market_on_books,
            distribution,
        )
        return distribution

    def _profit_grid(self, state: LineState) -> NDArray[np.float64]:
        if state.settled:
            return np.full(401, state.profit)
        response = self._response(state)
        scale = response.conversion(state.price) / max(
            response.conversion(self._reference_price(state)), 1e-12
        )
        remaining = self._distribution(state).grid[0] * scale
        # Both demand and retained capacity are net of customer cancellations.
        # Refunds on bookings already held are common to the compared actions.
        value = np.full(401, state.profit)
        retention = self._retention(state)
        for lot in state.lots:
            sales = np.minimum(lot.unsold * retention, remaining)
            value += sales * state.price + (lot.unsold - sales) * lot.salvage_value
            value -= lot.booked_revenue * (1 - retention)
            remaining = np.maximum(0, remaining - sales)
        return value

    def _surplus(self, state: LineState) -> float:
        return max(0.0, state.unsold - self._inventory_needed(state))

    def _retention(self, state: LineState) -> float:
        return state.sales_retention

    def _inventory_needed(self, state: LineState) -> float:
        retention = self._retention(state)
        return self._remaining(state) / retention if retention > 0 else 0.0

    def kpis(self) -> SimKpis:
        """Return cash profit after all purchase costs, projected unsold units and net sales."""
        cached = self._kpis_cache
        if (
            cached is not None
            and cached[0] is self._lines
            and cached[1] is self._static
            and cached[2] == self._current
        ):
            return cached[3]
        sold = sum(state.sold for state in self._lines)
        bought = sum(lot.bought for state in self._lines for lot in state.lots)
        result = SimKpis(
            sum(state.receipts for state in self._lines),
            sum(state.profit for state in self._lines),
            sum(state.profit for state in self._static),
            sold,
            sum(self._surplus(state) for state in self._lines),
            sold / bought if bought else 0.0,
        )
        self._kpis_cache = (self._lines, self._static, self._current, result)
        return result

    @property
    def revision(self) -> int:
        """Return the number of applied actions and revealed simulation weeks."""
        return self._revision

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
            self._revision,
        )

    def pickup(self, line_id: str) -> PickupSeries:
        """Return only revealed pickup points for the specified saved-plan line."""
        return PickupSeries(self._line(line_id).points)

    def ledger(self) -> dict[str, object]:
        """Read revealed unit movements and INR cash flows for the session's committed lines."""
        return {
            "session_id": self._id,
            "plan_id": self._request.plan_id,
            "current_week": self._current,
            "revealed_week": self._revealed,
            "version": self._revision,
            **inventory_ledger(
                self._lines,
                self._events,
                (self._surplus(state) for state in self._lines),
                revealed_week=self._revealed,
                static_plan_profit=sum(state.profit for state in self._static),
            ),
        }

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
        *,
        salvaged_units: int | None = None,
        action: SimActionKind | None = None,
    ) -> None:
        self._events += (
            SimEvent(
                self._current,
                kind,
                state.plan.product_id,
                units,
                amount,
                message,
                state.plan.travel_week,
                salvaged_units,
                action,
            ),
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
        digest = hashlib.sha256(f"{state.plan.line_id}:{self._current}".encode()).digest()
        rng = np.random.default_rng([self._request.seed, int.from_bytes(digest[:8], "little")])
        demand = self._execution_market().booking_units(
            self._current,
            state.plan.product_id,
            state.plan.travel_week,
            state.price,
            float(rng.random()),
        )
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
                    salvaged_units=sum(lot.unsold for lot in state.lots if lot.salvage_value > 0),
                )
        return state

    def _reveal(self, week: date, *, trade: bool) -> None:
        self._current = week
        frames = self._execution_market().reveal(week)
        self._offers.update(
            {
                offer.offer_id: offer
                for offer in _offers(frames["allotment_offers"])
                if (offer.product_id, offer.travel_week) in self._keys
            }
        )
        self._index_offers()
        bookings = _unit_map(frames["bookings"])
        prices = {
            (str(row.product_id), pd.Timestamp(row.stay_week).date()): float(row.avg_price)
            for row in frames["bookings"].itertuples(index=False)
        }
        self._resale_used = {}
        self._resale_depth = {
            state.plan.line_id: floor(
                bookings.get((state.plan.product_id, state.plan.travel_week), 0)
                * RESALE_DEPTH_SHARE
            )
            for state in self._lines
        }
        for state in self._lines:
            key = (state.plan.product_id, state.plan.travel_week)
            if key in prices:
                self._market_prices[state.plan.line_id] = prices[key]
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
        if request.expected_version is not None and request.expected_version != self._revision:
            raise ValueError("expected_version is stale")
        if self.summary().status == "finished":
            return self.summary()
        for _ in range(request.weeks):
            if self.summary().status == "finished":
                break
            target = self._current + WEEK if self._has_advanced else self._start
            while self._revealed + WEEK < target:
                self._reveal(self._revealed + WEEK, trade=False)
            self._reveal(target, trade=True)
            self._has_advanced = True
            self._make_alerts()
            self._alerts = tuple(
                replace(a, status="dismissed") if a.status == "open" and a.week < target else a
                for a in self._alerts
            )
            self._revision += 1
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
        return float(self._profit_grid(state) @ WEIGHTS)

    def _spent(self) -> float:
        return sum(lot.bought * lot.unit_cost for state in self._lines for lot in state.lots)

    def _perform(
        self,
        state: LineState,
        action: SimActionKind,
        params: Mapping[str, object],
        *,
        fills: int | None = None,
        allow_budget_overrun: bool = False,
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
            if (
                self._plan_budget is not None
                and not allow_budget_overrun
                and self._spent() + units * offer.unit_cost > self._plan_budget + 1e-6
            ):
                raise ValueError(
                    "Top-up exceeds plan budget; set allow_budget_overrun to permit it"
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
        if action == SimActionKind.RESELL:
            if self._current >= state.plan.travel_week:
                raise ValueError("Resale is only available before travel")
            if units > self._resale_available(state):
                raise ValueError("Resale order exceeds remaining line-week market depth")
            if fills is not None:
                if not 0 <= fills <= units:
                    raise ValueError("Resale fills must lie within the requested units")
                units = fills
        lots, remaining, cash = [], units, 0.0
        for lot in state.lots:
            eligible = action == SimActionKind.RESELL or self._current < lot.release_deadline
            count = min(remaining, lot.unsold) if eligible else 0
            amount = count * (
                self._resale_price(state, discount)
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
        try:
            return float(value)
        except OverflowError as exc:
            raise ValueError(f"{key} must be finite") from exc

    @staticmethod
    def _units(params: Mapping[str, object], default: int) -> int:
        value = params.get("units", default)
        if type(value) is not int:
            raise ValueError("units must be a positive integer")
        return value

    def _parameters(self, alert: SimAlert) -> dict[str, object]:
        return dict(self._recommended_parameters.get(alert.alert_id, {}))

    def _safe_surplus(self, state: LineState) -> int:
        if state.settled:
            return state.unsold
        response = self._response(state)
        scale = response.conversion(state.price) / max(
            response.conversion(self._reference_price(state)), 1e-12
        )
        # Do not dispose of stock based on extrapolated price suppression.
        demand = float(self._distribution(state).ppf(0.9)[0]) * max(1.0, scale)
        retention = self._retention(state)
        if retention <= 0:
            return 0
        needed = demand / retention
        return max(0, floor(state.unsold - needed))

    def _price_values(self, state: LineState, prices: NDArray[np.float64]) -> NDArray[np.float64]:
        response = self._response(state)
        scales = np.array([response.conversion(float(price)) for price in prices]) / max(
            response.conversion(self._reference_price(state)), 1e-12
        )
        remaining = scales[:, None] * self._distribution(state).grid[0]
        value = np.full_like(remaining, state.profit)
        retention = self._retention(state)
        for lot in state.lots:
            sales = np.minimum(lot.unsold * retention, remaining)
            value += sales * prices[:, None] + (lot.unsold - sales) * lot.salvage_value
            value -= lot.booked_revenue * (1 - retention)
            remaining = np.maximum(0, remaining - sales)
        return np.asarray(value @ WEIGHTS, dtype=np.float64)

    def _optimal_price(self, state: LineState, lower: float, upper: float) -> float:
        response = self._response(state)
        demand = self._distribution(state).grid[0] / max(
            response.conversion(self._reference_price(state)), 1e-12
        )
        retention = self._retention(state)
        constant = state.profit - sum(lot.booked_revenue for lot in state.lots) * (1 - retention)

        def value(price: float) -> float:
            remaining = demand * response.conversion(price)
            profit = constant
            for lot in state.lots:
                sales = np.minimum(lot.unsold * retention, remaining)
                mean = float(sales @ WEIGHTS)
                profit += mean * price + (lot.unsold - mean) * lot.salvage_value
                remaining = np.maximum(0, remaining - sales)
            return profit

        prices = np.linspace(lower, upper, 31)
        values = self._price_values(state, prices)
        best = int(np.argmax(values))
        price = float(prices[best])
        tolerance = state.price * 1e-6
        # At a binding bound, check the inward slope before refining. This
        # avoids searching an interval whose maximum is already its endpoint.
        inward = lower + tolerance if best == 0 else upper - tolerance
        bound_optimum = best in (0, 30) and value(inward) <= values[best]
        if not bound_optimum:
            refined = minimize_scalar(
                lambda candidate: -value(float(candidate)),
                bounds=(float(prices[max(0, best - 1)]), float(prices[min(30, best + 1)])),
                method="bounded",
                options={"xatol": tolerance},
            )
            if refined.success and -refined.fun > values[best]:
                price = float(refined.x)
            elif not refined.success:
                logger.warning(
                    "Price refinement failed for %s; using grid optimum", state.plan.line_id
                )
        return min(max(price, lower * (1 + 1e-12)), upper * (1 - 1e-12))

    def _disposal_size(self, state: LineState, action: SimActionKind, limit: int) -> int:
        # FIFO cash and retained sales are piecewise linear in units removed.
        # Integer optima occur beside demand/capacity or lot-boundary knots.
        retention = self._retention(state)
        response = self._response(state)
        demand = (
            self._distribution(state).grid[0]
            * response.conversion(state.price)
            / max(response.conversion(self._reference_price(state)), 1e-12)
        )
        knots = [np.array([0.0, float(limit)])]
        prefix, eligible = 0, 0
        for lot in state.lots:
            prefix += lot.unsold
            if action == SimActionKind.RESELL or self._current < lot.release_deadline:
                eligible += lot.unsold
            knots.append(np.array([float(eligible)]))
            if retention > 0 and not state.settled:
                knots.append(np.clip(prefix - demand / retention, 0, eligible))
        raw = np.concatenate(knots)
        sizes = np.unique(np.clip(np.concatenate((np.floor(raw), np.ceil(raw))), 0, limit))
        grids = self._disposal_grids(state, action, sizes)
        if action == SimActionKind.RESELL:
            # Orders are sized before stochastic fills are known.
            sizes = np.arange(limit + 1, dtype=np.float64)
            grids = self._disposal_grids(state, action, sizes)
            probabilities = binom.pmf(sizes[None, :], sizes[:, None], RESALE_FILL_PROBABILITY)
            values = probabilities @ (grids @ WEIGHTS)
        else:
            values = grids @ WEIGHTS
        return int(sizes[int(np.argmax(values))])

    def _disposal_grids(
        self,
        state: LineState,
        action: SimActionKind,
        sizes: NDArray[np.float64],
        discount: float = 0.2,
    ) -> NDArray[np.float64]:
        retention = self._retention(state)
        response = self._response(state)
        demand = (
            self._distribution(state).grid[0]
            * response.conversion(state.price)
            / max(response.conversion(self._reference_price(state)), 1e-12)
        )
        cash = np.zeros(len(sizes))
        remaining = np.broadcast_to(demand, (len(sizes), len(demand))).copy()
        value = np.full_like(remaining, state.profit)
        removed = np.zeros(len(sizes))
        for lot in state.lots:
            eligible_lot = action == SimActionKind.RESELL or self._current < lot.release_deadline
            take = np.minimum(sizes - removed, lot.unsold) if eligible_lot else np.zeros(len(sizes))
            removed += take
            receipt = (
                self._resale_price(state, discount)
                if action == SimActionKind.RESELL
                else lot.unit_cost * lot.refund_share
            )
            cash += take * (receipt - (lot.salvage_value if state.settled else 0))
            if not state.settled:
                stock = (lot.unsold - take)[:, None]
                sales = np.minimum(stock * retention, remaining)
                value += sales * state.price + (stock - sales) * lot.salvage_value
                value -= lot.booked_revenue * (1 - retention)
                remaining = np.maximum(0, remaining - sales)
        return np.asarray(value + cash[:, None], dtype=np.float64)

    def _action_grid(
        self,
        state: LineState,
        action: SimActionKind,
        params: Mapping[str, object],
        *,
        allow_budget_overrun: bool = False,
    ) -> NDArray[np.float64]:
        if action == SimActionKind.RESELL:
            # Validate the requested order without observing its eventual fill.
            self._perform(state, action, params)
            units = self._units(params, max(0, floor(self._surplus(state))))
            discount = self._number(params, "discount", 0.2)
            fills = np.arange(units + 1, dtype=np.float64)
            probabilities = binom.pmf(fills, units, RESALE_FILL_PROBABILITY)
            return np.asarray(
                probabilities @ self._disposal_grids(state, action, fills, discount),
                dtype=np.float64,
            )
        updated, _, _, _ = self._perform(
            state, action, params, allow_budget_overrun=allow_budget_overrun
        )
        return self._profit_grid(updated)

    def _choose_action(self, state: LineState) -> tuple[SimActionKind, dict[str, object], float]:
        """Compare incremental INR profit on the same observed demand scenarios.

        A 90% service reserve protects future sales. Positive mean improvement
        must cover the mean loss in the worst demand decile, plus one rupee.
        These risk tolerances are fixed before evaluating forward replays.
        """
        hold: tuple[SimActionKind, dict[str, object], float] = (SimActionKind.HOLD, {}, 0.0)
        history = self._action_history.get(state.plan.line_id, [])
        if not state.settled and history and self._current - history[-1][0] < 2 * WEEK:
            return hold
        baseline = self._profit_grid(state)
        candidates: list[tuple[SimActionKind, dict[str, object]]] = []
        surplus = self._safe_surplus(state)
        topped_up = any(action == SimActionKind.TOP_UP for _, action, _ in history)
        if surplus and (state.settled or not topped_up):
            eligible = sum(lot.unsold for lot in state.lots if self._current < lot.release_deadline)
            imminent = any(
                lot.unsold and self._current < lot.release_deadline <= self._current + WEEK
                for lot in state.lots
            )
            if imminent and eligible:
                units = self._disposal_size(state, SimActionKind.RELEASE, min(surplus, eligible))
                if units:
                    candidates.append((SimActionKind.RELEASE, {"units": units}))
            if 0 < (state.plan.travel_week - self._current).days <= 7 and self._resale_available(
                state
            ):
                units = self._disposal_size(
                    state, SimActionKind.RESELL, min(surplus, self._resale_available(state))
                )
                if units:
                    candidates.append((SimActionKind.RESELL, {"units": units, "discount": 0.2}))
        if not state.settled and state.unsold and self._supported_price(state):
            support_low, support_high = self._price_support[
                (state.plan.destination_id, state.plan.kind)
            ]
            lower = max(
                state.market_rate * support_low,
                MIN_PRICE_MULTIPLIER * state.plan.selling_price,
                MIN_PRICE_MULTIPLIER * state.price,
            )
            upper = min(
                state.market_rate * support_high,
                MAX_PRICE_MULTIPLIER * state.plan.selling_price,
                MAX_PRICE_MULTIPLIER * state.price,
            )
            # A price decision lasts through travel; subsequent changes can only
            # continue its direction, even after the two-week observation pause.
            for _, action, direction in history:
                if action == SimActionKind.REPRICE:
                    if direction > 0:
                        lower = max(lower, state.price)
                    elif direction < 0:
                        upper = min(upper, state.price)
            if upper - lower > state.price * 1e-6:
                price = self._optimal_price(state, lower, upper)
                candidates.append(
                    (SimActionKind.REPRICE, {"price_multiplier": price / state.price})
                )
        # A disposal protects a surplus, so buying back that inventory before
        # travel would contradict the decision's service horizon.
        disposed = any(
            action in (SimActionKind.RELEASE, SimActionKind.RESELL) for _, action, _ in history
        )
        offer = self._current_offer(state)
        if (
            offer is not None
            and not state.settled
            and not disposed
            and self._supported_price(state)
        ):
            first = max(1, ceil(offer.min_units / offer.lot_size))
            last = offer.remaining // offer.lot_size
            if self._plan_budget is not None and offer.unit_cost > 0:
                lot_cost = offer.lot_size * offer.unit_cost
                last = min(last, floor((self._plan_budget - self._spent() + 1e-6) / lot_cost))
            response = self._response(state)
            scale = response.conversion(state.price) / max(
                response.conversion(self._reference_price(state)), 1e-12
            )
            retention = self._retention(state)
            residual = np.maximum(
                0, self._distribution(state).grid[0] * scale - state.unsold * retention
            )
            salvage = min(state.plan.salvage_value, 0.95 * offer.unit_cost)

            def gain(lots: int) -> float:
                units = lots * offer.lot_size
                sales = float(np.minimum(residual, units * retention) @ WEIGHTS)
                return sales * (state.price - salvage) + units * (salvage - offer.unit_cost)

            # Expected retained sales are concave in stock. Binary search the
            # last profitable marginal lot instead of buying to a demand median.
            lo, hi = first, last
            while lo < hi:
                middle = (lo + hi) // 2
                if gain(middle + 1) > gain(middle):
                    lo = middle + 1
                else:
                    hi = middle
            if first <= lo <= last and gain(lo) > 0:
                candidates.append((SimActionKind.TOP_UP, {"units": lo * offer.lot_size}))
        best_action, best_params, best_impact = hold
        for action, params in candidates:
            delta = self._action_grid(state, action, params) - baseline
            impact = float(delta @ WEIGHTS)
            downside = max(0.0, -float(np.mean(np.sort(delta)[:41])))
            if impact > downside + 1.0 and impact > best_impact:
                best_action, best_params, best_impact = action, params, impact
        return best_action, best_params, best_impact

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
            kind: Literal["pickup_lag", "pickup_surge", "release_deadline", "unsold_stock"]
            severity: Literal["info", "warning", "critical"] = "info"
            deadline = any(
                lot.unsold and self._current < lot.release_deadline <= self._current + WEEK
                for lot in state.lots
            )
            action, params, impact = self._choose_action(state)
            # Combine concurrent signals into one actionable line/week decision.
            if deadline and self._surplus(state) > 0:
                kind, severity = "release_deadline", "warning"
            elif point.lead <= 1 and state.unsold:
                kind, severity = "unsold_stock", "critical"
            elif point.bookings_on_hand > point.expected_p75:
                kind = "pickup_surge"
            elif point.lead >= 2 and point.bookings_on_hand < point.expected_p25:
                kind, severity = "pickup_lag", "warning"
            elif action != SimActionKind.HOLD:
                kind = "pickup_surge" if action == SimActionKind.TOP_UP else "pickup_lag"
            else:
                continue
            identity = f"{self._id}:{self._current}:{state.plan.line_id}"
            exposure = sum(lot.unsold * lot.unit_cost for lot in state.lots)
            weeks_to_travel = (state.plan.travel_week - self._current).days // 7
            alert = SimAlert(
                "alert-" + hashlib.sha256(identity.encode()).hexdigest()[:24],
                self._current,
                kind,
                state.plan.product_id,
                state.plan.product_name,
                state.plan.travel_week,
                severity,
                f"{kind.replace('_', ' ')}: market on books {point.bookings_on_hand}; "
                f"projected unsold {self._surplus(state):.1f} units; "
                f"{action} expected profit improvement INR {impact:.2f}",
                action,
                impact,
                exposure=exposure,
                weeks_to_travel=weeks_to_travel,
                priority=exposure / (1 + weeks_to_travel),
            )
            if any(a.alert_id == alert.alert_id for a in self._alerts):
                continue
            repeats = {
                a.alert_id: a
                for a in self._alerts
                if a.status == "open"
                and (a.product_id, a.travel_week, a.kind)
                == (alert.product_id, alert.travel_week, alert.kind)
            }
            if repeats:
                alert = replace(alert, repeats=sum(1 + a.repeats for a in repeats.values()))
                self._alerts = tuple(a for a in self._alerts if a.alert_id not in repeats)
                for old_id in repeats:
                    self._recommended_parameters.pop(old_id, None)
            self._recommended_parameters[alert.alert_id] = params
            self._alerts += (alert,)
            self._emit(state, "alert", None, impact, alert.message)

    @staticmethod
    def _action_deltas(
        state: LineState, updated: LineState, cash: float, impact: float
    ) -> ActionDeltas:
        return ActionDeltas(
            cash,
            sum(lot.bought * lot.unit_cost for lot in updated.lots[len(state.lots) :]),
            sum(lot.unsold * lot.unit_cost for lot in updated.lots)
            - sum(lot.unsold * lot.unit_cost for lot in state.lots),
            updated.unsold - state.unsold,
            impact,
        )

    def _preview_resale(
        self, state: LineState, params: Mapping[str, object], impact: float
    ) -> ActionDeltas:
        units = self._units(params, max(0, floor(self._surplus(state))))
        discount = self._number(params, "discount", 0.2)
        fills = np.arange(units + 1, dtype=np.float64)
        weights = binom.pmf(fills, units, RESALE_FILL_PROBABILITY)
        stock = np.asarray([lot.unsold for lot in state.lots])
        sold_by_lot = np.clip(fills[:, None] - (stock.cumsum() - stock), 0, stock)
        sold = weights @ sold_by_lot
        costs = np.asarray([lot.unit_cost for lot in state.lots])
        net_prices = self._resale_price(state, discount) - np.asarray(
            [lot.salvage_value if state.settled else 0 for lot in state.lots]
        )
        return ActionDeltas(
            float(sold @ net_prices), 0, -float(sold @ costs), -float(sold.sum()), impact
        )

    def apply(self, request: SimActionRequest) -> SimActionResult:
        """Apply an open current-week alert action atomically; invalid actions leave state intact.

        Repricing is bounded both per action and against the original plan price.
        Release is strictly before each lot's deadline; resale discount is [0,1].
        Top-ups require whole lots from a currently revealed, unexpired offer.
        """
        alert = next((a for a in self._alerts if a.alert_id == request.alert_id), None)
        message, impact, applied = "Unknown alert", 0.0, False
        deltas = ActionDeltas()
        policy: Literal["plan_budget", "allow_overrun"] = (
            "allow_overrun" if request.allow_budget_overrun else "plan_budget"
        )
        if request.expected_version is not None and request.expected_version != self._revision:
            message = "expected_version is stale"
        elif alert is not None:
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
                    estimate = self._action_grid(
                        state,
                        request.action,
                        params,
                        allow_budget_overrun=request.allow_budget_overrun,
                    )
                    impact = float((estimate - self._profit_grid(state)) @ WEIGHTS)
                    if request.dry_run:
                        if request.action == SimActionKind.RESELL:
                            deltas = self._preview_resale(state, params, impact)
                        else:
                            updated, _, _, cash = self._perform(
                                state,
                                request.action,
                                params,
                                allow_budget_overrun=request.allow_budget_overrun,
                            )
                            deltas = self._action_deltas(state, updated, cash, impact)
                        return SimActionResult(
                            request.alert_id,
                            request.action,
                            False,
                            impact,
                            "Previewed action",
                            self.kpis(),
                            deltas,
                            version=self._revision,
                            dry_run=True,
                            budget_policy=policy,
                        )
                    requested_resale = 0
                    fills = None
                    if request.action == SimActionKind.RESELL:
                        requested_resale = self._units(params, max(0, floor(self._surplus(state))))
                        fills = self._execution_market().resale_fill(
                            self._current,
                            state.plan.product_id,
                            state.plan.travel_week,
                            requested_resale,
                            self._request.seed,
                            self._resale_used.get(state.plan.line_id, 0),
                        )
                    updated, offer, units, cash = self._perform(
                        state,
                        request.action,
                        params,
                        fills=fills,
                        allow_budget_overrun=request.allow_budget_overrun,
                    )
                except ValueError as exc:
                    message = str(exc)
                else:
                    deltas = self._action_deltas(state, updated, cash, impact)
                    if updated is not state:
                        self._lines = tuple(
                            updated if s.plan.line_id == state.plan.line_id else s
                            for s in self._lines
                        )
                    if offer is not None:
                        self._offers[offer.offer_id] = offer
                    if requested_resale:
                        self._resale_used[state.plan.line_id] = (
                            self._resale_used.get(state.plan.line_id, 0) + requested_resale
                        )
                    if request.action != SimActionKind.HOLD:
                        self._action_history.setdefault(state.plan.line_id, []).append(
                            (self._current, request.action.value, updated.price - state.price)
                        )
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
                    self._emit(updated, kind, units, cash, message, action=request.action)
                    self._revision += 1
        return SimActionResult(
            request.alert_id,
            request.action,
            applied,
            impact,
            message,
            self.kpis(),
            deltas,
            version=self._revision,
            budget_policy=policy,
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize all revealed state, fitted public models and ledgers; omit hidden futures."""
        return {
            "version": 1,
            "dataset": self._dataset,
            "plan_budget": self._plan_budget,
            "revision": self._revision,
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
                        **({"support_edge": v.support_edge} if v.support_edge is not None else {}),
                        **({"tail_slope": v.tail_slope} if v.tail_slope is not None else {}),
                        **(
                            {"observed_price_bounds": list(v.observed_price_bounds)}
                            if v.observed_price_bounds is not None
                            else {}
                        ),
                    },
                }
                for k, v in self._responses.items()
            ],
            "price_support": [
                {"destination": key[0], "kind": key[1], "lower": bounds[0], "upper": bounds[1]}
                for key, bounds in self._price_support.items()
            ],
            "alerts": [a.to_dict() for a in self._alerts],
            "events": [e.to_persisted_dict() for e in self._events],
            "recommended_parameters": {
                key: dict(params) for key, params in self._recommended_parameters.items()
            },
            "market_prices": dict(self._market_prices),
            "resale_depth": dict(self._resale_depth),
            "resale_used": dict(self._resale_used),
            "action_history": {
                key: [[week.isoformat(), action, direction] for week, action, direction in rows]
                for key, rows in self._action_history.items()
            },
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any], store: DatasetStore) -> Self:
        """Resume JSON state against its original public dataset without refitting or peeking."""
        if value["version"] != 1 or value["dataset"] != store.path.name or store.allow_hidden:
            raise ValueError("State requires version 1 and the original public dataset")
        self = cls.__new__(cls)
        self._dataset, self._id = value["dataset"], value["session_id"]
        self._plan_budget = value.get("plan_budget")
        self._revision = value.get("revision", 0)
        self._request = SimSessionRequest.from_dict(value["request"])
        self._start, self._end, self._current, self._revealed = (
            date.fromisoformat(value[key])
            for key in ("start_week", "end_week", "current_week", "revealed_week")
        )
        self._has_advanced = value["has_advanced"]
        self._lines = tuple(LineState.from_dict(s) for s in value["lines"])
        self._static = tuple(LineState.from_dict(s) for s in value["static"])
        self._market_prices = dict(value.get("market_prices", {}))
        self._resale_depth = dict(value.get("resale_depth", {}))
        self._resale_used = dict(value.get("resale_used", {}))
        self._forecast_cache = {}
        self._kpis_cache = None
        self._demand_cache = {}
        self._recommended_parameters = {
            key: dict(params) for key, params in value.get("recommended_parameters", {}).items()
        }
        self._action_history = {
            key: [
                (date.fromisoformat(week), action, float(direction))
                for week, action, direction in rows
            ]
            for key, rows in value.get("action_history", {}).items()
        }
        self._offers = {o.offer_id: o for o in (VisibleOffer.from_dict(o) for o in value["offers"])}
        self._keys = {(s.plan.product_id, s.plan.travel_week) for s in self._lines}
        self._index_offers()
        self._profiles = {
            p["product_id"]: PickupProfile.from_dict(p["value"]) for p in value["profiles"]
        }
        self._responses = {}
        for entry in value["responses"]:
            response = dict(entry["value"])
            if (bounds := response.get("observed_price_bounds")) is not None:
                lower, upper = bounds
                response["observed_price_bounds"] = (float(lower), float(upper))
            self._responses[(entry["destination"], entry["kind"])] = PriceResponse(**response)
        self._price_support = {
            (row["destination"], row["kind"]): (float(row["lower"]), float(row["upper"]))
            for row in value.get("price_support", [])
        }
        self._alerts = tuple(SimAlert.from_dict(a) for a in value["alerts"])
        self._events = tuple(SimEvent.from_dict(e) for e in value["events"])
        self._store = store
        self._market = None
        return self
