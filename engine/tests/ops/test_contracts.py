"""Frozen transport records match the published schema without persistence fields."""

import json
from dataclasses import FrozenInstanceError
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml

from optivoyage.ops import (
    AdvanceRequest,
    OpsSession,
    PickupPoint,
    PickupSeries,
    SimActionKind,
    SimActionRequest,
    SimActionResult,
    SimAlert,
    SimEvent,
    SimKpis,
    SimSession,
    SimSessionRequest,
)
from optivoyage.ops.models import Record

CONTRACT = Path(__file__).resolve().parents[3] / "docs" / "api" / "openapi-v1.yaml"
WEEK = date(2026, 11, 23)
KPIS = SimKpis(100, -50, -60, 1, 2.5, 0.1)
ALERT = SimAlert(
    "a", WEEK, "pickup_lag", "p", "Product", WEEK, "warning", "Lag", SimActionKind.REPRICE, 10
)
RECORDS = (
    SimSessionRequest("p", 7),
    SimSessionRequest("p", 7, WEEK),
    AdvanceRequest(expected_version=0),
    KPIS,
    SimSession("s", "p", WEEK, WEEK, WEEK, "running", KPIS, 1),
    PickupPoint(3, 1, 2, 3, 4, 5),
    PickupSeries((PickupPoint(3, 1, 2, 3, 4, 5),)),
    ALERT,
    SimActionRequest("a", SimActionKind.HOLD, expected_version=0),
    SimActionRequest(
        "a", SimActionKind.REPRICE, {"price_multiplier": 0.9}, expected_version=1, dry_run=True
    ),
    SimActionResult("a", SimActionKind.REPRICE, True, 10, "Applied", KPIS),
    SimEvent(WEEK, "cancellation", "p", 1, -100, "Refund"),
    SimEvent(WEEK, "alert", None, None, None, "Alert"),
)


def validate(value: Any, schema: dict[str, Any], schemas: dict[str, Any]) -> None:
    if "$ref" in schema:
        schema = schemas[schema["$ref"].split("/")[-1]]
    kind = schema.get("type")
    if isinstance(kind, list):
        if value is None:
            assert "null" in kind
            return
        kind = next(k for k in kind if k != "null")
    if kind == "object":
        assert isinstance(value, dict)
        assert set(schema.get("required", ())) <= value.keys()
        properties = schema.get("properties", {})
        if not schema.get("additionalProperties", False):
            assert value.keys() <= properties.keys()
        for key, val in value.items():
            if key in properties:
                validate(val, properties[key], schemas)
    elif kind == "array":
        assert isinstance(value, list)
        for element in value:
            validate(element, schema["items"], schemas)
    elif kind == "integer":
        assert type(value) is int
    elif kind == "number":
        assert type(value) in (int, float)
    elif kind == "boolean":
        assert type(value) is bool
    elif kind == "string":
        assert isinstance(value, str)
        if schema.get("format") == "date":
            assert date.fromisoformat(value).isoformat() == value
    if "minimum" in schema:
        assert value >= schema["minimum"]
    if "maximum" in schema:
        assert value <= schema["maximum"]
    if "enum" in schema:
        assert value in schema["enum"]


@pytest.mark.parametrize("record", RECORDS, ids=lambda record: type(record).__name__)
def test_contract_and_round_trip(record: Record) -> None:
    schemas = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))["components"]["schemas"]
    payload = json.loads(json.dumps(record.to_dict(), allow_nan=False))
    schema = schemas[type(record).__name__]
    assert set(payload) == set(schema["properties"])
    validate(payload, schema, schemas)
    assert type(record).from_dict(payload) == record


def test_action_enum_and_frozen_records() -> None:
    schemas = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))["components"]["schemas"]
    assert [action.value for action in SimActionKind] == schemas["SimActionKind"]["enum"]
    with pytest.raises(FrozenInstanceError):
        ALERT.status = "accepted"
    assert callable(OpsSession.from_dict)


@pytest.mark.parametrize("seed", [-1, True, 2.5])
def test_seed_validation(seed: int) -> None:
    with pytest.raises(ValueError, match="seed"):
        SimSessionRequest("p", seed)


def test_monday_validation() -> None:
    with pytest.raises(ValueError, match="Monday"):
        SimSessionRequest("p", 0, date(2026, 11, 24))
