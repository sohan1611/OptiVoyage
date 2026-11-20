"""Public operation identifiers, component fields and required-field parity."""

from pathlib import Path

import yaml

from optivoyage_api.main import create_app
from optivoyage_api.settings import Settings


def later_milestone(value: dict) -> bool:
    marker = str(value.get("x-milestone", "M1"))
    return marker.startswith("M") and int(marker[1:]) > 1


def test_contract(api_settings: Settings) -> None:
    path = Path(__file__).resolve().parents[2] / "docs" / "api" / "openapi-v1.yaml"
    contract = yaml.safe_load(path.read_text(encoding="utf-8"))
    live = create_app(api_settings).openapi()
    prefix = contract["servers"][0]["url"]
    for path, methods in contract["paths"].items():
        if later_milestone(methods):
            continue
        for method, operation in methods.items():
            if method not in {"get", "post", "put", "patch", "delete", "options", "head", "trace"}:
                continue
            if later_milestone(operation):
                continue
            assert prefix + path in live["paths"]
            actual = live["paths"][prefix + path][method]
            assert actual["operationId"] == operation["operationId"]
            assert set(operation["responses"]) <= set(actual["responses"])
    for name, schema in contract["components"]["schemas"].items():
        if name == "Problem" or later_milestone(schema):
            continue
        assert name in live["components"]["schemas"]
        actual = live["components"]["schemas"][name]
        assert set(actual.get("properties", {})) == set(schema.get("properties", {})), name
        assert set(actual.get("required", [])) == set(schema.get("required", [])), name
