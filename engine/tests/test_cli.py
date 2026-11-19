import importlib
from types import ModuleType

import pytest
from typer.testing import CliRunner

from optivoyage import __version__
from optivoyage.cli import app

runner = CliRunner()


def test_version() -> None:
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0, result.output
    assert __version__ in result.output


def test_doctor() -> None:
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 0, result.output
    assert __version__ in result.output
    for name in (
        "Python",
        "Platform",
        "CPU count",
        "numpy",
        "pandas",
        "scipy",
        "lightgbm",
        "duckdb",
        "pandera",
        "shap",
        "prophet",
        "ortools",
    ):
        assert name in result.output


def test_doctor_survives_optional_import_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    original_import = importlib.import_module

    def import_module(name: str, package: str | None = None) -> ModuleType:
        if name in {"prophet", "ortools"}:
            raise OSError("Optional binary is unavailable")
        return original_import(name, package)

    monkeypatch.setattr(importlib, "import_module", import_module)
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 0, result.output
    assert result.output.count("missing") == 2
