"""Identity, roles, tenant isolation, procurement approvals and the append-only audit trail."""

import ast
import inspect
import threading
from collections.abc import Iterator
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from optivoyage_api.errors import ProblemError
from optivoyage_api.main import create_app
from optivoyage_api.routers import orders as orders_router
from optivoyage_api.schemas.analytics import JobKind
from optivoyage_api.security import identity
from optivoyage_api.security.identity import Principal, digest
from optivoyage_api.services import orders as orders_service
from optivoyage_api.services.jobs import JobManager
from optivoyage_api.settings import AuthToken, Settings

API = "/api/v1"
TOKENS = {
    "acme-buyer": ("acme", "asha", "buyer"),
    "acme-approver": ("acme", "ravi", "approver"),
    "acme-admin": ("acme", "meera", "admin"),
    "globex-buyer": ("globex", "lee", "buyer"),
}


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def role(name: str) -> dict[str, str]:
    return {"X-OptiVoyage-Demo-Role": name}


@pytest.fixture
def tenants(api_settings: Settings) -> Iterator[TestClient]:
    settings = api_settings.model_copy(
        update={
            "auth_mode": "token",
            "auth_tokens": [
                AuthToken(tenant=t, user=u, role=r, token_sha256=digest(token))  # type: ignore[arg-type]
                for token, (t, u, r) in TOKENS.items()
            ],
            "approval_threshold_inr": 1.0,
        }
    )
    with TestClient(create_app(settings)) as client:
        yield client


def plan_id(client: TestClient, headers: dict[str, str] | None = None) -> str:
    response = client.post(f"{API}/plans", json={"budget": 50_000_000}, headers=headers)
    assert response.status_code == 201, response.text
    return str(response.json()["plan_id"])


def ignore_quote_expiry(client: TestClient) -> None:
    """Plans can include offers that lapse before the as-of week; these tests are not about that."""
    client.app.state.orders.as_of_week = date(2000, 1, 3)  # type: ignore[attr-defined]


def test_demo_identity_and_role_permissions(client: TestClient) -> None:
    me = client.get(f"{API}/me").json()
    assert (me["tenant"], me["user"], me["role"], me["auth_mode"]) == (
        "demo",
        "demo-buyer",
        "buyer",
        "off",
    )
    assert "order:approve" not in me["permissions"]
    assert not me["signed_in"]
    assert me["demo_identity"]
    assert me["email"] is None
    approver = client.get(f"{API}/me", headers=role("approver")).json()
    assert approver["user"] == "demo-approver"
    assert approver["permissions"] == ["audit:read", "order:approve", "read"]
    assert client.get(f"{API}/me", headers=role("owner")).status_code == 400
    denied = client.post(f"{API}/plans", json={"budget": 1}, headers=role("approver"))
    assert denied.status_code == 403
    assert "approver role cannot create plans" in denied.json()["detail"]
    created = plan_id(client, role("analyst"))
    session = client.post(
        f"{API}/sim/sessions", json={"plan_id": created, "seed": 7}, headers=role("analyst")
    )
    assert session.status_code == 403
    assert client.get(f"{API}/audit").status_code == 403


def test_token_mode_requires_a_valid_token(tenants: TestClient) -> None:
    missing = tenants.get(f"{API}/meta")
    assert missing.status_code == 401
    assert missing.headers["www-authenticate"] == "Bearer"
    assert tenants.get(f"{API}/meta", headers=bearer("guess")).status_code == 401
    assert tenants.get(f"{API}/meta", headers=role("admin")).status_code == 401
    assert tenants.get(f"{API}/health").status_code == 200
    assert tenants.get(f"{API}/ready").status_code == 200
    me = tenants.get(f"{API}/me", headers=bearer("acme-approver")).json()
    assert (me["tenant"], me["user"], me["role"]) == ("acme", "ravi", "approver")
    assert me["signed_in"]
    assert not me["demo_identity"]
    assert me["email"] is None


