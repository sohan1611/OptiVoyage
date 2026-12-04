"""Durable ordered plans, transactional audit records and portable migrations."""

import os
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from optivoyage.domain.time import deadline_status, order_deadline
from optivoyage_api.db import session as database_session
from optivoyage_api.db.models import AuditLog, Plan, PlanLine
from optivoyage_api.db.session import open_database, upgrade_database
from optivoyage_api.main import create_app
from optivoyage_api.schemas.models import PlanResponse
from optivoyage_api.services.plans import PlanCache
from optivoyage_api.settings import Settings


def test_plan_survives_restart_and_has_ordered_lines_and_audit(
    api_settings: Settings, tmp_path: Path
) -> None:
    settings = api_settings.model_copy(
        update={"database_url": f"sqlite:///{tmp_path / 'restart.db'}"}
    )
    application = create_app(settings)
    with TestClient(application) as client:
        response = client.post("/api/v1/plans", json={"budget": 50_000_000})
        assert response.status_code == 201
        plan = response.json()
        as_of = date.fromisoformat(client.get("/api/v1/meta").json()["dataset"]["as_of"])
        assert plan["as_of"] == plan["status_as_of"] == as_of.isoformat()
        assert plan["lines"]
        for line in plan["lines"]:
            deadline = order_deadline(date.fromisoformat(line["buy_by"]))
            assert line["order_deadline"] == deadline.isoformat()
            assert line["deadline_status"] == deadline_status(deadline, as_of)
        with Session(application.state.database) as session:
            header = session.get(Plan, plan["plan_id"])
            assert header is not None
            assert header.budget == 50_000_000
            assert header.method == plan["metrics"]["method"]
            assert header.spend == plan["metrics"]["spend"]
            lines = session.scalars(
                select(PlanLine)
                .where(PlanLine.plan_id == plan["plan_id"])
                .order_by(PlanLine.position)
            ).all()
            assert [line.position for line in lines] == list(range(len(plan["lines"])))
            assert [line.line for line in lines] == [
                {
                    key: value
                    for key, value in line.items()
                    if key not in {"order_deadline", "deadline_status"}
                }
                for line in plan["lines"]
            ]
            audits = session.scalars(
                select(AuditLog).where(AuditLog.entity_id == plan["plan_id"])
            ).all()
            assert len(audits) == 1
            assert audits[0].action == "create"
            assert audits[0].entity == "plan"
            assert audits[0].payload["lines"] == len(lines)
    restarted = create_app(settings)
    with TestClient(restarted) as client:
        assert not restarted.state.plan_cache._plans
        response = client.get(f"/api/v1/plans/{plan['plan_id']}")
        assert response.status_code == 200
        assert response.json() == plan
        assert plan["plan_id"] in restarted.state.plan_cache._plans
        later = date.fromisoformat(max(line["order_deadline"] for line in plan["lines"]))
        later += timedelta(days=1)
        cache = PlanCache(engine=restarted.state.database, status_as_of=later)
        saved = cache.get(plan["plan_id"])
        assert saved is not None
        assert saved.as_of == as_of
        assert saved.status_as_of == later
        assert all(line.deadline_status == "expired" for line in saved.lines)


def test_legacy_plan_without_solver_diagnostics(api_settings: Settings, tmp_path: Path) -> None:
    settings = api_settings.model_copy(update={"database_url": f"sqlite:///{tmp_path / 'old.db'}"})
    application = create_app(settings)
    with TestClient(application) as client:
        created = client.post("/api/v1/plans", json={"budget": 1}).json()
        without_explanations = PlanResponse.model_validate(
            {key: value for key, value in created.items() if key not in {"constraints", "excluded"}}
        )
        assert without_explanations.constraints == without_explanations.excluded == []
        assert without_explanations.solver.model_dump(mode="json") == created["solver"]
        with Session(application.state.database) as session, session.begin():
            plan = session.get(Plan, created["plan_id"])
            assert plan is not None
            plan.request = {**plan.request, "mode": "exact", "horizon_start": "2026-12-08"}
            plan.metrics = {
                key: value
                for key, value in plan.metrics.items()
                if key not in {"solver", "empty_reason", "constraints", "excluded"}
            }
            for key in ("include_offer_ids", "exclude_offer_ids", "locked_quantities"):
                plan.request = {name: value for name, value in plan.request.items() if name != key}
            plan.metrics.update(method="milp_cvar", expected_roi=0)

    with TestClient(create_app(settings)) as client:
        response = client.get(f"/api/v1/plans/{created['plan_id']}")
        assert response.status_code == 200, response.text
        plan = response.json()
        assert plan["solver"]["status"] == "feasible"
        assert plan["solver"]["gap"] is None
        assert plan["metrics"]["expected_roi"] is None
        assert plan["request"]["horizon_start"] == "2026-12-08"
        assert plan["empty_reason"] == "legacy_empty_plan"
        assert plan["constraints"] == plan["excluded"] == []
        assert plan["request"]["locked_quantities"] is None


def test_sqlite_migrations_are_repeatable(tmp_path: Path) -> None:
    engine = open_database(f"sqlite:///{tmp_path / 'migrations.db'}")
    try:
        upgrade_database(engine)
        inspector = inspect(engine)
        assert {
            "plans",
            "plan_lines",
            "audit_log",
            "users",
            "jobs",
            "job_keys",
            "alembic_version",
        } <= set(inspector.get_table_names())
        assert "ix_plan_lines_plan_id" in {
            index["name"] for index in inspector.get_indexes("plan_lines")
        }
        assert inspector.get_foreign_keys("plan_lines")[0]["referred_table"] == "plans"
    finally:
        engine.dispose()


@pytest.mark.postgres
@pytest.mark.skipif(
    not os.environ.get("OPTIVOYAGE_TEST_POSTGRES_URL"), reason="PostgreSQL test URL is unset"
)
def test_postgres_migrations() -> None:
    engine = open_database(os.environ["OPTIVOYAGE_TEST_POSTGRES_URL"])
    try:
        upgrade_database(engine)
        assert {"plans", "plan_lines", "audit_log", "users", "jobs", "job_keys"} <= set(
            inspect(engine).get_table_names()
        )
    finally:
        engine.dispose()


def test_postgres_connection_pool(monkeypatch: pytest.MonkeyPatch) -> None:
    create, upgrade = Mock(), Mock()
    monkeypatch.setattr(database_session, "create_engine", create)
    monkeypatch.setattr(database_session, "upgrade_database", upgrade)
    engine = open_database("postgresql://postgres@example-pooler.invalid/postgres?sslmode=require")
    assert engine is create.return_value
    assert create.call_args.args[0].drivername == "postgresql+psycopg"
    assert create.call_args.args[0].query["sslmode"] == "require"
    assert create.call_args.kwargs == {
        "pool_size": 2,
        "max_overflow": 1,
        "pool_pre_ping": True,
        "pool_recycle": 240,
        "connect_args": {"connect_timeout": 15, "prepare_threshold": None},
        "hide_parameters": True,
    }
    upgrade.assert_called_once_with(engine)
