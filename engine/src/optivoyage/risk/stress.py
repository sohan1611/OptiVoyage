"""Pure, paired transformations of joint demand, price and acquisition-cost draws."""

from dataclasses import replace
from math import isfinite

import numpy as np
import pandas as pd
from numpy.typing import ArrayLike, NDArray

from optivoyage.risk.inputs import ScenarioInputs
from optivoyage.risk.models import StressTest
from optivoyage.scenarios import ScenarioSet


def list_stress_tests() -> tuple[StressTest, ...]:
    """Return six named stresses covering every contract kind, with dimensionless parameters."""
    return (
        StressTest(
            "destination-demand",
            "Destination demand shock",
            "Demand falls 35% in the destination with greatest purchased INR exposure.",
            "destination_shock",
            {"demand_drop": 0.35},
        ),
        StressTest(
            "goa-monsoon",
            "Goa regional monsoon",
            "Demand falls 35% in Goa's region during June to September travel weeks.",
            "destination_shock",
            {"demand_drop": 0.35, "anchor_destination_id": "goa", "months": [6, 7, 8, 9]},
        ),
        StressTest(
            "cancellations-double",
            "Cancellation spike",
            "Double each draw's realized cancellation rate, capped at all gross units.",
            "cancellation_spike",
            {"multiplier": 2.0},
        ),
        StressTest(
            "inr-depreciation",
            "INR depreciation",
            "INR loses 8% against USD and linked foreign settlement currencies; prepaid costs are fixed.",
            "fx_move",
            {"depreciation": 0.08},
        ),
        StressTest(
            "competitor-price-war",
            "Competitor price war",
            "Selling prices fall 12% on lines undercut by competitor quotes or market rates.",
            "price_war",
            {"price_drop": 0.12},
        ),
        StressTest(
            "largest-event-cancelled",
            "Largest event cancelled",
            "Remove the largest positive event's overlapping demand uplift in the horizon.",
            "event_cancelled",
            {"removal_fraction": 1.0},
        ),
    )


