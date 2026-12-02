"""Request and public response models for local accounts."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints

from optivoyage_api.security.identity import Role
from optivoyage_api.security.passwords import MAX_PASSWORD_LENGTH

type Password = Annotated[SecretStr, Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)]


class Credentials(BaseModel):
    """Email and password submitted to register or sign in."""

    model_config = ConfigDict(extra="forbid")

    email: str = Field(max_length=254)
    password: Password


class GoogleCredential(BaseModel):
    """An ID token returned by Google Identity Services."""

    model_config = ConfigDict(extra="forbid")

    credential: SecretStr


class PasswordChange(BaseModel):
    """A new password, with the current password required when one exists."""

    model_config = ConfigDict(extra="forbid")

    current_password: Password | None = None
    new_password: Password


class UserAccount(BaseModel):
    """Public account fields returned to the owner or an authorized administrator."""

    id: UUID
    email: str
    tenant: str
    role: Role
    created_at: datetime
    last_login_at: datetime | None


class AccountSession(BaseModel):
    """A signed access token, UTC expiry and its account."""

    access_token: str
    expires_at: datetime
    user: UserAccount


class UserUpdate(BaseModel):
    """An administrator's workspace, role or temporary password update."""

    model_config = ConfigDict(extra="forbid")

    tenant: Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$")] | None = None
    role: Role | None = None
    new_password: Password | None = None
