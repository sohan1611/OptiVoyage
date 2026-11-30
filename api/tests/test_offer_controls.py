"""Tiny-preset offer controls and allocation diagnostics through the plan API."""

import json
from dataclasses import asdict
from typing import cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from optivoyage.domain.time import week_start
from optivoyage.optimize.economics import latest_offer_quotes
from optivoyage.pipeline.planning import PlanningContext
from optivoyage_api.db.models import AuditLog, Plan, PlanLine
from optivoyage_api.schemas.analytics import FrontierRequest
from optivoyage_api.schemas.models import PlanRequest
from optivoyage_api.services.analytics import normalized_filters, parameters
from optivoyage_api.services.baked import frontier_key
from optivoyage_api.services.frontiers import compute_frontier


@pytest.mark.parametrize("mode", ["fast", "exact"])
def test_default_offer_controls_preserve_plan_bytes(client: TestClient, mode: str) -> None:
    context = cast(PlanningContext, client.app.state.planning_context)
    omitted = PlanRequest.model_validate({"budget": 5_000_000, "mode": mode})
    explicit = PlanRequest.model_validate(
        {
            "budget": 5_000_000,
            "mode": mode,
            "include_offer_ids": None,
            "exclude_offer_ids": [],
            "locked_quantities": {},
        }
    )
    solve = context.make_plan if mode == "fast" else context.make_exact_plan
    outputs = []
    for body in (omitted, explicit):
        payload = asdict(solve(parameters(body)))
        del payload["metrics"]["solve_ms"]
        outputs.append(json.dumps(payload, sort_keys=True, default=str).encode())
    assert outputs[0] == outputs[1]


