"""Imported dataset selection, explicit configuration conflicts and startup boundaries."""

from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from pydantic import ValidationError

from optivoyage.data import DatasetStore, ensure_dataset
from optivoyage.data.importing import PUBLIC_TABLES, import_dataset
from optivoyage.demand import registry
from optivoyage.pipeline import planning
from optivoyage_api.main import create_app
from optivoyage_api.settings import Settings


@pytest.fixture(scope="module")
def imported_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("dataset-selection")
    preset = ensure_dataset("tiny", root)
    sources = root / "sources"
    sources.mkdir()
    tables: dict[str, dict[str, str]] = {}
    for name in PUBLIC_TABLES:
        preset.table(name).to_parquet(sources / f"{name}.parquet", index=False)
        tables[name] = {"source": f"{name}.parquet"}
    mapping = sources / "mapping.yaml"
    mapping.write_text(
        yaml.safe_dump(
            {
                "as_of": preset.config.as_of.isoformat(),
                "history_start": preset.config.history_start.isoformat(),
                "horizon_end": preset.config.horizon_end.isoformat(),
                "tables": tables,
            }
        ),
        encoding="utf-8",
    )
    import_dataset(mapping, "customer", root)
    return root


def test_dataset_environment_and_conflicts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPTIVOYAGE_PRESET", raising=False)
    monkeypatch.setenv("OPTIVOYAGE_DATASET", "customer")
    assert Settings(_env_file=None).dataset == "customer"
    monkeypatch.setenv("OPTIVOYAGE_PRESET", "tiny")
    with pytest.raises(ValidationError, match="mutually exclusive"):
        Settings(_env_file=None)
    monkeypatch.delenv("OPTIVOYAGE_PRESET")
    with pytest.raises(ValidationError, match="mutually exclusive"):
        Settings(dataset="customer", preset="small", _env_file=None)
    monkeypatch.setenv("OPTIVOYAGE_DATASET", "../escape")
    with pytest.raises(ValidationError, match="dataset name"):
        Settings(_env_file=None)


def test_missing_dataset_and_model(imported_root: Path) -> None:
    with pytest.raises(RuntimeError, match="data import"):
        Settings(dataset="missing", artifacts_dir=imported_root, _env_file=None).open_dataset()
    for mode in ("auto", "lightgbm"):
        settings = Settings(
            dataset="customer", artifacts_dir=imported_root, forecaster=mode, _env_file=None
        )
        with pytest.raises(RuntimeError, match="bootstrap --dataset customer"):
            settings.open_dataset()


def test_imported_startup_never_generates_or_trains(
    imported_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from optivoyage_api.services import bootstrap

    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("Imported startup must only read prepared artifacts")

    monkeypatch.setattr(bootstrap, "ensure_dataset", forbidden)
    monkeypatch.setattr(registry, "train_and_save", forbidden)
    monkeypatch.setattr(planning, "train_and_save", forbidden)
    settings = Settings(
        dataset="customer",
        artifacts_dir=imported_root,
        forecaster="baseline",
        database_url=f"sqlite:///{imported_root / 'api.db'}",
        _env_file=None,
    )
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/v1/health").status_code == 200
        meta = client.get("/api/v1/meta").json()
        assert meta["dataset"]["simulated"] is False
        assert "Imported" in meta["dataset"]["source"]
        assert client.app.state.planning_context.store.path.name == "customer"
        assert not (imported_root / "datasets/customer/models").exists()


def test_selected_registered_artifact_is_used(
    imported_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from optivoyage_api.services import bootstrap

    selected: list[str] = []

    def registered(store: DatasetStore) -> object:
        selected.append(store.path.name)
        return object()

    monkeypatch.setattr(bootstrap, "load_latest", registered)
    store = Settings(dataset="customer", artifacts_dir=imported_root, _env_file=None).open_dataset()
    assert selected == ["customer"]
    assert store.manifest["dataset_type"] == "imported"
