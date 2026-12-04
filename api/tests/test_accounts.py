"""Built-in account workflows, tenant boundaries and credential protection."""

from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from optivoyage_api.backup import export_database, restore_database
from optivoyage_api.db.models import User
from optivoyage_api.db.session import open_database
from optivoyage_api.main import create_app
from optivoyage_api.schemas.m4 import BacktestReport, BacktestRequest
from optivoyage_api.security import identity
from optivoyage_api.security.google import GOOGLE_JWKS_URL
from optivoyage_api.security.identity import Principal
from optivoyage_api.services import accounts as account_service
from optivoyage_api.settings import Settings

API = "/api/v1"
SIGNING_KEY = "test-signing-key" * 3
ORIGINAL = "Umbrella-Reading-297"
REPLACEMENT = "Crimson-Mandolin-316"
WRONG = "Pajamas-Blackbird-751"


@pytest.fixture
def config(api_settings: Settings, tmp_path: Path) -> Settings:
    return api_settings.model_copy(
        update={
            "auth_mode": "accounts",
            "auth_secret": SecretStr(SIGNING_KEY),
            "database_url": f"sqlite:///{tmp_path / 'accounts.db'}",
        }
    )


@pytest.fixture
def accounts(config: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(config)) as client:
        yield client


def register(client: TestClient, email: str) -> dict[str, object]:
    result = client.post(f"{API}/auth/register", json={"email": email, "password": ORIGINAL})
    assert result.status_code == 201, result.text
    assert result.headers["cache-control"] == "no-store"
    return result.json()


def login(client: TestClient, email: str, password: str = ORIGINAL) -> dict[str, object]:
    result = client.post(f"{API}/auth/login", json={"email": email, "password": password})
    assert result.status_code == 200, result.text
    assert result.headers["cache-control"] == "no-store"
    return result.json()


def bearer(token: object) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_register_login_me_and_demo(accounts: TestClient) -> None:
    demo = accounts.get(f"{API}/me", headers={"X-OptiVoyage-Demo-Role": "approver"}).json()
    assert demo["auth_mode"] == "accounts"
    assert (demo["tenant"], demo["role"], demo["email"]) == ("demo", "approver", None)
    assert demo["demo_identity"]
    assert not demo["signed_in"]
    assert demo["sign_in_methods"] == []
    cap = accounts.get(f"{API}/meta").json()["capabilities"]["accounts"]
    assert cap["available"]
    assert cap["signup_available"]
    assert not cap["google_available"]
    assert cap["google_client_id"] is None

    created = register(accounts, "  Asha@Example.COM ")
    assert set(created) == {"user", "expires_at", "access_token"}
    user = created["user"]
    assert isinstance(user, dict)
    assert user["email"] == "asha@example.com"
    assert user["tenant"] == f"user-{UUID(user['id']).hex[:12]}"
    assert user["role"] == "admin"
    claims = jwt.decode(
        str(created["access_token"]),
        SIGNING_KEY,
        algorithms=["HS256"],
        issuer=account_service.ISSUER,
        audience=account_service.AUDIENCE,
    )
    assert claims["exp"] - claims["iat"] == 12 * 3600
    assert datetime.fromisoformat(str(created["expires_at"])).timestamp() == claims["exp"]
    signed_in = login(accounts, "ASHA@example.com")
    me = accounts.get(
        f"{API}/me",
        headers={**bearer(signed_in["access_token"]), "X-OptiVoyage-Demo-Role": "buyer"},
    ).json()
    assert (me["user"], me["email"], me["role"]) == (user["id"], user["email"], "admin")
    assert me["signed_in"]
    assert me["sign_in_methods"] == ["password"]
    assert not me["demo_identity"]

    duplicate = accounts.post(
        f"{API}/auth/register", json={"email": "ASHA@example.com", "password": ORIGINAL}
    )
    assert duplicate.status_code == 409


@pytest.mark.parametrize("password", ["short", "password1234"])
def test_registration_enforces_password_policy(accounts: TestClient, password: str) -> None:
    response = accounts.post(
        f"{API}/auth/register", json={"email": "user@example.com", "password": password}
    )
    assert response.status_code == 422
    assert password not in response.text