def test_tenants_cannot_see_each_others_records(tenants: TestClient) -> None:
    acme, globex = bearer("acme-buyer"), bearer("globex-buyer")
    plan = plan_id(tenants, acme)
    assert tenants.get(f"{API}/plans/{plan}", headers=acme).status_code == 200
    assert tenants.get(f"{API}/plans/{plan}", headers=globex).status_code == 404
    financials = tenants.get(f"{API}/plans/{plan}/financials", headers=globex)
    assert financials.status_code == 404
    assert financials.headers["content-type"] == "application/problem+json"
    calendar = tenants.get(f"{API}/calendar", params={"plan_id": plan}, headers=globex)
    assert calendar.status_code == 404
    assert calendar.json()["detail"] == financials.json()["detail"] == f"Unknown plan: {plan}"
    for extension in ("pdf", "xlsx"):
        report = tenants.get(f"{API}/plans/{plan}/report.{extension}", headers=globex)
        assert report.status_code == 404
        assert report.headers["content-type"] == "application/problem+json"
        assert report.json()["detail"] == f"Unknown plan: {plan}"
    other = tenants.post(f"{API}/sim/sessions", json={"plan_id": plan, "seed": 7}, headers=globex)
    assert other.status_code == 404
    session = tenants.post(f"{API}/sim/sessions", json={"plan_id": plan, "seed": 7}, headers=acme)
    assert session.status_code in {200, 201}, session.text
    session_id = session.json()["session_id"]
    assert tenants.get(f"{API}/sim/sessions/{session_id}", headers=globex).status_code == 404
    drafts = tenants.post(f"{API}/orders", json={"plan_id": plan}, headers=acme).json()["items"]
    assert tenants.get(f"{API}/orders", headers=globex).json()["items"] == []
    assert tenants.get(f"{API}/orders/{drafts[0]['order_id']}", headers=globex).status_code == 404
    approve = tenants.post(
        f"{API}/orders/{drafts[0]['order_id']}/approve", json={}, headers=bearer("acme-approver")
    )
    assert approve.status_code == 409
    trail = tenants.get(f"{API}/audit", headers=bearer("acme-approver")).json()
    assert trail["verified"] is True
    assert trail["items"]
    assert {item["actor"] for item in trail["items"]} == {"asha"}


def test_jobs_are_isolated_and_quota_limited() -> None:
    manager = JobManager(workers=2, ttl_seconds=60, queue_capacity=4, max_active_per_tenant=1)
    release = threading.Event()

    def work(progress: object) -> object:
        release.wait(5)
        return lambda: ("plan", "p1")

    acme = identity.use(Principal("acme", "asha", "buyer", "token"))
    try:
        accepted = manager.submit(JobKind.FRONTIER, work)  # type: ignore[arg-type]
        with pytest.raises(ProblemError) as quota:
            manager.submit(JobKind.FRONTIER, work)  # type: ignore[arg-type]
        assert quota.value.status == 429
    finally:
        identity.reset(acme)
    globex = identity.use(Principal("globex", "lee", "buyer", "token"))
    try:
        with pytest.raises(ProblemError) as hidden:
            manager.get(accepted.job_id)
        assert hidden.value.status == 404
        manager.submit(JobKind.FRONTIER, work)  # type: ignore[arg-type]
    finally:
        identity.reset(globex)
        release.set()
        manager.close()


