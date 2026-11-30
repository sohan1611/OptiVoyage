"""Guided imports: templates, previews, row-level dry runs, safe uploads and atomic publication."""

import json
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from optivoyage.data.importing import PUBLIC_TABLES

URL = "/api/v1/imports"
type Upload = tuple[str, tuple[str, bytes, str]]


def _csv(frame: pd.DataFrame) -> bytes:
    return frame.to_csv(index=False, date_format="%Y-%m-%d").encode()


@pytest.fixture
def tables(client: TestClient) -> dict[str, pd.DataFrame]:
    store = client.app.state.planning_context.store  # type: ignore[attr-defined]
    return {name: store.table(name) for name in PUBLIC_TABLES}


def _uploads(tables: dict[str, pd.DataFrame]) -> list[Upload]:
    return [("files", (f"{name}.csv", _csv(frame), "text/csv")) for name, frame in tables.items()]


def _plan(client: TestClient, tables: dict[str, pd.DataFrame], **changes: object) -> str:
    config = client.app.state.planning_context.store.config  # type: ignore[attr-defined]
    plan: dict[str, object] = {
        "history_start": str(config.history_start),
        "as_of": str(config.as_of),
        "horizon_end": str(config.horizon_end),
        "tables": {name: {"files": [f"{name}.csv"]} for name in tables},
    }
    return json.dumps(plan | changes)


def test_schema_describes_every_table_from_the_contract(client: TestClient) -> None:
    body = client.get(f"{URL}/schema").json()
    tables = {table["name"]: table for table in body["tables"]}
    assert list(tables) == list(PUBLIC_TABLES)
    bookings = tables["bookings"]
    assert bookings["required"]
    assert bookings["group"] == "observed"
    assert bookings["keys"] == ["product_id", "booking_week", "stay_week"]
    columns = {column["name"]: column for column in bookings["columns"]}
    assert columns["units"] | {"rules": []} == {
        "name": "units",
        "type": "integer",
        "required": True,
        "unique": False,
        "unit": "units",
        "rules": [],
    }
    assert columns["avg_price"]["unit"] == "INR"
    assert columns["stay_week"]["unit"] == "ISO Monday week"
    assert not tables["fx_rates"]["required"]
    assert body["accepted_extensions"] == [".csv", ".parquet"]
    assert body["publish"]["available"] is True


def test_preview_suggests_table_and_column_mapping(
    client: TestClient, tables: dict[str, pd.DataFrame]
) -> None:
    frame = tables["bookings"].rename(columns={"units": "Units", "avg_price": "Avg Price"})
    response = client.post(
        f"{URL}/preview",
        files=[("files", ("export (1).csv", _csv(frame.head(50)), "text/csv"))],
    )
    assert response.status_code == 200, response.text
    (preview,) = response.json()["files"]
    assert preview["rows"] == 50
    assert preview["suggested_table"] == "bookings"
    assert preview["suggested_rename"]["Units"] == "units"
    assert preview["suggested_rename"]["Avg Price"] == "avg_price"
    assert len(preview["columns"][0]["samples"]) == 3