def _number(parameters: dict[str, object], key: str, default: float, maximum: float) -> float:
    value = parameters.get(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Stress parameter {key} must be numeric")
    number = float(value)
    if not isfinite(number) or not 0 <= number <= maximum:
        raise ValueError(f"Stress parameter {key} must lie within [0, {maximum}]")
    return number


def _event_uplifts(ordered: pd.DataFrame, events: pd.DataFrame) -> NDArray[np.float64]:
    required = {"event_id", "start_date", "end_date", "scope", "scope_value", "intensity"}
    if not required.issubset(events.columns) or "travel_week" not in ordered:
        raise ValueError(
            "Event stress requires calendar event scope/dates/intensity and travel_week"
        )
    if events["event_id"].duplicated().any():
        raise ValueError("Calendar event IDs must be unique")
    weeks = pd.to_datetime(ordered["travel_week"])
    if weeks.isna().any():
        raise ValueError("Event stress requires valid travel_week dates")
    uplifts = np.zeros((len(events), len(ordered)), dtype=np.float64)
    for i, event in enumerate(events.itertuples(index=False)):
        start, end = pd.Timestamp(event.start_date), pd.Timestamp(event.end_date)
        if pd.isna(start) or pd.isna(end) or end < start or not isfinite(event.intensity):
            raise ValueError("Calendar events require valid ordered dates and finite intensity")
        if event.scope not in {"all", "region", "destination"}:
            raise ValueError("Event scope must be all, region or destination")
        applies = (
            (event.scope == "all")
            | ((event.scope == "region") & (ordered["region"] == event.scope_value))
            | ((event.scope == "destination") & (ordered["destination_id"] == event.scope_value))
        )
        overlap_start = weeks.clip(lower=start)
        overlap_end = (weeks + pd.Timedelta(weeks=1)).clip(upper=end + pd.Timedelta(days=1))
        overlap = ((overlap_end - overlap_start) / pd.Timedelta(weeks=1)).clip(0, 1)
        uplifts[i] = np.where(applies, overlap * event.intensity, 0.0)
    return uplifts


def apply_stress(
    stress: StressTest,
    scenarios: ScenarioSet,
    inputs: ScenarioInputs,
    items: pd.DataFrame,
    quantities: ArrayLike,
) -> ScenarioSet:
    """Transform S x M baseline draws without random sampling or input mutation.

    Demand shocks scale units; cancellation stresses scale the realized cancelled
    fraction of retained gross demand (a pathwise sensitivity, not a refitted
    beta-binomial model). FX changes only deferred foreign acquisition costs,
    by 1/(1-depreciation). Event demand uses the public additive 1+intensity
    uplift with inclusive day overlap, preserving other simultaneous events.
    Resolved parameters are echoed in scenario metadata, including selected IDs.
    """
    ordered = inputs.items.set_index("item_id").loc[list(scenarios.item_ids)].reset_index()
    parameters = dict(stress.parameters)
    mask = np.ones(len(ordered), dtype=bool)
    demand, prices, costs = scenarios.demand, scenarios.price_multiplier, scenarios.cost_multiplier
    if stress.kind == "destination_shock":
        drop = _number(parameters, "demand_drop", 0.35, 1.0)
        if drop == 0:
            return scenarios
        if "region" in parameters:
            mask = np.asarray(ordered["region"] == parameters["region"])
        elif "anchor_destination_id" in parameters:
            anchors = ordered.loc[
                ordered["destination_id"] == parameters["anchor_destination_id"], "region"
            ]
            mask = np.asarray(ordered["region"].isin(anchors))
            parameters["regions"] = sorted(str(value) for value in anchors.unique())
        else:
            destination = parameters.get("destination_id")
            if destination is None:
                spend = items["unit_cost"].to_numpy(float) * np.asarray(quantities, dtype=float)
                exposure = (
                    pd.Series(spend).groupby(items["destination_id"].to_numpy(), sort=True).sum()
                )
                destination = str(exposure.idxmax()) if len(exposure) else ""
                parameters["destination_id"] = destination
            mask = np.asarray(ordered["destination_id"] == destination)
        if "months" in parameters:
            months = parameters["months"]
            if not isinstance(months, list) or any(
                type(month) is not int or not 1 <= month <= 12 for month in months
            ):
                raise ValueError("Stress months must be a list of integers in [1, 12]")
            if "travel_week" not in ordered:
                raise ValueError("Seasonal destination stress requires travel_week")
            mask = mask & np.asarray(pd.to_datetime(ordered["travel_week"]).dt.month.isin(months))
        demand = scenarios.demand * np.where(mask, 1 - drop, 1).astype(np.float32)
    elif stress.kind == "cancellation_spike":
        multiplier = _number(parameters, "multiplier", 2.0, float(np.finfo(np.float32).max))
        if multiplier == 1:
            return scenarios
        gross = scenarios.gross_demand
        if gross is None:
            raise ValueError("Cancellation stress requires retained gross demand")
        cancelled = gross - scenarios.demand
        demand = np.maximum(0, gross - np.minimum(gross, cancelled * multiplier)).astype(np.float32)
    elif stress.kind == "fx_move":
        depreciation = _number(parameters, "depreciation", 0.08, 1.0)
        if depreciation == 1:
            raise ValueError("FX depreciation must be strictly below one")
        if depreciation == 0:
            return scenarios
        currency = ordered.get("currency", pd.Series("INR", index=ordered.index))
        terms = ordered.get("payment_terms", pd.Series("prepaid", index=ordered.index))
        mask = np.asarray((currency != "INR") & (terms == "deferred"))
        costs = scenarios.cost_multiplier * np.where(mask, 1 / (1 - depreciation), 1).astype(
            np.float32
        )
    elif stress.kind == "price_war":
        drop = _number(parameters, "price_drop", 0.12, 1.0)
        if drop == 0:
            return scenarios
        column = "competitor_price" if "competitor_price" in ordered else "market_rate"
        if column not in ordered or "selling_price" not in ordered:
            raise ValueError("Price war requires selling_price and competitor_price or market_rate")
        quotes = ordered[column].to_numpy(float)
        if not np.isfinite(quotes).all() or (quotes < 0).any():
            raise ValueError("Competitor quotes must be finite nonnegative INR")
        mask = quotes < ordered["selling_price"].to_numpy(float)
        prices = scenarios.price_multiplier * np.where(mask, 1 - drop, 1).astype(np.float32)
    elif stress.kind == "event_cancelled":
        fraction = _number(parameters, "removal_fraction", 1.0, 1.0)
        if fraction == 0:
            return scenarios
        if inputs.calendar_events is None:
            raise ValueError("Event cancellation stress requires calendar_events")
        events = inputs.calendar_events.sort_values("event_id").reset_index(drop=True)
        uplifts = _event_uplifts(ordered, events)
        positive = np.maximum(uplifts, 0)
        strengths = positive.max(axis=1) if len(ordered) else np.zeros(len(events))
        if not len(events) or not np.any(strengths > 0):
            return scenarios
        event_id = parameters.get("event_id")
        if event_id is None:
            chosen = int(np.argmax(strengths))
        else:
            matches = np.flatnonzero(events["event_id"].to_numpy() == event_id)
            if not len(matches):
                raise ValueError(f"Unknown calendar event {event_id}")
            chosen = int(matches[0])
        parameters["event_id"] = str(events.iloc[chosen]["event_id"])
        baseline = np.maximum(0.05, 1 + uplifts.sum(axis=0))
        without = np.maximum(0.05, 1 + uplifts.sum(axis=0) - fraction * positive[chosen])
        demand = scenarios.demand * (without / baseline).astype(np.float32)
    else:
        raise ValueError(f"Unknown stress kind {stress.kind}")
    return replace(
        scenarios,
        demand=demand,
        price_multiplier=prices,
        cost_multiplier=costs,
        meta={**scenarios.meta, "stress_id": stress.stress_id, "stress_parameters": parameters},
    )