def test_orders_follow_threshold_approval_and_separation_of_duties(client: TestClient) -> None:
    ignore_quote_expiry(client)
    orders = client.app.state.orders  # type: ignore[attr-defined]
    plan = plan_id(client)
    drafted = client.post(
        f"{API}/orders", json={"plan_id": plan}, headers={"Idempotency-Key": "draft-1"}
    )
    assert drafted.status_code == 201, drafted.text
    items = drafted.json()["items"]
    assert len({item["supplier_id"] for item in items}) == len(items)
    assert all(item["state"] == "draft" and item["created_by"] == "demo-buyer" for item in items)
    assert sum(item["total_inr"] for item in items) == pytest.approx(
        client.get(f"{API}/plans/{plan}").json()["metrics"]["spend"], rel=1e-6
    )
    replay = client.post(
        f"{API}/orders", json={"plan_id": plan}, headers={"Idempotency-Key": "draft-1"}
    )
    assert replay.status_code == 200
    assert [i["order_id"] for i in replay.json()["items"]] == [i["order_id"] for i in items]
    other_plan = plan_id(client)
    reused = client.post(
        f"{API}/orders", json={"plan_id": other_plan}, headers={"Idempotency-Key": "draft-1"}
    )
    assert reused.status_code == 409

    small, large = (
        min(items, key=lambda i: i["total_inr"]),
        max(items, key=lambda i: i["total_inr"]),
    )
    orders.threshold = small["total_inr"] + 1
    # The threshold is captured when an order is drafted; redraft under the new threshold.
    items = client.post(f"{API}/orders", json={"plan_id": plan}).json()["items"]
    small = next(i for i in items if i["supplier_id"] == small["supplier_id"])
    large = next(i for i in items if i["supplier_id"] == large["supplier_id"])
    automatic = client.post(f"{API}/orders/{small['order_id']}/submit", json={}).json()
    assert automatic["state"] == "approved"
    assert automatic["decided_by"].startswith("automatic")
    assert "submission is disabled" in automatic["supplier_submission"]

    stale = client.post(f"{API}/orders/{large['order_id']}/submit", json={"expected_version": 9})
    assert stale.status_code == 409
    pending = client.post(f"{API}/orders/{large['order_id']}/submit", json={"expected_version": 1})
    assert pending.json()["state"] == "pending_approval"
    assert pending.json()["requires_approval"] is True
    order_url = f"{API}/orders/{large['order_id']}"
    assert client.post(f"{order_url}/approve", json={}).status_code == 403
    approved = client.post(f"{order_url}/approve", json={}, headers=role("admin")).json()
    assert (approved["state"], approved["decided_by"]) == ("approved", "demo-admin")


def test_drafter_cannot_approve_and_rejection_needs_a_reason(client: TestClient) -> None:
    ignore_quote_expiry(client)
    orders = client.app.state.orders  # type: ignore[attr-defined]
    orders.threshold = 1.0
    admin = role("admin")
    plan = plan_id(client, admin)
    order = client.post(f"{API}/orders", json={"plan_id": plan}, headers=admin).json()["items"][0]
    url = f"{API}/orders/{order['order_id']}"
    assert client.post(f"{url}/submit", json={}, headers=admin).json()["state"] == (
        "pending_approval"
    )
    own = client.post(f"{url}/approve", json={}, headers=admin)
    assert own.status_code == 403
    assert own.json()["title"] == "Separation of duties"
    assert client.post(f"{url}/reject", json={}, headers=role("approver")).status_code == 422
    rejected = client.post(
        f"{url}/reject", json={"note": "Over the destination cap"}, headers=role("approver")
    ).json()
    assert (rejected["state"], rejected["decided_by"]) == ("rejected", "demo-approver")
    assert client.post(f"{url}/cancel", json={}, headers=admin).status_code == 409

    second = client.post(f"{API}/orders", json={"plan_id": plan}, headers=admin).json()["items"][0]
    url = f"{API}/orders/{second['order_id']}"
    client.post(f"{url}/submit", json={}, headers=admin)
    approved = client.post(f"{url}/approve", json={"note": "OK"}, headers=role("approver")).json()
    assert (approved["state"], approved["decided_by"], approved["version"]) == (
        "approved",
        "demo-approver",
        3,
    )
    history = client.get(
        f"{API}/audit", params={"entity_id": second["order_id"]}, headers=role("approver")
    ).json()
    assert [item["action"] for item in history["items"]] == ["approve", "submit", "draft"]
    assert [item["actor"] for item in history["items"]] == [
        "demo-approver",
        "demo-admin",
        "demo-admin",
    ]
    assert history["verified"] is True


def test_expired_quotes_block_submission(client: TestClient) -> None:
    orders = client.app.state.orders  # type: ignore[attr-defined]
    order = client.post(f"{API}/orders", json={"plan_id": plan_id(client)}).json()["items"][0]
    orders.as_of_week = date(2100, 1, 4)
    response = client.post(f"{API}/orders/{order['order_id']}/submit", json={})
    assert response.status_code == 409
    assert response.json()["title"] == "Quote expired"
    assert all(
        not line["quote_valid"]
        for line in client.get(f"{API}/orders/{order['order_id']}").json()["lines"]
    )