def test_signup_disabled_and_bootstrap_address_reserved(config: Settings) -> None:
    restricted = config.model_copy(update={"allow_signup": False})
    credentials = {"email": "ops@example.com", "password": ORIGINAL}
    with TestClient(create_app(restricted)) as client:
        response = client.post(f"{API}/auth/register", json=credentials)
        assert response.status_code == 403
        cap = client.get(f"{API}/meta").json()["capabilities"]["accounts"]
        assert cap["available"]
        assert not cap["signup_available"]

    reserved = config.model_copy(update={"bootstrap_admin_email": " Ops@Example.com "})
    with TestClient(create_app(reserved)) as client:
        assert client.post(f"{API}/auth/register", json=credentials).status_code == 409


def test_lockout_and_recovery(accounts: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    email = "locked@example.com"
    register(accounts, email)

    def attempt(address: str, password: str) -> str:
        response = accounts.post(f"{API}/auth/login", json={"email": address, "password": password})
        assert response.status_code == 401
        assert response.headers["content-type"] == "application/problem+json"
        return str(response.json()["detail"])

    error = attempt("unknown@example.com", WRONG)
    assert error == "Email or password is incorrect"
    for _ in range(4):
        assert attempt(email, WRONG) == error
    login(accounts, email)  # Successful sign-in resets the counter.
    for _ in range(5):
        assert attempt(email, WRONG) == error
    assert attempt(email, ORIGINAL) == error

    class Later(datetime):
        @classmethod
        def now(cls, tz: object = None) -> datetime:
            return datetime.now(UTC) + timedelta(minutes=15, seconds=1)

    monkeypatch.setattr(account_service, "datetime", Later)
    login(accounts, email)


def test_invalid_bearers_never_become_demo(accounts: TestClient) -> None:
    token = str(register(accounts, "security@example.com")["access_token"])
    claims = jwt.decode(token, options={"verify_signature": False})
    expired = jwt.encode({**claims, "exp": datetime.now(UTC) - timedelta(seconds=1)}, SIGNING_KEY)
    wrong_issuer = jwt.encode({**claims, "iss": "other"}, SIGNING_KEY)
    wrong_audience = jwt.encode({**claims, "aud": "other"}, SIGNING_KEY)
    first, payload, signature = token.split(".")
    changed = "B" if signature[0] == "A" else "A"
    tampered = f"{first}.{payload}.{changed}{signature[1:]}"
    for header in (
        f"Bearer {expired}",
        f"Bearer {tampered}",
        f"Bearer {wrong_issuer}",
        f"Bearer {wrong_audience}",
        "",
        "Basic abc",
    ):
        response = accounts.get(
            f"{API}/me", headers={"Authorization": header, "X-OptiVoyage-Demo-Role": "admin"}
        )
        assert response.status_code == 401
        assert response.headers["content-type"] == "application/problem+json"
        assert response.headers["www-authenticate"] == "Bearer"


def test_session_revocation_and_audit(
    accounts: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("INFO", logger="optivoyage_api.access")
    email = "audit@example.com"
    first = bearer(register(accounts, email)["access_token"])
    second = bearer(login(accounts, email)["access_token"])
    malformed = accounts.post(
        f"{API}/auth/login",
        json={"email": email, "password": [ORIGINAL], REPLACEMENT: True},
    )
    assert malformed.status_code == 422
    assert ORIGINAL not in malformed.text
    failed = accounts.post(f"{API}/auth/login", json={"email": email, "password": WRONG})
    assert failed.status_code == 401

    path = f"{API}/auth/password"
    bad_change = accounts.post(
        path, headers=first, json={"current_password": WRONG, "new_password": REPLACEMENT}
    )
    assert bad_change.status_code == 401
    changed = accounts.post(
        path, headers=second, json={"current_password": ORIGINAL, "new_password": REPLACEMENT}
    )
    assert changed.status_code == 204
    for headers in (first, second):
        assert accounts.get(f"{API}/me", headers=headers).status_code == 401
    session = bearer(login(accounts, email, REPLACEMENT)["access_token"])
    trail = accounts.get(f"{API}/audit", params={"entity": "user"}, headers=session)
    assert trail.status_code == 200
    assert trail.json()["verified"]
    assert {event["action"] for event in trail.json()["items"]} == {
        "create",
        "login",
        "failed login",
        "password change",
    }
    assert all(event["payload"] == {} for event in trail.json()["items"])
    other_session = bearer(login(accounts, email, REPLACEMENT)["access_token"])
    assert accounts.post(f"{API}/auth/logout", headers=session).status_code == 204
    for headers in (session, other_session):
        assert accounts.get(f"{API}/me", headers=headers).status_code == 401
    assert accounts.post(f"{API}/auth/logout").status_code == 401

    with Session(accounts.app.state.database) as database:
        stored = database.scalar(select(User))
        assert stored is not None
        assert stored.password_hash is not None
        algorithm, n, r, p, salt, digest = stored.password_hash.split("$")
        assert (algorithm, int(n), int(r), int(p)) == ("scrypt", 2**15, 8, 1)
        assert len(bytes.fromhex(salt)) == 16
        assert len(bytes.fromhex(digest)) == 32
        private = stored.password_hash

    for secret in (
        ORIGINAL,
        REPLACEMENT,
        WRONG,
        private,
        SIGNING_KEY,
        *first.values(),
        *second.values(),
        *session.values(),
    ):
        assert secret not in caplog.text
        for response in (malformed, failed, bad_change, changed, trail):
            assert secret not in response.text


def test_account_workspaces_are_isolated(accounts: TestClient) -> None:
    a = register(accounts, "one@example.com")
    b = register(accounts, "two@example.com")
    owner = bearer(a["access_token"])
    other = bearer(b["access_token"])
    user = a["user"]
    assert isinstance(user, dict)
    plan = accounts.post(f"{API}/plans", json={"budget": 50_000_000}, headers=owner)
    assert plan.status_code == 201
    path = f"{API}/plans/{plan.json()['plan_id']}"
    assert accounts.get(path, headers=owner).status_code == 200
    assert accounts.get(path, headers=other).status_code == 404
    assert accounts.get(path, headers={"X-OptiVoyage-Demo-Role": "admin"}).status_code == 404
    assert accounts.get(f"{API}/admin/users", headers=owner).json() == [user]
    assert (
        accounts.get(f"{API}/admin/users", headers={"X-OptiVoyage-Demo-Role": "admin"}).status_code
        == 403
    )
    assert (
        accounts.patch(
            f"{API}/admin/users/{user['id']}", headers=other, json={"role": "buyer"}
        ).status_code
        == 404
    )
    assert (
        accounts.patch(
            f"{API}/admin/users/{user['id']}", headers=owner, json={"tenant": "different"}
        ).status_code
        == 403
    )


def test_account_tenants_cannot_read_or_mutate_private_workflows(accounts: TestClient) -> None:
    first = register(accounts, "owner@example.com")
    second = register(accounts, "other@example.com")
    owner, other = bearer(first["access_token"]), bearer(second["access_token"])
    plan = accounts.post(f"{API}/plans", json={"budget": 5_000_000}, headers=owner).json()
    plan_id = plan["plan_id"]
    payload = {"plan_id": plan_id}
    assert accounts.post(f"{API}/orders", json=payload, headers=other).status_code == 404
    order = accounts.post(f"{API}/orders", json=payload, headers=owner).json()["items"][0]
    order_url = f"{API}/orders/{order['order_id']}"
    assert accounts.get(order_url, headers=other).status_code == 404
    for action in ("submit", "approve", "reject", "cancel"):
        response = accounts.post(
            f"{order_url}/{action}", headers=other, json={"note": "No approval"}
        )
        assert response.status_code == 404
    assert accounts.get(order_url, headers=owner).json() == order

    session_body = {**payload, "seed": 7}
    assert accounts.post(f"{API}/sim/sessions", json=session_body, headers=other).status_code == 404
    session = accounts.post(f"{API}/sim/sessions", json=session_body, headers=owner).json()
    session_url = f"{API}/sim/sessions/{session['session_id']}"
    for path in ("", "/alerts", "/timeline", "/ledger"):
        assert accounts.get(session_url + path, headers=other).status_code == 404
    first_line = plan["lines"][0]
    pickup = {key: first_line[key] for key in ("product_id", "travel_week")}
    assert accounts.get(session_url + "/pickup", params=pickup, headers=other).status_code == 404
    assert accounts.post(session_url + "/advance", headers=other, json={}).status_code == 404
    action = {"alert_id": "unknown", "action": "hold"}
    assert accounts.post(session_url + "/actions", headers=other, json=action).status_code == 404
    assert accounts.get(session_url, headers=owner).json() == session

    me = accounts.get(f"{API}/me", headers=owner).json()
    token = identity.use(Principal(me["tenant"], me["user"], "admin", "accounts"))
    try:
        identifier = accounts.app.state.backtests.put(
            BacktestReport(
                request=BacktestRequest(budget=5_000_000, seed=7),
                results=[],
                summary=[],
                generated_at=datetime(2026, 11, 20, tzinfo=UTC),
                simulated=True,
            )
        )
    finally:
        identity.reset(token)
    backtest_url = f"{API}/backtests/{identifier}"
    assert accounts.get(backtest_url, headers=owner).status_code == 200
    assert accounts.get(backtest_url, headers=other).status_code == 404
    assert accounts.get(f"{API}/backtests/latest", headers=other).status_code == 404
    audit_url = f"{API}/audit"
    assert accounts.get(audit_url, headers=owner).json()["items"]
    assert (
        accounts.get(audit_url, params={"entity_id": plan_id}, headers=other).json()["items"] == []
    )


def test_bootstrap_moves_user_and_team_admin_changes_role(config: Settings) -> None:
    with TestClient(create_app(config)) as client:
        operator = register(client, "ops@example.com")
        admin = register(client, "admin@example.com")
        buyer = register(client, "buyer@example.com")

    enabled = config.model_copy(update={"bootstrap_admin_email": "ops@example.com"})
    with TestClient(create_app(enabled)) as client:
        bootstrap = bearer(operator["access_token"])
        team_admin = bearer(admin["access_token"])
        admin_user, buyer_user = admin["user"], buyer["user"]
        assert isinstance(admin_user, dict)
        assert isinstance(buyer_user, dict)
        admin_path = f"{API}/admin/users/{admin_user['id']}"
        buyer_path = f"{API}/admin/users/{buyer_user['id']}"
        assert len(client.get(f"{API}/admin/users", headers=bootstrap).json()) == 3
        moved = client.patch(admin_path, headers=bootstrap, json={"tenant": "acme"})
        assert moved.status_code == 200
        assert moved.json()["tenant"] == "acme"
        assert client.get(f"{API}/me", headers=team_admin).status_code == 401
        assert (
            client.patch(buyer_path, headers=bootstrap, json={"tenant": "acme"}).status_code == 200
        )

        team_admin = bearer(login(client, "admin@example.com")["access_token"])
        buyer_headers = bearer(login(client, "buyer@example.com")["access_token"])
        changed = client.patch(buyer_path, headers=team_admin, json={"role": "buyer"})
        assert changed.status_code == 200
        assert changed.json()["role"] == "buyer"
        assert client.get(f"{API}/me", headers=buyer_headers).status_code == 401
        buyer_headers = bearer(login(client, "buyer@example.com")["access_token"])
        assert client.get(f"{API}/admin/users", headers=buyer_headers).status_code == 403
        trail = client.get(f"{API}/audit", params={"entity": "user"}, headers=team_admin).json()
        assert trail["verified"]
        assert any(
            item["action"] == "role change" and item["payload"]["role"] == "buyer"
            for item in trail["items"]
        )

        assert (
            client.patch(
                buyer_path, headers=team_admin, json={"new_password": REPLACEMENT}
            ).status_code
            == 403
        )
        assert (
            client.patch(
                buyer_path, headers=bootstrap, json={"new_password": REPLACEMENT}
            ).status_code
            == 200
        )
        assert client.get(f"{API}/me", headers=buyer_headers).status_code == 401
        recovered = login(client, "buyer@example.com", REPLACEMENT)["user"]
        assert isinstance(recovered, dict)
        assert (recovered["id"], recovered["tenant"], recovered["role"]) == (
            buyer_user["id"],
            "acme",
            "buyer",
        )


def test_backup_restores_accounts(accounts: TestClient, config: Settings, tmp_path: Path) -> None:
    register(accounts, "backup@example.com")
    backup = tmp_path / "accounts.jsonl"
    source = accounts.app.state.database
    assert export_database(source, backup)["users"] == 1
    restored_url = f"sqlite:///{tmp_path / 'restored.db'}"
    target = open_database(restored_url)
    try:
        assert restore_database(target, backup)["users"] == 1
    finally:
        target.dispose()
    with TestClient(create_app(config.model_copy(update={"database_url": restored_url}))) as client:
        session = bearer(login(client, "backup@example.com")["access_token"])
        assert client.get(f"{API}/me", headers=session).json()["email"] == "backup@example.com"


GOOGLE_CLIENT_ID = "test-client.apps.googleusercontent.com"
GOOGLE_PATH = f"{API}/auth/google"
GOOGLE_KID = "test-google-key"


@pytest.fixture
def google_config(config: Settings) -> Settings:
    return config.model_copy(update={"google_client_id": GOOGLE_CLIENT_ID})


@pytest.fixture
def google_accounts(google_config: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(google_config)) as client:
        yield client


@pytest.fixture(scope="module")
def google_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def google_jwks(google_key: rsa.RSAPrivateKey, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    keys = [GOOGLE_KID]
    calls: list[str] = []

    def fetch(client: jwt.PyJWKClient) -> dict[str, object]:
        assert client.uri == GOOGLE_JWKS_URL
        calls.append(client.uri)
        public = jwt.algorithms.RSAAlgorithm.to_jwk(google_key.public_key(), as_dict=True)
        return {"keys": [{**public, "alg": "RS256", "use": "sig", "kid": kid} for kid in keys]}

    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", fetch)
    return calls


@pytest.fixture
def google_token(google_key: rsa.RSAPrivateKey, google_jwks: list[str]) -> Callable[..., str]:
    def issue(kid: str = GOOGLE_KID, **overrides: object) -> str:
        now = datetime.now(UTC)
        claims: dict[str, object] = {
            "sub": "10000000123456789",
            "email": "Google-User@Example.com",
            "email_verified": True,
            "iss": "https://accounts.google.com",
            "aud": GOOGLE_CLIENT_ID,
            "iat": now,
            "exp": now + timedelta(minutes=5),
        }
        return jwt.encode(
            {**claims, **overrides}, google_key, algorithm="RS256", headers={"kid": kid}
        )

    return issue


def test_google_enrollment_returning_subject_and_first_password(
    google_accounts: TestClient, google_token: Callable[..., str], google_jwks: list[str]
) -> None:
    client = google_accounts
    cap = client.get(f"{API}/meta").json()["capabilities"]["accounts"]
    assert cap["google_available"]
    assert cap["google_client_id"] == GOOGLE_CLIENT_ID
    credential = google_token(iss="accounts.google.com")
    first = client.post(GOOGLE_PATH, json={"credential": credential})
    assert first.status_code == 200, first.text
    assert first.headers["cache-control"] == "no-store"
    assert credential not in first.text
    created = first.json()
    assert set(created) == {"access_token", "expires_at", "user"}
    user = created["user"]
    assert user["email"] == "google-user@example.com"
    assert user["tenant"] == f"user-{UUID(user['id']).hex[:12]}"
    assert user["role"] == "admin"
    second = client.post(GOOGLE_PATH, json={"credential": google_token(email="other@example.com")})
    assert second.status_code == 200
    assert second.json()["user"]["id"] == user["id"]
    headers = bearer(second.json()["access_token"])
    assert client.get(f"{API}/me", headers=headers).json()["sign_in_methods"] == ["google"]
    assert google_jwks == [GOOGLE_JWKS_URL]

    path = f"{API}/auth/password"
    assert client.post(path, json={"new_password": ORIGINAL}).status_code == 401
    assert client.post(path, headers=headers, json={"new_password": ORIGINAL}).status_code == 204
    assert client.get(f"{API}/me", headers=headers).status_code == 401
    session = bearer(login(client, user["email"])["access_token"])
    assert client.get(f"{API}/me", headers=session).json()["sign_in_methods"] == [
        "password",
        "google",
    ]
    audit = client.get(f"{API}/audit", params={"entity": "user"}, headers=session).json()
    assert audit["verified"]
    actions = [item["action"] for item in audit["items"]]
    assert actions.count("create") == 1
    assert actions.count("google login") == 2


def test_google_link_removes_password_and_revokes_old_sessions(
    google_accounts: TestClient, google_token: Callable[..., str], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("INFO", logger="optivoyage_api.access")
    client = google_accounts
    email = "google-user@example.com"
    registered = register(client, email)
    old_token = str(registered["access_token"])
    old_headers = bearer(old_token)
    assert (
        client.post(
            f"{API}/auth/password", headers=old_headers, json={"new_password": REPLACEMENT}
        ).status_code
        == 401
    )
    for _ in range(5):
        assert (
            client.post(f"{API}/auth/login", json={"email": email, "password": WRONG}).status_code
            == 401
        )

    credential = google_token()
    linked = client.post(GOOGLE_PATH, json={"credential": credential})
    assert linked.status_code == 200, linked.text
    account = linked.json()
    assert isinstance(registered["user"], dict)
    assert account["user"]["id"] == registered["user"]["id"]
    assert credential not in linked.text
    assert old_token not in linked.text
    assert client.get(f"{API}/me", headers=old_headers).status_code == 401
    failed = client.post(f"{API}/auth/login", json={"email": email, "password": ORIGINAL})
    assert failed.status_code == 401
    assert failed.json()["detail"] == "Email or password is incorrect"
    conflict = client.post(GOOGLE_PATH, json={"credential": google_token(sub="different-subject")})
    assert conflict.status_code == 401

    headers = bearer(account["access_token"])
    trail = client.get(f"{API}/audit", params={"entity": "user"}, headers=headers)
    assert trail.json()["verified"]
    assert {event["action"] for event in trail.json()["items"]} == {
        "create",
        "failed login",
        "google linked; password removed",
        "google login",
    }
    assert all(event["payload"] == {} for event in trail.json()["items"])
    with Session(client.app.state.database) as session:
        user = session.scalar(select(User))
        assert user is not None
        assert user.google_sub == "10000000123456789"
        assert user.password_hash is None
        assert user.token_version == 1
        assert user.failed_attempts == 0
        assert user.locked_until is None

    malformed = client.post(GOOGLE_PATH, json={"credential": [credential], credential: True})
    assert malformed.status_code == 422
    for secret in (credential, old_token, account["access_token"], ORIGINAL, WRONG):
        assert secret not in caplog.text
        assert all(secret not in response.text for response in (trail, failed, conflict, malformed))


@pytest.mark.parametrize(
    "override",
    [
        {"aud": "wrong-client"},
        {"aud": [GOOGLE_CLIENT_ID, "wrong-client"]},
        {"iss": "https://example.com"},
        {"email_verified": False},
        {"email_verified": "true"},
        {"exp": 1},
        {"iat": 4_102_444_800},
        {"sub": ""},
        {"kid": "unknown-key"},
    ],
)
def test_invalid_google_credentials(
    google_accounts: TestClient,
    google_token: Callable[..., str],
    google_jwks: list[str],
    override: dict[str, object],
) -> None:
    credential = google_token(**override)
    response = google_accounts.post(GOOGLE_PATH, json={"credential": credential})
    assert response.status_code == 401
    assert response.json()["detail"] == "Sign in with a valid Google credential."
    assert credential not in response.text
    if "kid" in override:
        assert google_jwks == [GOOGLE_JWKS_URL, GOOGLE_JWKS_URL]


def test_google_rejects_non_rsa_tokens_before_fetching_keys(
    google_accounts: TestClient, google_jwks: list[str]
) -> None:
    credential = jwt.encode({"sub": "unexpected"}, SIGNING_KEY, headers={"kid": GOOGLE_KID})
    assert google_accounts.post(GOOGLE_PATH, json={"credential": credential}).status_code == 401
    assert google_jwks == []


@pytest.mark.parametrize("mode", ["accounts", "off"])
def test_google_not_configured(config: Settings, mode: str) -> None:
    client_id = GOOGLE_CLIENT_ID if mode == "off" else None
    with TestClient(
        create_app(config.model_copy(update={"auth_mode": mode, "google_client_id": client_id}))
    ) as client:
        response = client.post(GOOGLE_PATH, json={"credential": "mock-id-token"})
        assert response.status_code == 503
        assert response.json()["detail"] == "Google sign-in is not configured."
        cap = client.get(f"{API}/meta").json()["capabilities"]["accounts"]
        assert not cap["google_available"]
        assert cap["google_client_id"] is None


def test_google_link_and_return_when_signup_closed(
    google_config: Settings, google_token: Callable[..., str]
) -> None:
    with TestClient(create_app(google_config)) as client:
        register(client, "google-user@example.com")
    restricted = google_config.model_copy(update={"allow_signup": False})
    with TestClient(create_app(restricted)) as client:
        for _ in range(2):
            assert client.post(GOOGLE_PATH, json={"credential": google_token()}).status_code == 200
        response = client.post(
            GOOGLE_PATH,
            json={"credential": google_token(sub="fresh-subject", email="fresh@example.com")},
        )
        assert response.status_code == 403
        assert response.json()["title"] == "Sign-up disabled"


def test_google_uses_client_write_rate_limit(google_config: Settings) -> None:
    restricted = google_config.model_copy(update={"rate_limit_writes_per_minute": 1})
    with TestClient(create_app(restricted)) as client:
        for status in (401, 429):
            response = client.post(GOOGLE_PATH, json={"credential": "invalid-google-token"})
            assert response.status_code == status
