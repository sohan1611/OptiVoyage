import ast
from pathlib import Path

import pytest

FORBIDDEN = {"fastapi", "starlette", "sqlalchemy", "httpx", "uvicorn", "alembic", "optivoyage_api"}
SOURCE = Path(__file__).resolve().parents[1] / "src" / "optivoyage"


def forbidden_imports(source: str) -> set[str]:
    """Find forbidden top-level modules in static Python import statements."""
    imports: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            imports.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            imports.add(node.module.split(".")[0])
    return imports & FORBIDDEN


def test_engine_has_no_adapter_imports() -> None:
    violations = {
        str(path.relative_to(SOURCE)): sorted(imports)
        for path in SOURCE.rglob("*.py")
        if (imports := forbidden_imports(path.read_text(encoding="utf-8")))
    }
    assert not violations, violations


@pytest.mark.parametrize(
    "source", ["import fastapi", "from fastapi.routing import APIRouter", "import os, httpx"]
)
def test_boundary_detector_rejects_adapter_imports(source: str) -> None:
    assert forbidden_imports(source)