def test_expired_plan_draft_and_pending_order_cannot_be_ordered(client: TestClient) -> None:
    orders = client.app.state.orders
    ignore_quote_expiry(client)
    orders.threshold = 1.0
    plan = plan_id(client)
    drafts = client.post(f"{API}/orders", json={"plan_id": plan}).json()["items"]
    pending_url = f"{API}/orders/{drafts[0]['order_id']}"
    assert client.post(pending_url + "/submit", json={}).json()["state"] == "pending_approval"
    orders.as_of = orders.as_of_week = date(2100, 1, 4)
    expired = client.post(f"{API}/orders", json={"plan_id": plan}).json()["items"][0]
    assert all(
        line["deadline_status"] == "expired" and not line["quote_valid"]
        for line in expired["lines"]
    )
    rejected_submit = client.post(f"{API}/orders/{expired['order_id']}/submit", json={})
    rejected_approval = client.post(pending_url + "/approve", json={}, headers=role("approver"))
    for response in (rejected_submit, rejected_approval):
        assert response.status_code == 409
        assert response.json()["title"] == "Quote expired"
    assert client.get(pending_url).json()["state"] == "pending_approval"


def test_order_submit_and_approve_replay_and_cancel_rules(client: TestClient) -> None:
    ignore_quote_expiry(client)
    client.app.state.orders.threshold = 1.0
    items = client.post(f"{API}/orders", json={"plan_id": plan_id(client)}).json()["items"]
    first, second = (f"{API}/orders/{order['order_id']}" for order in items[:2])
    submit_key = {"Idempotency-Key": "submit"}
    submit = {"expected_version": 1}
    submitted = client.post(first + "/submit", json=submit, headers=submit_key)
    assert submitted.status_code == 200
    assert submitted.json()["state"] == "pending_approval"
    approver = {**role("approver"), "Idempotency-Key": "approve"}
    approve = {"expected_version": 2, "note": "Approved for simulation"}
    approved = client.post(first + "/approve", json=approve, headers=approver)
    assert approved.status_code == 200
    assert approved.json()["state"] == "approved"
    assert client.post(first + "/approve", json=approve, headers=approver).json() == approved.json()
    assert (
        client.post(first + "/submit", json=submit, headers=submit_key).json() == submitted.json()
    )
    assert client.post(first + "/submit", json={}, headers=submit_key).status_code == 409
    assert client.post(first + "/cancel", json={}).status_code == 409
    assert client.get(first).json()["version"] == 3
    assert client.post(second + "/submit", json=submit).json()["state"] == "pending_approval"
    assert (
        client.post(second + "/cancel", json={"expected_version": 2}).json()["state"] == "canceled"
    )
    assert client.post(second + "/approve", json={}, headers=role("approver")).status_code == 409
    events = client.get(
        f"{API}/audit", headers=role("approver"), params={"entity_id": items[0]["order_id"]}
    ).json()["items"]
    assert [row["action"] for row in events] == ["approve", "submit", "draft"]


def test_order_path_has_no_outbound_client() -> None:
    forbidden = {
        "http",
        "httpx",
        "requests",
        "urllib",
        "urllib3",
        "aiohttp",
        "socket",
        "subprocess",
    }
    for module in (orders_router, orders_service):
        imports = set()
        for node in ast.walk(ast.parse(inspect.getsource(module))):
            if isinstance(node, ast.Import):
                imports.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.add(node.module.split(".")[0])
        assert imports.isdisjoint(forbidden)


def test_audit_log_is_append_only(client: TestClient) -> None:
    plan_id(client)
    engine = client.app.state.database  # type: ignore[attr-defined]
    for statement in ("UPDATE audit_log SET actor = 'mallory'", "DELETE FROM audit_log"):
        with pytest.raises(DBAPIError, match="append-only"), engine.begin() as connection:
            connection.execute(text(statement))
    trail = client.get(f"{API}/audit", headers=role("admin")).json()
    assert trail["verified"] is True
    assert trail["items"][0]["hash"]