def test_shortlist_exclusion_and_locks_on_plans_and_frontier(client: TestClient) -> None:
    context = cast(PlanningContext, client.app.state.planning_context)
    active = context.items.loc[context.items["buy_by"] >= week_start(context.store.config.as_of)]
    locked, excluded = list(active.iloc[:2].itertuples(index=False))
    units = int(locked.available_units // locked.lot_size * locked.lot_size)
    controls = {
        "budget": 50_000_000,
        "include_offer_ids": [locked.offer_id, excluded.offer_id],
        "exclude_offer_ids": [excluded.offer_id],
        "locked_quantities": {locked.offer_id: units},
    }
    response = client.post("/api/v1/plans", json=controls)
    assert response.status_code == 201, response.text
    frontier = compute_frontier(
        context,
        FrontierRequest.model_validate({**controls, "risk_aversions": [0.5]}),
        7,
        lambda *_: None,
    )
    exact = context.make_exact_plan(
        parameters(PlanRequest.model_validate({**controls, "mode": "exact"}))
    )
    assert [(line.offer_id, line.quantity) for line in exact.lines] == [(locked.offer_id, units)]
    for plan in (response.json(), frontier.plans[0].model_dump(mode="json")):
        assert [(line["offer_id"], line["quantity"]) for line in plan["lines"]] == [
            (locked.offer_id, units)
        ]
        assert all(plan["request"][key] == value for key, value in controls.items())
        assert plan["constraints"][0]["used"] == plan["metrics"]["spend"]
        assert all(entry["reason"] == "excluded_by_request" for entry in plan["excluded"])
        assert len(plan["excluded"]) == 50
        ranked = context.opportunities(limit=len(context.items)).items
        assert [entry["offer_id"] for entry in plan["excluded"]] == [
            item.offer_id for item in ranked if item.offer_id != locked.offer_id
        ][:50]


def test_infeasible_offer_controls_return_422_without_writing(client: TestClient) -> None:
    app = client.app
    context = cast(PlanningContext, app.state.planning_context)
    decision = week_start(context.store.config.as_of)
    open_mask = context.items["buy_by"] >= decision
    current = next(context.items.loc[open_mask].itertuples(index=False))
    multi_unit = next(
        context.items.loc[open_mask & (context.items["lot_size"] > 1)].itertuples(index=False)
    )
    quotes = latest_offer_quotes(context.store)
    closed = str(quotes.loc[quotes["buy_by"] < decision, "offer_id"].iloc[0])
    lot_size = int(current.lot_size)
    minimum = (int(current.min_units) + lot_size - 1) // lot_size * lot_size
    locks = {current.offer_id: max(lot_size, minimum)}
    bad = [
        ("/plans", {"budget": 1, "locked_quantities": locks}, "locked_quantities"),
        (
            "/plans",
            {"mode": "exact", "max_supplier_share": 0, "locked_quantities": locks},
            "locked_quantities",
        ),
        ("/plans", {"max_destination_share": 0, "locked_quantities": locks}, "locked_quantities"),
        ("/plans", {"include_offer_ids": [], "locked_quantities": locks}, "locked_quantities"),
        (
            "/plans",
            {"locked_quantities": {current.offer_id: int(current.lot_size) * 10000}},
            "locked_quantities",
        ),
        ("/plans", {"locked_quantities": {current.offer_id: "1"}}, "locked_quantities"),
        ("/plans", {"locked_quantities": {multi_unit.offer_id: 1}}, "locked_quantities"),
        ("/plans", {"locked_quantities": {closed: 0}}, "locked_quantities"),
        ("/plans", {"exclude_offer_ids": ["unknown"]}, "exclude_offer_ids"),
        ("/plans", {"include_offer_ids": [closed]}, "include_offer_ids"),
        (
            "/plans/frontier",
            {"budget_multipliers": [1, 0.00000002], "locked_quantities": locks},
            "locked_quantities",
        ),
    ]

    def state() -> tuple:
        with Session(app.state.database) as session:
            counts = tuple(
                session.scalar(select(func.count()).select_from(model))
                for model in (Plan, PlanLine, AuditLog)
            )
        return counts, tuple(app.state.plan_cache._plans), tuple(app.state.jobs._records)

    saved = client.post("/api/v1/plans", json={"budget": 1})
    assert saved.status_code == 201
    before = state()
    for path, payload, field in bad:
        response = client.post("/api/v1" + path, json={"budget": 50_000_000, **payload})
        assert response.status_code == 422, response.text
        assert field in response.json()["detail"]
        assert state() == before
    assert client.get(f"/api/v1/plans/{saved.json()['plan_id']}").json() == saved.json()


def test_lock_below_activation_minimum_returns_422(client: TestClient) -> None:
    context = cast(PlanningContext, client.app.state.planning_context)
    open_mask = context.items["buy_by"] >= week_start(context.store.config.as_of)
    offer = next(context.items.loc[open_mask].itertuples(index=False))
    lot_size = int(offer.lot_size)
    context.items.loc[context.items["offer_id"] == offer.offer_id, "min_units"] = lot_size + 1
    response = client.post(
        "/api/v1/plans",
        json={"budget": 5_000_000, "locked_quantities": {offer.offer_id: lot_size}},
    )
    assert response.status_code == 422
    assert response.json()["detail"] == (
        f"locked_quantities for {offer.offer_id} is below the offer's minimum order "
        f"of {2 * lot_size} units"
    )


def test_offer_controls_participate_in_fingerprints_only_when_set() -> None:
    default = PlanRequest(budget=1000)
    supports = {"include_offer_ids", "exclude_offer_ids", "locked_quantities"}
    key = normalized_filters(default.model_dump(mode="json"))
    assert not supports.intersection(key)
    assert normalized_filters({**key, "exclude_offer_ids": [], "locked_quantities": {}}) == key
    shortlist = normalized_filters({**key, "include_offer_ids": ["b", "a", "b"]})
    assert shortlist["include_offer_ids"] == ["a", "b"]
    assert normalized_filters({**key, "exclude_offer_ids": ["a"]}) != key
    assert normalized_filters({**key, "locked_quantities": {"a": 1}}) != key
    assert normalized_filters({**key, "include_offer_ids": []}) != key
    assert frontier_key(FrontierRequest(budget=1000)) == frontier_key(
        FrontierRequest(budget=1000, include_offer_ids=None, budget_multipliers=[1])
    )
    assert frontier_key(FrontierRequest(budget=1000, locked_quantities={"a": 1})) != frontier_key(
        FrontierRequest(budget=1000, locked_quantities={"a": 2})
    )
