"""Dataset round trips, idempotence, contracts and hidden access boundaries."""

import json
from pathlib import Path

import duckdb
import pytest
from pandas.testing import assert_frame_equal
from typer.testing import CliRunner

from optivoyage.cli import app
from optivoyage.config import config_hash
from optivoyage.data import DatasetStore, HiddenDataError, ensure_dataset, write_dataset
from optivoyage.data.store import CATALOG_TABLES
from optivoyage.twin.simulator import TwinOutput


def test_data_round_trip(tmp_path: Path, tiny_twin: TwinOutput) -> None:
    path = write_dataset(tiny_twin, tmp_path, generation_seconds=1.25)
    manifest_bytes = (path / "manifest.json").read_bytes()
    assert write_dataset(tiny_twin, tmp_path) == path
    assert (path / "manifest.json").read_bytes() == manifest_bytes
    store = DatasetStore.open(tmp_path, "tiny", allow_hidden=True)
    assert store.manifest["generation_seconds"] == 1.25
    counts = store.manifest["row_counts"]
    for group, frames in {
        "catalog": {n: getattr(tiny_twin.catalog, n) for n in CATALOG_TABLES},
        "observed": tiny_twin.observed,
        "hidden": tiny_twin.hidden,
    }.items():
        for name, original in frames.items():
            actual = store.hidden(name) if group == "hidden" else store.table(name)
            assert_frame_equal(actual, original)
            assert counts[group][name] == len(original)
    assert_frame_equal(store.catalog().products, tiny_twin.catalog.products)
    assert ensure_dataset(tiny_twin.config, tmp_path).path == path
    write_dataset(tiny_twin, tmp_path, overwrite=True, generation_seconds=2.5)
    assert json.loads((path / "manifest.json").read_text())["generation_seconds"] == 2.5


def test_data_leakage_guard(tmp_path: Path, tiny_twin: TwinOutput) -> None:
    write_dataset(tiny_twin, tmp_path)
    store = DatasetStore.open(tmp_path, config_hash(tiny_twin.config))
    with pytest.raises(HiddenDataError, match="hidden"):
        store.table("ground_truth_demand")
    with pytest.raises(HiddenDataError, match="allow_hidden=True"):
        store.hidden("ground_truth_demand")
    with store.duckdb() as connection:
        assert connection.execute("select count(*) from observed.bookings").fetchone()[0] == len(
            tiny_twin.observed["bookings"]
        )
        assert connection.execute("select count(*) from catalog.products").fetchone()[0] == len(
            tiny_twin.catalog.products
        )
        with pytest.raises(duckdb.CatalogException):
            connection.execute("select * from hidden.ground_truth_demand")
    allowed = DatasetStore.open(tmp_path, "tiny", allow_hidden=True)
    with allowed.duckdb() as connection:
        assert (
            connection.execute("select count(*) from hidden.ground_truth_demand").fetchone()[0] > 0
        )


def test_data_validation_and_incomplete(tmp_path: Path, tiny_twin: TwinOutput) -> None:
    path = write_dataset(tiny_twin, tmp_path)
    bookings = tiny_twin.observed["bookings"].copy()
    bookings.loc[0, "units"] = -1
    bookings.to_parquet(path / "observed/bookings.parquet", index=False)
    import pandera.errors

    with pytest.raises(pandera.errors.SchemaErrors):
        DatasetStore.open(tmp_path, "tiny").table("bookings")
    assert (
        DatasetStore.open(tmp_path, "tiny", validate=False).table("bookings").loc[0, "units"] == -1
    )
    (path / "observed/bookings.parquet").unlink()
    with pytest.raises(FileNotFoundError, match="incomplete"):
        DatasetStore.open(tmp_path, "tiny")
    write_dataset(tiny_twin, tmp_path)
    assert_frame_equal(
        DatasetStore.open(tmp_path, "tiny").table("bookings"), tiny_twin.observed["bookings"]
    )


def test_data_cli(tmp_path: Path) -> None:
    runner = CliRunner()
    for args in (
        ["data", "generate", "--preset", "tiny"],
        ["data", "info", "--preset", "tiny"],
        ["features", "build", "--preset", "tiny"],
    ):
        result = runner.invoke(app, [*args, "--root", str(tmp_path)])
        assert result.exit_code == 0, result.output + str(result.exception)
