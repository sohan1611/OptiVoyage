"""Versioned sign-in, session management and account administration endpoints."""

from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from optivoyage_api.errors import ProblemError, problem_responses
from optivoyage_api.schemas.accounts import (
    AccountSession,
    Credentials,
    GoogleCredential,
    PasswordChange,
    UserAccount,
    UserUpdate,
)
from optivoyage_api.services.accounts import AccountStore, google_unavailable

router = APIRouter(tags=["accounts"])


def get_accounts(request: Request) -> AccountStore:
    """Require local accounts to be enabled before accepting account operations."""
    accounts = cast(AccountStore | None, getattr(request.app.state, "accounts", None))
    if accounts is None:
        raise ProblemError(404, "Not found", "Account sign-in is disabled.")
    return accounts


Accounts = Annotated[AccountStore, Depends(get_accounts)]


@router.post(
    "/auth/register",
    status_code=201,
    operation_id="registerAccount",
    responses=problem_responses(401, 403, 404, 409, 422),
)
def register(body: Credentials, response: Response, accounts: Accounts) -> AccountSession:
    """Create a personal workspace and issue an access token for its administrator."""
    response.headers["Cache-Control"] = "no-store"
    return accounts.register(body.email, body.password.get_secret_value())


@router.post("/auth/login", operation_id="loginAccount", responses=problem_responses(401, 404, 422))
def login(body: Credentials, response: Response, accounts: Accounts) -> AccountSession:
    """Verify credentials and issue a new access token."""
    response.headers["Cache-Control"] = "no-store"
    return accounts.login(body.email, body.password.get_secret_value())


@router.post(
    "/auth/google", operation_id="loginGoogle", responses=problem_responses(401, 403, 422, 503)
)
def login_google(body: GoogleCredential, response: Response, request: Request) -> AccountSession:
    """Exchange a verified Google ID token for an account session."""
    accounts = cast(AccountStore | None, getattr(request.app.state, "accounts", None))
    if accounts is None:
        raise google_unavailable()
    response.headers["Cache-Control"] = "no-store"
    return accounts.login_google(body.credential.get_secret_value())


@router.post(
    "/auth/logout",
    status_code=204,
    operation_id="logoutAccount",
    responses=problem_responses(401, 404),
)
def logout(accounts: Accounts) -> None:
    """Sign out everywhere by revoking all of the caller's access tokens."""
    accounts.logout()


@router.post(
    "/auth/password",
    status_code=204,
    operation_id="changeAccountPassword",
    responses=problem_responses(401, 404, 422),
)
def change_password(body: PasswordChange, accounts: Accounts) -> None:
    """Set or change the caller's password and revoke all of the account's access tokens."""
    accounts.change_password(
        body.current_password.get_secret_value() if body.current_password is not None else None,
        body.new_password.get_secret_value(),
    )


@router.get("/admin/users", operation_id="listUsers", responses=problem_responses(401, 403, 404))
def list_users(accounts: Accounts) -> list[UserAccount]:
    """List accounts within the administrator's scope."""
    return accounts.list_users()


@router.patch(
    "/admin/users/{id}", operation_id="updateUser", responses=problem_responses(401, 403, 404, 422)
)
def update_user(id: UUID, body: UserUpdate, accounts: Accounts) -> UserAccount:
    """Update an account within the administrator's scope."""
    return accounts.update_user(id, body)
