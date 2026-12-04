"""Pricing read contracts, validation, public-data boundaries and cache behavior."""

import json
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch

import numpy as np
import pytest
import yaml

from optivoyage.data.store import DatasetStore, write_dataset
from optivoyage.pipeline.planning import PlanningContext
from optivoyage.pricing.curve import pricing_curve
from optivoyage.pricing.timing import fit_timing_curves
from optivoyage.twin.simulator import TwinOutput


@pytest.fixture(scope="module")
def pricing_context(
    tmp_path_factory: pytest.TempPathFactory, tiny_twin: TwinOutput
) -> PlanningContext:
    root = tmp_path_factory.mktemp("pricing-context")
    write_dataset(tiny_twin, root)
    return PlanningContext.build(DatasetStore.open(root, "tiny"), forecaster="baseline")


def _assert_contract(value: object, schema: dict[str, Any], schemas: dict[str, Any]) -> None:
    if "anyOf" in schema:
        variant = next(
            branch
            for branch in schema["anyOf"]
            if (branch.get("type") == "null") == (value is None)
        )
        _assert_contract(value, variant, schemas)
        return
    if "$ref" in schema:
        _assert_contract(value, schemas[schema["$ref"].rsplit("/", 1)[-1]], schemas)
        return
    kind = schema["type"]
    if kind == "null":
        assert value is None
    elif kind == "boolean":
        assert isinstance(value, bool)
    elif kind == "object":
        assert isinstance(value, dict)
        assert set(value) == set(schema["required"]) == set(schema["properties"])
        for key, child in value.items():
            _assert_contract(child, schema["properties"][key], schemas)
    elif kind == "array":
        assert isinstance(value, list)
        for child in value:
            _assert_contract(child, schema["items"], schemas)
    elif kind == "string":
        assert isinstance(value, str)
        if schema.get("format") == "date":
            assert date.fromisoformat(value).isoformat() == value
        if "enum" in schema:
            assert value in schema["enum"]
    else:
        assert type(value) is (int if kind == "integer" else float)
        assert np.isfinite(value)
        if "minimum" in schema:
            assert value >= schema["minimum"]
        if "maximum" in schema:
            assert value <= schema["maximum"]


def test_pricing_context_contracts_and_cache(pricing_context: PlanningContext) -> None:
    row = pricing_context.items.iloc[0]
    product_id, week = str(row["product_id"]), row["travel_week"].date()
    context = replace(pricing_context, _read_cache={})
    with patch.object(
        DatasetStore, "hidden", side_effect=AssertionError("Read public observations only")
    ):
        curve = context.pricing_curve(product_id, week)
        timing = context.timing_analysis(product_id, week)
    path = Path(__file__).resolve().parents[3] / "docs" / "api" / "openapi-v1.yaml"
    schemas = yaml.safe_load(path.read_text(encoding="utf-8"))["components"]["schemas"]
    _assert_contract(curve, schemas["PricingCurve"], schemas)
    _assert_contract(timing, schemas["TimingAnalysis"], schemas)
    deadline = date.fromisoformat(str(timing["offer_expires"])) + timedelta(days=6)
    assert timing["order_deadline"] == deadline.isoformat()
    json.dumps([curve, timing], allow_nan=False)
    with patch.object(
        DatasetStore, "table", side_effect=AssertionError("Warm reads must be cached")
    ):
        assert context.pricing_curve(product_id, week) is curve
        assert context.timing_analysis(product_id, week) is timing
    inputs, _ = context._pricing_inputs(product_id, week)
    assert curve == pricing_curve(inputs).to_dict()


@pytest.mark.parametrize("method", ["pricing_curve", "timing_analysis"])
def test_pricing_context_errors(pricing_context: PlanningContext, method: str) -> None:
    row = pricing_context.items.iloc[0]
    product_id, week = str(row["product_id"]), row["travel_week"].date()
    reader = getattr(pricing_context, method)
    with pytest.raises(KeyError):
        reader("unknown", week)
    for invalid in (week + timedelta(days=1), date(2000, 1, 3), date(2030, 1, 7)):
        with pytest.raises(ValueError, match=r"Monday.*horizon"):
            reader(product_id, invalid)
    no_offers = replace(pricing_context, items=pricing_context.items.iloc[:0], _read_cache={})
    with pytest.raises(ValueError, match="No observed supplier offer"):
        getattr(no_offers, method)(product_id, week)


def test_pricing_timing_horizon_uses_observed_purchase_lead(
    pricing_context: PlanningContext,
) -> None:
    models = fit_timing_curves(pricing_context.store)
    row = pricing_context.items.sort_values("travel_week").iloc[-1]
    curve = models[(str(row["destination_id"]), str(row["kind"]))]
    result = pricing_context.timing_analysis(str(row["product_id"]), row["travel_week"].date())
    decision = pricing_context.horizon_features["decision_week"].max().date()
    deadline = row["travel_week"].date() - timedelta(weeks=curve.minimum_purchase_lead)
    assert curve.minimum_purchase_lead == 2
    assert len(result["points"]) == (deadline - decision).days // 7 + 1
    assert len(result["points"]) >= 4
    assert result["points"][-1]["weeks_from_now"] >= 3


def test_pricing_timing_past_last_offer_lead_has_only_current_decision(
    pricing_context: PlanningContext,
) -> None:
    # The first horizon stay is inside the final two-week offer lead.
    row = pricing_context.items.sort_values("travel_week").iloc[0]
    week = row["travel_week"].date()
    decision = pricing_context.horizon_features["decision_week"].max().date()
    assert (week - decision).days // 7 == 1
    result = pricing_context.timing_analysis(str(row["product_id"]), week)
    assert len(result["points"]) == 1
    assert result["points"][0]["weeks_from_now"] == 0
