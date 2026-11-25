"""Observable CSV/Parquet imports, diagnostics and planning/training equivalence."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml
from pandas.testing import assert_frame_equal
from typer.testing import CliRunner

from optivoyage.cli import app
from optivoyage.contracts import validate
from optivoyage.data import DatasetStore, HiddenDataError, write_dataset
from optivoyage.data.importing import PUBLIC_TABLES, import_dataset, validate_mapping
from optivoyage.data.store import CATALOG_TABLES
from optivoyage.twin.simulator import TwinOutput


def export_mapping(tables: dict[str, pd.DataFrame], directory: Path) -> Path:
    """Export canonical frames as renamed CSVs with day-first dates and paise prices."""
    directory.mkdir(parents=True, exist_ok=True)
    mappings: dict[str, object] = {}
    for name, original in tables.items():
        frame = original.copy()
        formats: dict[str, str] = {}
        for column in frame:
            if pd.api.types.is_datetime64_any_dtype(frame[column]):
                frame[column] = frame[column].dt.strftime("%d/%m/%Y")
                formats[column] = "%d/%m/%Y"
        scale: dict[str, float] = {}
        if name == "bookings":
            frame["avg_price"] *= 100
            scale["avg_price"] = 0.01
        value_maps: dict[str, dict[str, str]] = {}
        if name == "products":
            frame["kind"] = frame["kind"].map({"hotel_room": "HOTEL", "flight_block": "AIR"})
            value_maps["kind"] = {"HOTEL": "hotel_room", "AIR": "flight_block"}
        renamed = {column: f"input_{column}" for column in frame}
        frame.rename(columns=renamed).to_csv(directory / f"{name}.csv", index=False)
        mappings[name] = {
            "source": f"{name}.csv",
            "rename": {v: k for k, v in renamed.items()},
            "date_formats": formats,
            "scale": scale,
            "value_maps": value_maps,
        }
    mapping = {
        "version": 1,
        "history_start": "2025-01-06",
        "as_of": "2026-11-20",
        "horizon_end": "2027-03-29",
        "seed": 7,
        "tables": mappings,
    }
    path = directory / "mapping.yaml"
    path.write_text(yaml.safe_dump(mapping), encoding="utf-8")
    return path


@pytest.fixture
def mapped(tmp_path: Path, valid_tables: dict[str, pd.DataFrame]) -> Path:
    return export_mapping({name: valid_tables[name] for name in PUBLIC_TABLES}, tmp_path / "source")


def test_mapping_roundtrip_and_cli(
    mapped: Path, tmp_path: Path, valid_tables: dict[str, pd.DataFrame]
) -> None:
    report = validate_mapping(mapped)
    assert report.valid, report.issues
    assert report.coverage
    runner = CliRunner()
    result = runner.invoke(app, ["data", "validate", "--mapping", str(mapped)])
    assert result.exit_code == 0, result.output
    assert "history_length" in result.output
    result = runner.invoke(
        app,
        ["data", "import", "--mapping", str(mapped), "--name", "external", "--root", str(tmp_path)],
    )
    assert result.exit_code == 0, result.output
    store = DatasetStore.open(tmp_path, "external")
    assert not (store.path / "hidden").exists()
    for name in PUBLIC_TABLES:
        assert_frame_equal(
            store.table(name), validate(name, valid_tables[name]), check_exact=False, rtol=1e-12
        )
    assert import_dataset(mapped, "external", tmp_path).manifest == store.manifest
    assert len(str(store.manifest["content_hash"])) == 64
    assert store.manifest["provenance"]["sources"]["bookings"][0]["sha256"]
    with pytest.raises(HiddenDataError, match="synthetic-only"):
        DatasetStore.open(tmp_path, "external", allow_hidden=True).hidden("product_params")
    with DatasetStore.open(tmp_path, "external", allow_hidden=True).duckdb() as sql:
        assert sql.execute("select count(*) from observed.bookings").fetchone()[0] == 1
    result = runner.invoke(app, ["data", "list", "--root", str(tmp_path)])
    assert result.exit_code == 0
    assert all(name in result.output for name in ("tiny", "small", "full", "external"))
    (store.path / "observed/bookings.parquet").unlink()
    with pytest.raises(FileNotFoundError, match="incomplete"):
        DatasetStore.open(tmp_path, "external")


@pytest.mark.parametrize(
    ("fault", "code", "valid"),
    [
        ("missing", "missing_columns", False),
        ("extra", "extra_columns", True),
        ("type", "type_errors", False),
        ("fraction", "type_errors", False),
        ("null", "required_nulls", False),
        ("duplicate", "duplicate_keys", False),
        ("negative_quantity", "negative_values", False),
        ("negative_price", "negative_values", False),
        ("dangling", "foreign_keys", False),
        ("date", "type_errors", False),
        ("weekday", "contract", False),
        ("future", "date_coverage", False),
    ],
)
def test_validation_error_classes(mapped: Path, fault: str, code: str, valid: bool) -> None:
    path = mapped.parent / "bookings.csv"
    frame = pd.read_csv(path, dtype=str)
    if fault == "missing":
        frame = frame.drop(columns="input_units")
    elif fault == "extra":
        frame["irrelevant"] = "ignored"
    elif fault in {"type", "fraction", "null", "negative_quantity"}:
        frame.loc[0, "input_units"] = {
            "type": "broken",
            "fraction": "1.5",
            "null": None,
            "negative_quantity": "-1",
        }[fault]
    elif fault == "negative_price":
        frame.loc[0, "input_avg_price"] = "-1"
    elif fault == "duplicate":
        frame = pd.concat([frame, frame], ignore_index=True)
    elif fault == "dangling":
        frame.loc[0, "input_product_id"] = "unknown-product"
    else:
        frame.loc[0, "input_booking_week"] = {
            "date": "not-a-date",
            "weekday": "17/11/2026",
            "future": "23/11/2026",
        }[fault]
    frame.to_csv(path, index=False)
    report = validate_mapping(mapped)
    assert report.valid is valid, report.issues
    assert code in {issue.code for issue in report.issues}
    result = CliRunner().invoke(app, ["data", "validate", "--mapping", str(mapped)])
    assert result.exit_code == (0 if valid else 1), result.output + str(result.exception)


def test_keys_references_and_history(mapped: Path) -> None:
    products = mapped.parent / "products.csv"
    frame = pd.read_csv(products)
    frame.loc[1, "input_product_id"] = frame.loc[0, "input_product_id"]
    frame.loc[0, "input_supplier_id"] = "missing-supplier"
    frame.to_csv(products, index=False)
    mapping = yaml.safe_load(mapped.read_text())
    mapping["history_start"] = "2026-06-01"
    mapped.write_text(yaml.safe_dump(mapping))
    report = validate_mapping(mapped)
    assert not report.valid
    assert {"duplicate_keys", "foreign_keys", "history_length"} <= {
        issue.code for issue in report.issues
    }


def test_parquet_globs_constants_and_immutability(mapped: Path, tmp_path: Path) -> None:
    mapping = yaml.safe_load(mapped.read_text())
    frame = pd.read_csv(mapped.parent / "products.csv")
    frame = frame.drop(columns="input_min_units")
    frame.iloc[:5].to_parquet(mapped.parent / "products-1.parquet", index=False)
    frame.iloc[5:].to_parquet(mapped.parent / "products-2.parquet", index=False)
    spec = mapping["tables"]["products"]
    spec["source"] = "products-*.parquet"
    del spec["rename"]["input_min_units"]
    spec["constants"] = {"min_units": 0}
    mapped.write_text(yaml.safe_dump(mapping))
    store = import_dataset(mapped, "parquet-data", tmp_path)
    assert store.table("products")["min_units"].eq(0).all()
    assert len(store.manifest["provenance"]["sources"]["products"]) == 2
    path = mapped.parent / "bookings.csv"
    frame = pd.read_csv(path)
    frame.loc[0, "input_units"] += 1
    frame.to_csv(path, index=False)
    with pytest.raises(FileExistsError, match="new name"):
        import_dataset(mapped, "parquet-data", tmp_path)
    assert (
        import_dataset(mapped, "new-content", tmp_path).manifest["content_hash"]
        != store.manifest["content_hash"]
    )


def test_optional_tables_and_invalid_sources(mapped: Path, tmp_path: Path) -> None:
    mapping = yaml.safe_load(mapped.read_text())
    for name in ("calendar_events", "cancellations", "searches", "trend_index", "fx_rates"):
        del mapping["tables"][name]
    mapped.write_text(yaml.safe_dump(mapping))
    store = import_dataset(mapped, "minimal", tmp_path)
    assert store.table("searches").empty
    mapping["tables"]["bookings"]["source"] = "missing-*.csv"
    mapped.write_text(yaml.safe_dump(mapping))
    report = validate_mapping(mapped)
    assert not report.valid
    assert "source" in {issue.code for issue in report.issues}
    mapping["tables"]["ground_truth_demand"] = {"source": "never-read.csv"}
    mapped.write_text(yaml.safe_dump(mapping))
    assert not validate_mapping(mapped).valid
    mapped.write_text("tables: [broken")
    assert not validate_mapping(mapped).valid


def test_timezone_dates_are_diagnostics(mapped: Path) -> None:
    mapping = yaml.safe_load(mapped.read_text())
    frame = pd.read_csv(mapped.parent / "bookings.csv")
    frame["input_booking_week"] = pd.to_datetime(
        frame["input_booking_week"], format="%d/%m/%Y", utc=True
    )
    frame.to_parquet(mapped.parent / "zoned.parquet", index=False)
    mapping["tables"]["bookings"]["source"] = "zoned.parquet"
    mapped.write_text(yaml.safe_dump(mapping))
    report = validate_mapping(mapped)
    assert not report.valid
    assert "type_errors" in {issue.code for issue in report.issues}


def test_int64_counts_preserve_large_values(mapped: Path, tmp_path: Path) -> None:
    path = mapped.parent / "bookings.csv"
    frame = pd.read_csv(path, dtype=str)
    frame.loc[0, "input_units"] = str(2**53 + 1)
    frame.to_csv(path, index=False)
    store = import_dataset(mapped, "large-counts", tmp_path)
    assert store.table("bookings").loc[0, "units"] == 2**53 + 1


@pytest.mark.parametrize(
    "fault", ["missing_table", "bad_scale", "bad_date_mapping", "unknown_option", "lead_limit"]
)
def test_mapping_configuration_errors(mapped: Path, fault: str) -> None:
    mapping = yaml.safe_load(mapped.read_text())
    if fault == "missing_table":
        del mapping["tables"]["products"]
    elif fault == "bad_scale":
        mapping["tables"]["bookings"]["scale"] = {"avg_price": -1}
    elif fault == "bad_date_mapping":
        mapping["tables"]["bookings"]["date_formats"]["units"] = "%Y"
    elif fault == "unknown_option":
        mapping["tables"]["bookings"]["unknown"] = True
    else:
        mapping["max_lead_weeks"] = 1
        frame = pd.read_csv(mapped.parent / "bookings.csv")
        frame.loc[0, "input_booking_week"] = "02/11/2026"
        frame.to_csv(mapped.parent / "bookings.csv", index=False)
    mapped.write_text(yaml.safe_dump(mapping))
    report = validate_mapping(mapped)
    assert not report.valid


def test_failed_publication_cleans_staging(
    mapped: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_write(*args: object, **kwargs: object) -> None:
        raise OSError("Write interrupted")

    monkeypatch.setattr(pd.DataFrame, "to_parquet", fail_write)
    with pytest.raises(OSError, match="interrupted"):
        import_dataset(mapped, "incomplete", tmp_path)
    assert list((tmp_path / "datasets").iterdir()) == []


def test_bootstrap_dataset_selection_errors(tmp_path: Path) -> None:
    runner = CliRunner()
    for selection in (["--dataset", "missing"], ["--dataset", "external", "--preset", "tiny"]):
        result = runner.invoke(app, ["bootstrap", *selection, "--root", str(tmp_path)])
        assert result.exit_code != 0
    assert not (tmp_path / "datasets").exists()


@pytest.mark.parametrize("name", ["../escape", "tiny", "full", "abcdef123456", "Upper", "", "a/b"])
def test_invalid_names(mapped: Path, tmp_path: Path, name: str) -> None:
    with pytest.raises(ValueError, match="name"):
        import_dataset(mapped, name, tmp_path)


@pytest.mark.slow
def test_tiny_import_bootstrap_plan_backtest_equivalence(
    tmp_path: Path, tiny_twin: TwinOutput, monkeypatch: pytest.MonkeyPatch
) -> None:
    from optivoyage.backtest import BacktestRequest, run_backtest, supported_seasons
    from optivoyage.backtest.models import StrategyId
    from optivoyage.demand import registry
    from optivoyage.demand.lgbm import LightGBMQuantileForecaster
    from optivoyage.features.modeling import build_modeling_table
    from optivoyage.pipeline.planning import PlanningContext, PlanParameters

    tables = {
        name: getattr(tiny_twin.catalog, name) for name in CATALOG_TABLES
    } | tiny_twin.observed
    mapping = export_mapping(tables, tmp_path / "sources")
    assert validate_mapping(mapping).valid
    imported = import_dataset(mapping, "customer", tmp_path)
    write_dataset(tiny_twin, tmp_path)
    preset = DatasetStore.open(tmp_path, "tiny")
    original_train = registry.train_and_save

    def portable_train(store: DatasetStore) -> LightGBMQuantileForecaster:
        return original_train(
            store,
            model_options={
                "backend": "fourier",
                "n_jobs": 1,
                "num_boost_round": 80,
                "early_stopping_rounds": 20,
            },
        )

    monkeypatch.setattr(registry, "train_and_save", portable_train)
    runner = CliRunner()
    for selection in (["--preset", "tiny"], ["--dataset", "customer"]):
        result = runner.invoke(app, ["bootstrap", *selection, "--root", str(tmp_path)])
        assert result.exit_code == 0, result.output + str(result.exception)
    assert registry.load_latest(imported) is not None
    features = [build_modeling_table(store) for store in (preset, imported)]
    assert_frame_equal(
        features[0].frame, features[1].frame, check_exact=False, rtol=1e-10, atol=1e-10
    )
    contexts = [PlanningContext.build(store, forecaster="lightgbm") for store in (preset, imported)]
    plans = [context.make_plan(PlanParameters(1_000_000)) for context in contexts]
    assert [line.line_id for line in plans[0].lines] == [line.line_id for line in plans[1].lines]
    assert [line.quantity for line in plans[0].lines] == [line.quantity for line in plans[1].lines]
    np.testing.assert_allclose(
        [plans[0].metrics.spend, plans[0].metrics.expected_profit],
        [plans[1].metrics.spend, plans[1].metrics.expected_profit],
        rtol=1e-8,
        atol=1e-6,
    )
    request = BacktestRequest(
        budget=1_000_000,
        seed=7,
        seasons=supported_seasons(preset)[:1],
        strategies=(StrategyId.NAIVE_LAST_YEAR, StrategyId.NEWSVENDOR_GREEDY),
    )
    reports = [run_backtest(store, request) for store in (preset, imported)]
    for expected, actual in zip(reports[0].results, reports[1].results, strict=True):
        assert expected.strategy == actual.strategy
        assert actual.realized_profit == pytest.approx(expected.realized_profit, rel=1e-8, abs=1e-6)
        assert actual.spend == pytest.approx(expected.spend, rel=1e-8, abs=1e-6)
        assert actual.cvar_95 == pytest.approx(expected.cvar_95, rel=1e-8, abs=1e-6)
    manifest = json.loads((imported.path / "manifest.json").read_text())
    assert set(manifest["row_counts"]) == {"catalog", "observed"}
