"""Serializable operations contracts; money is INR and weeks are Monday dates."""

import types
from collections.abc import Mapping
from dataclasses import dataclass, fields, is_dataclass
from datetime import date
from enum import StrEnum
from math import isfinite
from typing import Any, Literal, Self, Union, cast, get_args, get_origin, get_type_hints


def _encode(value: object) -> Any:
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, StrEnum):
        return value.value
    if is_dataclass(value) and not isinstance(value, type):
        return {f.name: _encode(getattr(value, f.name)) for f in fields(value)}
    if isinstance(value, Mapping):
        return {str(k): _encode(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [_encode(v) for v in value]
    return value


def _decode(annotation: Any, value: Any) -> Any:
    origin, args = get_origin(annotation), get_args(annotation)
    if origin in (types.UnionType, Union):
        if value is None and type(None) in args:
            return None
        return _decode(next(a for a in args if a is not type(None)), value)
    if origin is Literal:
        if value not in args:
            raise ValueError(f"Invalid value {value!r}; expected one of {args}")
        return value
    if annotation is date:
        return date.fromisoformat(value)
    if origin is tuple:
        return tuple(_decode(args[0], v) for v in value)
    if origin is dict:
        return {k: _decode(args[1], v) for k, v in value.items()}
    if isinstance(annotation, type) and issubclass(annotation, Record):
        return annotation.from_dict(value)
    if isinstance(annotation, type) and is_dataclass(annotation):
        hints = get_type_hints(annotation)
        return annotation(**{key: _decode(hints[key], val) for key, val in value.items()})
    if isinstance(annotation, type) and issubclass(annotation, StrEnum):
        return annotation(value)
    return value


class Record:
    """JSON round trips for frozen, typed operations records."""

    __slots__ = ()

    def to_dict(self) -> dict[str, Any]:
        """Return JSON-compatible scalar fields, ISO dates and nested records."""
        return cast(dict[str, Any], _encode(self))

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> Self:
        """Restore a record from its JSON representation without external state."""
        hints = get_type_hints(cls)
        return cast(
            Self, cast(Any, cls)(**{key: _decode(hints[key], val) for key, val in value.items()})
        )


def monday(value: date) -> None:
    """Validate a whole ISO week represented by its Monday date."""
    if value.weekday() != 0:
        raise ValueError("Simulation weeks must be Monday dates")


def finite(value: float, name: str, low: float, high: float = float("inf")) -> None:
    """Validate a finite numeric parameter within inclusive bounds."""
    if isinstance(value, bool) or not isfinite(value) or not low <= value <= high:
        raise ValueError(f"{name} must be finite and between {low} and {high}")


class SimActionKind(StrEnum):
    REPRICE = "reprice"
    RELEASE = "release"
    RESELL = "resell"
    TOP_UP = "top_up"
    HOLD = "hold"


@dataclass(frozen=True, slots=True)
class SimSessionRequest(Record):
    """Saved plan identifier, explicit seed and optional first reveal week."""

    plan_id: str
    seed: int
    start_week: date | None = None

    def __post_init__(self) -> None:
        if not self.plan_id or type(self.seed) is not int or self.seed < 0:
            raise ValueError("plan_id must be nonempty and seed a nonnegative integer")
        if self.start_week is not None:
            monday(self.start_week)


@dataclass(frozen=True, slots=True)
class AdvanceRequest(Record):
    """Number of weekly reveals, limited to eight per operation."""

    weeks: int = 1
    expected_version: int | None = None

    def __post_init__(self) -> None:
        if type(self.weeks) is not int or not 1 <= self.weeks <= 8:
            raise ValueError("weeks must be an integer between 1 and 8")


@dataclass(frozen=True, slots=True)
class SimKpis(Record):
    """Net realized cash flows in INR, net booked units and forecast remaining stock."""

    realized_revenue: float
    realized_profit: float
    static_plan_profit: float
    units_sold: int
    units_unsold_projected: float
    sell_through_to_date: float


@dataclass(frozen=True, slots=True)
class SimSession(Record):
    """Transport summary of the weekly operations clock and portfolio KPIs."""

    session_id: str
    plan_id: str
    current_week: date
    start_week: date
    end_week: date
    status: Literal["running", "finished"]
    kpis: SimKpis
    items: int
    version: int = 0


@dataclass(frozen=True, slots=True)
class PickupPoint(Record):
    """Market bookings on hand and comparable-profile quantiles in units at one lead."""

    lead: int
    bookings_on_hand: int
    expected_p25: float
    expected_p50: float
    expected_p75: float
    reforecast_demand: float


@dataclass(frozen=True, slots=True)
class PickupSeries(Record):
    """Revealed pickup points only, ordered by advancing simulation time."""

    weeks: tuple[PickupPoint, ...]


@dataclass(frozen=True, slots=True)
class SimAlert(Record):
    """A line/week signal with unsold acquisition cost in INR.

    Priority is exposure divided by (1 + weeks to travel). Repeats counts the
    earlier open occurrences merged into this alert.
    """

    alert_id: str
    week: date
    kind: Literal["pickup_lag", "pickup_surge", "release_deadline", "unsold_stock"]
    product_id: str
    product_name: str
    travel_week: date
    severity: Literal["info", "warning", "critical"]
    message: str
    recommended_action: SimActionKind
    expected_impact: float
    status: Literal["open", "accepted", "dismissed"] = "open"
    exposure: float | None = None
    weeks_to_travel: int | None = None
    priority: float | None = None
    repeats: int = 0


@dataclass(frozen=True, slots=True)
class SimActionRequest(Record):
    """An alert-bound action with optional scalar action parameters."""

    alert_id: str
    action: SimActionKind
    parameters: dict[str, object] | None = None
    allow_budget_overrun: bool = False
    expected_version: int | None = None
    dry_run: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "action", SimActionKind(self.action))


@dataclass(frozen=True, slots=True)
class ActionDeltas(Record):
    """INR cash, gross spend, unsold cost exposure, units and projected profit changes."""

    cash: float = 0.0
    spend: float = 0.0
    exposure: float = 0.0
    inventory: float = 0.0
    projected_profit: float = 0.0


@dataclass(frozen=True, slots=True)
class SimActionResult(Record):
    """Action outcome and the updated session cash flows in INR."""

    alert_id: str
    action: SimActionKind
    applied: bool
    expected_impact: float
    message: str
    kpis: SimKpis
    deltas: ActionDeltas = ActionDeltas()
    version: int = 0
    dry_run: bool = False
    budget_policy: Literal["plan_budget", "allow_overrun"] = "plan_budget"


@dataclass(frozen=True, slots=True)
class SimEvent(Record):
    """A deterministic weekly audit event; amounts are INR and units nonnegative."""

    week: date
    kind: Literal["booking", "cancellation", "alert", "action", "release", "resale", "markdown"]
    product_id: str | None
    units: int | None
    amount: float | None
    message: str
    travel_week: date | None = None
    salvaged_units: int | None = None
    action: SimActionKind | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize the public timeline without internal inventory attribution fields."""
        value = self.to_persisted_dict()
        for field in ("travel_week", "salvaged_units", "action"):
            value.pop(field)
        return value

    def to_persisted_dict(self) -> dict[str, Any]:
        """Include the travel week, settlement quantity and action used by ledger replay."""
        return Record.to_dict(self)