def test_dry_run_validates_without_storing(
    client: TestClient, tables: dict[str, pd.DataFrame], tmp_path: Path
) -> None:
    client.app.state.settings = client.app.state.settings.model_copy(  # type: ignore[attr-defined]
        update={"artifacts_dir": tmp_path}
    )
    response = client.post(
        f"{URL}/validate", data={"plan": _plan(client, tables)}, files=_uploads(tables)
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["valid"]
    assert body["errors"] == 0
    assert body["history_weeks"] >= 64
    assert {source["file"] for source in body["sources"]} == {f"{n}.csv" for n in tables}
    assert all("/" not in s["file"] and "\\" not in s["file"] for s in body["sources"])
    assert body["coverage"]
    assert not (tmp_path / "datasets").exists()


def test_dry_run_reports_example_rows(client: TestClient, tables: dict[str, pd.DataFrame]) -> None:
    bookings = tables["bookings"].astype({"units": "object"}).copy()
    bookings.loc[2, "units"] = "many"
    bookings.loc[4, "avg_price"] = -10.0
    bookings = pd.concat([bookings, bookings.iloc[[7]]], ignore_index=True)
    tables = tables | {"bookings": bookings}
    body = client.post(
        f"{URL}/validate", data={"plan": _plan(client, tables)}, files=_uploads(tables)
    ).json()
    assert not body["valid"]
    issues = {(issue["code"], issue["table"]): issue for issue in body["issues"]}
    assert issues[("type_errors", "bookings")]["rows"] == [3]
    assert issues[("negative_values", "bookings")]["rows"] == [5]
    assert issues[("duplicate_keys", "bookings")]["rows"] == [8, len(bookings)]


def test_dry_run_rejects_observations_after_as_of(
    client: TestClient, tables: dict[str, pd.DataFrame]
) -> None:
    config = client.app.state.planning_context.store.config  # type: ignore[attr-defined]
    early = (pd.Timestamp(config.as_of) - pd.Timedelta(weeks=20)).date()
    body = client.post(
        f"{URL}/validate",
        data={"plan": _plan(client, tables, as_of=str(early))},
        files=_uploads(tables),
    ).json()
    assert not body["valid"]
    assert any(
        issue["code"] == "date_coverage" and "after as_of" in issue["message"]
        for issue in body["issues"]
    )


@pytest.mark.parametrize(
    ("name", "status"),
    [("../bookings.csv", 422), ("data/bookings.csv", 422), ("bookings.txt", 415)],
)
def test_uploads_accept_plain_csv_or_parquet_names_only(
    client: TestClient, name: str, status: int
) -> None:
    response = client.post(f"{URL}/preview", files=[("files", (name, b"a\n1\n", "text/csv"))])
    assert response.status_code == status, response.text


def test_upload_limits_missing_files_and_bad_plans(
    client: TestClient, tables: dict[str, pd.DataFrame]
) -> None:
    files = _uploads(tables)
    missing = client.post(f"{URL}/validate", data={"plan": _plan(client, tables)}, files=files[:-1])
    assert missing.status_code == 422
    assert "trend_index.csv" in missing.json()["detail"]
    bad = client.post(f"{URL}/validate", data={"plan": '{"tables": {}}'}, files=files)
    assert bad.status_code == 422
    assert "as_of" in bad.json()["detail"]
    client.app.state.settings = client.app.state.settings.model_copy(  # type: ignore[attr-defined]
        update={"import_max_bytes": 1000}
    )
    assert client.post(f"{URL}/preview", files=files).status_code == 413


def test_publish_is_atomic_listed_and_never_replaces_content(
    client: TestClient, tables: dict[str, pd.DataFrame], tmp_path: Path
) -> None:
    client.headers["X-OptiVoyage-Demo-Role"] = "admin"
    client.app.state.settings = client.app.state.settings.model_copy(  # type: ignore[attr-defined]
        update={"artifacts_dir": tmp_path}
    )
    plan, files = _plan(client, tables), _uploads(tables)
    invalid = tables | {"bookings": tables["bookings"].assign(units=-1)}
    rejected = client.post(URL, data={"plan": plan, "name": "agency-q4"}, files=_uploads(invalid))
    assert rejected.status_code == 422
    assert not list((tmp_path / "datasets").glob("agency-q4*"))
    created = client.post(URL, data={"plan": plan, "name": "agency-q4"}, files=files)
    assert created.status_code == 201, created.text
    dataset = created.json()
    assert dataset["name"] == "agency-q4"
    assert not dataset["active"]
    assert "OPTIVOYAGE_DATASET=agency-q4" in dataset["activation"]
    assert dataset["rows"]["bookings"] == len(tables["bookings"])
    assert "\\" not in json.dumps(dataset["sources"])
    assert str(tmp_path) not in created.text
    again = client.post(URL, data={"plan": plan, "name": "agency-q4"}, files=files)
    assert again.status_code == 201
    assert again.json()["content_hash"] == dataset["content_hash"]
    changed = tables | {"bookings": tables["bookings"].iloc[:-1]}
    conflict = client.post(URL, data={"plan": plan, "name": "agency-q4"}, files=_uploads(changed))
    assert conflict.status_code == 409
    assert client.post(URL, data={"plan": plan, "name": "small"}, files=files).status_code == 422
    listed = client.get(f"{URL}/datasets").json()
    assert listed["active_dataset"] == "tiny"
    assert [item["name"] for item in listed["items"]] == ["agency-q4"]


def test_free_profile_validates_but_does_not_publish(
    client: TestClient, tables: dict[str, pd.DataFrame]
) -> None:
    client.headers["X-OptiVoyage-Demo-Role"] = "admin"
    state = client.app.state  # type: ignore[attr-defined]
    state.settings = state.settings.model_copy(update={"profile": "free"})
    capability = client.get("/api/v1/meta").json()["capabilities"]["import_publish"]
    assert capability["available"] is False
    assert capability["reason"]
    assert client.get(f"{URL}/schema").json()["publish"]["available"] is False
    plan, files = _plan(client, tables), _uploads(tables)
    assert client.post(f"{URL}/validate", data={"plan": plan}, files=files).json()["valid"]
    response = client.post(URL, data={"plan": plan, "name": "agency-q4"}, files=files)
    assert response.status_code == 403
    assert "does not store datasets" in response.json()["detail"]
    client.headers["X-OptiVoyage-Demo-Role"] = "analyst"
    denied = client.post(URL, data={"plan": plan, "name": "agency-q4"}, files=files)
    assert denied.status_code == 403
    assert "analyst role cannot publish" in denied.json()["detail"]
