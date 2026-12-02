"""Request identity, tenant and role-based permissions.

Modes (``OPTIVOYAGE_AUTH_MODE``):

* ``off`` (public demo): every request belongs to the ``demo`` tenant; the role comes from
  the ``X-OptiVoyage-Demo-Role`` header so reviewers can walk through the approval flow.
  This is a demonstration identity, not authentication.
* ``token``: requests must send ``Authorization: Bearer <token>``; tokens are configured as
  SHA-256 digests in ``OPTIVOYAGE_AUTH_TOKENS`` and compared in constant time.
* ``accounts``: callers may sign in with an OptiVoyage access token or use the demo identity.
"""

import hashlib
import hmac
from collections.abc import Callable, Iterable
from contextvars import ContextVar, Token
from dataclasses import dataclass
from typing import Literal

from optivoyage_api.errors import ProblemError
from optivoyage_api.settings import AuthToken, Settings

type Role = Literal["buyer", "analyst", "approver", "admin"]
type SignInMethod = Literal["password", "google"]
ROLES: tuple[Role, ...] = ("buyer", "analyst", "approver", "admin")
DEMO_TENANT = "demo"
DEMO_ROLE_HEADER = "x-optivoyage-demo-role"
ALL_PERMISSIONS = frozenset(
    {
        "read",
        "plan:write",
        "ops:write",
        "order:draft",
        "order:approve",
        "audit:read",
        "data:publish",
    }
)
PERMISSIONS: dict[Role, frozenset[str]] = {
    "analyst": frozenset({"read", "plan:write"}),
    "buyer": frozenset({"read", "plan:write", "ops:write", "order:draft"}),
    "approver": frozenset({"read", "order:approve", "audit:read"}),
    "admin": ALL_PERMISSIONS,
}
LABELS = {
    "plan:write": "create plans or run analyses",
    "ops:write": "operate live inventory sessions",
    "order:draft": "draft or submit procurement orders",
    "order:approve": "approve or reject procurement orders",
    "audit:read": "read the audit trail",
    "data:publish": "publish imported datasets",
}


@dataclass(frozen=True, slots=True)
class Principal:
    """Who is calling: tenant, user, role and how the identity was established."""

    tenant: str
    user: str
    role: Role
    mode: Literal["off", "token", "accounts"]
    email: str | None = None
    token_version: int | None = None
    sign_in_methods: tuple[SignInMethod, ...] = ()

    @property
    def permissions(self) -> frozenset[str]:
        return PERMISSIONS[self.role]


SYSTEM = Principal(DEMO_TENANT, "system", "admin", "off")
_current: ContextVar[Principal] = ContextVar("optivoyage_principal", default=SYSTEM)


def current() -> Principal:
    """The principal of the running request or job (the system principal at startup)."""
    return _current.get()


def use(principal: Principal) -> Token[Principal]:
    """Bind a principal to the current context; pass the result to ``reset``."""
    return _current.set(principal)


def reset(token: Token[Principal]) -> None:
    _current.reset(token)


def visible(owner: str | None) -> bool:
    """Shared records (no tenant) are readable by everyone; others only by their tenant."""
    return owner is None or owner == current().tenant


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _match(tokens: Iterable[AuthToken], presented: str) -> AuthToken | None:
    candidate = digest(presented)
    found = None
    for entry in tokens:
        # Compare every entry so timing does not reveal which digest matched.
        if hmac.compare_digest(candidate, entry.token_sha256.lower()):
            found = entry
    return found


def invalid_access_token() -> ProblemError:
    """Return the same challenge for malformed, expired and revoked access tokens."""
    return ProblemError(401, "Unauthorized", "Sign in with a valid access token.")


def resolve(
    settings: Settings,
    headers: dict[str, str],
    account_principal: Callable[[str], Principal] | None = None,
) -> Principal:
    """Resolve the caller or raise a problem for an invalid credential or demo role."""
    if settings.auth_mode == "off" or (
        settings.auth_mode == "accounts" and "authorization" not in headers
    ):
        role = headers.get(DEMO_ROLE_HEADER, "buyer").strip().lower() or "buyer"
        if role not in ROLES:
            raise ProblemError(400, "Unknown role", f"Demo role must be one of {', '.join(ROLES)}.")
        return Principal(DEMO_TENANT, f"demo-{role}", next(r for r in ROLES if r == role), "off")
    scheme, _, presented = headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer":
        if settings.auth_mode == "accounts":
            if presented.strip() and account_principal is not None:
                return account_principal(presented.strip())
        else:
            entry = _match(settings.auth_tokens, presented.strip())
            if entry is not None:
                return Principal(entry.tenant, entry.user, entry.role, "token")
    raise invalid_access_token()


def allow(permission: str) -> Callable[[], None]:
    """FastAPI dependency: require a permission of the current principal's role."""

    def check() -> None:
        principal = current()
        if permission not in principal.permissions:
            raise ProblemError(
                403,
                "Forbidden",
                f"The {principal.role} role cannot {LABELS.get(permission, permission)}.",
            )

    return check
