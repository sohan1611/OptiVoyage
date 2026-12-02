"""Account enrollment, credential checks, session revocation and audited administration."""

import re
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import jwt
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from optivoyage_api.db.models import User
from optivoyage_api.errors import ProblemError
from optivoyage_api.schemas.accounts import AccountSession, UserAccount, UserUpdate
from optivoyage_api.security.google import GoogleVerifier, invalid_google_credential
from optivoyage_api.security.identity import (
    ROLES,
    Principal,
    SignInMethod,
    current,
    invalid_access_token,
)
from optivoyage_api.security.passwords import hash_password, verify_password
from optivoyage_api.services import audit
from optivoyage_api.settings import Settings

ISSUER = "optivoyage"
AUDIENCE = "optivoyage-api"
ACCESS_LIFETIME = timedelta(hours=12)
LOCKOUT = timedelta(minutes=15)
MAX_FAILURES = 5
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_ANONYMOUS = Principal("demo", "anonymous", "buyer", "off")


def google_unavailable() -> ProblemError:
    """Explain why Google sign-in is unavailable on this deployment."""
    return ProblemError(503, "Service Unavailable", "Google sign-in is not configured.")


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _principal(user: User) -> Principal:
    role = next((role for role in ROLES if role == user.role), None)
    if role is None:
        raise invalid_access_token()
    methods: list[SignInMethod] = []
    if user.password_hash is not None:
        methods.append("password")
    if user.google_sub is not None:
        methods.append("google")
    return Principal(
        user.tenant, str(user.id), role, "accounts", user.email, user.token_version, tuple(methods)
    )


def _account(user: User) -> UserAccount:
    return UserAccount(
        id=user.id,
        email=user.email,
        tenant=user.tenant,
        role=_principal(user).role,
        created_at=_utc(user.created_at) or user.created_at,
        last_login_at=_utc(user.last_login_at),
    )


def _by_email(session: Session, email: str) -> User | None:
    return session.scalar(select(User).where(User.email == email))


