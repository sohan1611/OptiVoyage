"""Public operation identifiers, component fields and required-field parity."""

from pathlib import Path

import pytest
import yaml

from optivoyage_api.main import create_app
from optivoyage_api.settings import Settings


def later_milestone(value: dict) -> bool:
    marker = str(value.get("x-milestone", "M1"))
    return marker.startswith("M") and int(marker[1:]) > 4


def resolve_reference(document: dict, value: dict) -> dict:
    """Resolve local OpenAPI references, retaining any sibling overrides."""
    seen: set[str] = set()
    while "$ref" in value:
        reference = value["$ref"]
        assert reference.startswith("#/"), reference
        assert reference not in seen, f"Circular reference: {reference}"
        seen.add(reference)
        target = document
        for part in reference[2:].split("/"):
            target = target[part.replace("~1", "/").replace("~0", "~")]
        value = {**target, **{key: item for key, item in value.items() if key != "$ref"}}
    return value


def assert_schema_parity(expected: dict, actual: dict) -> None:
    """Require identical fields/required sets and any explicitly specified defaults."""
    if expected.get("format") == "binary":
        assert actual.get("type") == "string"
        assert actual.get("format") == "binary"
    assert set(actual.get("properties", {})) == set(expected.get("properties", {}))
    assert set(actual.get("required", [])) == set(expected.get("required", []))
    for name, field in expected.get("properties", {}).items():
        if "default" in field:
            assert actual["properties"][name].get("default") == field["default"], name


def test_contract(api_settings: Settings) -> None:
    path = Path(__file__).resolve().parents[2] / "docs" / "api" / "openapi-v1.yaml"
    contract = yaml.safe_load(path.read_text(encoding="utf-8"))
    live = create_app(api_settings).openapi()
    prefix = contract["servers"][0]["url"]
    metrics = live["components"]["schemas"]["PlanMetrics"]
    for field in ("var_95", "cvar_95", "prob_loss"):
        assert field not in metrics["required"]
        assert metrics["properties"][field].get("default") is None
        assert {"type": "null"} in metrics["properties"][field]["anyOf"]
    for path, methods in contract["paths"].items():
        methods = resolve_reference(contract, methods)
        if later_milestone(methods):
            continue
        for method, operation in methods.items():
            if method not in {"get", "post", "put", "patch", "delete", "options", "head", "trace"}:
                continue
            operation = resolve_reference(contract, operation)
            if later_milestone(operation):
                continue
            assert prefix + path in live["paths"]
            actual = resolve_reference(live, live["paths"][prefix + path][method])
            assert actual["operationId"] == operation["operationId"]
            assert set(operation["responses"]) <= set(actual["responses"])
            for code, response in operation["responses"].items():
                expected_response = resolve_reference(contract, response)
                actual_response = resolve_reference(live, actual["responses"][code])
                for name, header in expected_response.get("headers", {}).items():
                    assert actual_response["headers"][name]["schema"] == header["schema"]
                content = expected_response.get("content", {})
                assert set(content) <= set(actual_response.get("content", {}))
                if any(
                    media.get("schema", {}).get("format") == "binary" for media in content.values()
                ):
                    assert set(content) == set(actual_response["content"])
                for media_type, media in content.items():
                    expected_schema = resolve_reference(contract, media.get("schema", {}))
                    actual_schema = resolve_reference(
                        live, actual_response["content"][media_type].get("schema", {})
                    )
                    assert_schema_parity(expected_schema, actual_schema)
    for name, schema in contract["components"]["schemas"].items():
        schema = resolve_reference(contract, schema)
        if later_milestone(schema):
            continue
        assert name in live["components"]["schemas"]
        actual = resolve_reference(live, live["components"]["schemas"][name])
        assert_schema_parity(schema, actual)


@pytest.mark.parametrize("referenced", [False, True])
def test_contract_response_references(referenced: bool) -> None:
    response = {"content": {"application/json": {"schema": {"type": "object"}}}}
    document = {"components": {"responses": {"Accepted": response}}}
    value = {"$ref": "#/components/responses/Accepted"} if referenced else response
    assert resolve_reference(document, value) == response


@pytest.mark.parametrize("difference", ["properties", "required"])
def test_contract_parity_rejects_missing_fields(difference: str) -> None:
    expected = {"properties": {"value": {"type": "number"}}, "required": ["value"]}
    actual = {**expected, difference: {} if difference == "properties" else []}
    with pytest.raises(AssertionError):
        assert_schema_parity(expected, actual)