class AccountStore:
    """Manage accounts with database-backed session versions and password lockouts."""

    def __init__(self, engine: Engine, settings: Settings) -> None:
        self.engine = engine
        self.settings = settings
        self.bootstrap_email = settings.bootstrap_admin_email.strip().lower()
        client_id = settings.accounts_google_client_id
        self._google = GoogleVerifier(client_id) if client_id else None

    def _session(self, user: User, now: datetime) -> AccountSession:
        expires_at = now.replace(microsecond=0) + ACCESS_LIFETIME
        token = jwt.encode(
            {
                "sub": str(user.id),
                "tenant": user.tenant,
                "role": user.role,
                "ver": user.token_version,
                "iat": now,
                "exp": expires_at,
                "iss": ISSUER,
                "aud": AUDIENCE,
            },
            self.settings.auth_secret.get_secret_value(),
            algorithm="HS256",
        )
        return AccountSession(access_token=token, expires_at=expires_at, user=_account(user))

    @staticmethod
    def _create(
        session: Session,
        email: str,
        now: datetime,
        *,
        password_hash: str | None = None,
        google_sub: str | None = None,
    ) -> User:
        identifier = uuid4()
        user = User(
            id=identifier,
            email=email,
            password_hash=password_hash,
            google_sub=google_sub,
            tenant=f"user-{identifier.hex[:12]}",
            role="admin",
            created_at=now,
            last_login_at=now,
            failed_attempts=0,
            token_version=0,
        )
        session.add(user)
        principal = _principal(user)
        audit.record(session, "create", "user", principal.user, {}, at=now, principal=principal)
        return user

    def register(self, email: str, password: str) -> AccountSession:
        """Create and sign in a personal workspace admin when public signup is enabled."""
        if not self.settings.allow_signup:
            raise ProblemError(403, "Sign-up disabled", "Public sign-up is disabled.")
        email = email.strip().lower()
        if len(email) > 254 or not _EMAIL.fullmatch(email):
            raise ProblemError(422, "Invalid email", "Enter a valid email address.")
        encoded = hash_password(password)
        with audit.transaction(self.engine) as session:
            if email == self.bootstrap_email or _by_email(session, email) is not None:
                raise ProblemError(409, "Account unavailable", "This email cannot be registered.")
            now = datetime.now(UTC)
            user = self._create(session, email, now, password_hash=encoded)
            return self._session(user, now)

    def login_google(self, credential: str) -> AccountSession:
        """Sign in by Google subject, link an existing email, or enroll a workspace admin."""
        if self._google is None:
            raise google_unavailable()
        subject, email = self._google.verify(credential)
        email = email.strip().lower()
        if len(email) > 254 or not _EMAIL.fullmatch(email):
            raise invalid_google_credential()
        with audit.transaction(self.engine) as session:
            now = datetime.now(UTC)
            user = session.scalar(select(User).where(User.google_sub == subject))
            if user is None:
                user = _by_email(session, email)
                if user is None:
                    if not self.settings.allow_signup:
                        raise ProblemError(403, "Sign-up disabled", "Public sign-up is disabled.")
                    if email == self.bootstrap_email:
                        raise invalid_google_credential()
                    user = self._create(session, email, now, google_sub=subject)
                else:
                    if user.google_sub is not None:
                        raise invalid_google_credential()
                    user.google_sub = subject
                    user.password_hash = None
                    user.token_version += 1
                    user.failed_attempts = 0
                    user.locked_until = None
                    principal = _principal(user)
                    audit.record(
                        session,
                        "google linked; password removed",
                        "user",
                        principal.user,
                        {},
                        at=now,
                        principal=principal,
                    )
            user.last_login_at = now
            principal = _principal(user)
            audit.record(
                session, "google login", "user", principal.user, {}, at=now, principal=principal
            )
            return self._session(user, now)

    def login(self, email: str, password: str) -> AccountSession:
        """Verify credentials and atomically update the attempt count, lockout and audit trail."""
        email = email.strip().lower()
        with Session(self.engine) as session:
            found = _by_email(session, email)
            encoded = found.password_hash if found is not None else None
        matches = verify_password(password, encoded)

        with audit.transaction(self.engine) as session:
            user = _by_email(session, email)
            now = datetime.now(UTC)
            if user is None:
                audit.record(
                    session, "failed login", "user", "unknown", {}, at=now, principal=_ANONYMOUS
                )
            else:
                locked_until = _utc(user.locked_until)
                locked = locked_until is not None and locked_until > now
                principal = _principal(user)
                if not locked and matches and encoded == user.password_hash:
                    user.failed_attempts = 0
                    user.locked_until = None
                    user.last_login_at = now
                    audit.record(
                        session, "login", "user", principal.user, {}, at=now, principal=principal
                    )
                    return self._session(user, now)
                if not locked and encoded is not None and encoded == user.password_hash:
                    user.failed_attempts = (
                        1 if locked_until is not None else user.failed_attempts + 1
                    )
                    user.locked_until = (
                        now + LOCKOUT if user.failed_attempts >= MAX_FAILURES else None
                    )
                audit.record(
                    session,
                    "failed login",
                    "user",
                    principal.user,
                    {},
                    at=now,
                    principal=replace(_ANONYMOUS, tenant=user.tenant),
                )
        raise ProblemError(401, "Unauthorized", "Email or password is incorrect")

    def resolve(self, token: str) -> Principal:
        """Verify signed claims and require the current database version and membership."""
        try:
            claims = jwt.decode(
                token,
                self.settings.auth_secret.get_secret_value(),
                algorithms=["HS256"],
                issuer=ISSUER,
                audience=AUDIENCE,
                options={
                    "require": ["sub", "tenant", "role", "ver", "iat", "exp", "iss", "aud"],
                    "strict_aud": True,
                },
            )
            subject = claims["sub"]
            if not isinstance(subject, str):
                raise ValueError("Invalid subject")
            identifier = UUID(subject)
        except (jwt.PyJWTError, ValueError, TypeError, OverflowError) as exc:
            raise invalid_access_token() from exc
        with Session(self.engine) as session:
            user = session.get(User, identifier)
            if (
                user is None
                or type(claims["ver"]) is not int
                or user.token_version != claims["ver"]
                or user.tenant != claims["tenant"]
                or user.role != claims["role"]
            ):
                raise invalid_access_token()
            return _principal(user)

    @staticmethod
    def _authenticated(session: Session) -> User:
        principal = current()
        if principal.mode != "accounts":
            raise invalid_access_token()
        user = session.get(User, UUID(principal.user))
        if user is None or _principal(user) != principal:
            raise invalid_access_token()
        return user

    def logout(self) -> None:
        """Revoke every issued session for the caller."""
        with audit.transaction(self.engine) as session:
            user = self._authenticated(session)
            user.token_version += 1
            audit.record(session, "logout", "user", str(user.id), {})

    def change_password(self, current_password: str | None, new_password: str) -> None:
        """Set or replace the verified caller's password and revoke all their sessions."""
        with Session(self.engine) as session:
            previous = self._authenticated(session).password_hash
        if previous is not None and not verify_password(current_password or "", previous):
            raise ProblemError(401, "Unauthorized", "Current password is incorrect.")
        encoded = hash_password(new_password)
        with audit.transaction(self.engine) as session:
            user = self._authenticated(session)
            self._replace_password(session, user, encoded)

    @staticmethod
    def _replace_password(session: Session, user: User, encoded: str) -> None:
        user.password_hash = encoded
        user.failed_attempts = 0
        user.locked_until = None
        user.token_version += 1
        audit.record(
            session,
            "password change",
            "user",
            str(user.id),
            {},
            principal=replace(current(), tenant=user.tenant),
        )

    def _admin(self, session: Session) -> tuple[User, bool]:
        if current().mode != "accounts" or current().role != "admin":
            raise ProblemError(403, "Forbidden", "An account administrator is required.")
        actor = self._authenticated(session)
        return actor, actor.email == self.bootstrap_email

    def list_users(self) -> list[UserAccount]:
        """List users in the caller's workspace, or all users for the bootstrap administrator."""
        with Session(self.engine) as session:
            actor, bootstrap = self._admin(session)
            query = select(User).order_by(User.email)
            if not bootstrap:
                query = query.where(User.tenant == actor.tenant)
            return [_account(user) for user in session.scalars(query)]

    def update_user(self, identifier: UUID, update: UserUpdate) -> UserAccount:
        """Change workspace or role, or reset a password as the bootstrap administrator."""
        encoded = None
        if update.new_password is not None:
            with Session(self.engine) as session:
                _, bootstrap = self._admin(session)
                if not bootstrap:
                    raise ProblemError(
                        403, "Forbidden", "Only the bootstrap admin can reset passwords."
                    )
            encoded = hash_password(update.new_password.get_secret_value())
        with audit.transaction(self.engine) as session:
            actor, bootstrap = self._admin(session)
            user = session.get(User, identifier)
            if user is None or (not bootstrap and user.tenant != actor.tenant):
                raise ProblemError(404, "Account not found", "No such account in this workspace.")
            next_tenant, next_role = update.tenant or user.tenant, update.role or user.role
            if not bootstrap and (
                next_tenant != actor.tenant or user.email == self.bootstrap_email
            ):
                raise ProblemError(
                    403, "Forbidden", "The account change requires the bootstrap admin."
                )
            if (user.tenant, user.role) != (next_tenant, next_role):
                changes: dict[str, object] = {
                    "previous_tenant": user.tenant,
                    "previous_role": user.role,
                    "tenant": next_tenant,
                    "role": next_role,
                }
                user.tenant, user.role = next_tenant, next_role
                user.token_version += 1
                audit.record(
                    session,
                    "role change",
                    "user",
                    str(user.id),
                    changes,
                    principal=replace(current(), tenant=next_tenant),
                )
            if encoded is not None:
                if not bootstrap:
                    raise ProblemError(
                        403, "Forbidden", "Only the bootstrap admin can reset passwords."
                    )
                self._replace_password(session, user, encoded)
            return _account(user)
