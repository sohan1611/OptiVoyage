"""Public payloads for the read-only inventory assistant."""

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator

from optivoyage_api.schemas.models import Monday

ContextId = Annotated[str, Field(min_length=1, max_length=256)]


class AssistantMessage(BaseModel):
    """One client-provided user or assistant message."""

    role: Literal["user", "assistant"]
    content: str = Field(max_length=2000)


class AssistantContext(BaseModel):
    """Optional inventory selection from the buyer's current screen."""

    plan_id: ContextId | None = None
    page: ContextId | None = None
    session_id: ContextId | None = None
    product_id: ContextId | None = None
    travel_week: Monday | None = None


class AssistantRequest(BaseModel):
    """Chronological conversation ending with the buyer's question."""

    messages: list[AssistantMessage] = Field(min_length=1, max_length=20)
    context: AssistantContext = Field(default_factory=AssistantContext)

    @field_validator("messages")
    @classmethod
    def last_message_from_user(cls, value: list[AssistantMessage]) -> list[AssistantMessage]:
        """Require a user question at the end of the validated message list."""
        if value[-1].role != "user":
            raise ValueError("The last message must have role user")
        return value


class AssistantToolUse(BaseModel):
    """A lookup executed during the current reply, including failed lookups."""

    name: str
    summary: str


class AssistantReference(BaseModel):
    """Link to a resource consulted for the answer."""

    kind: Literal["plan", "product", "session", "backtest", "opportunities", "page"]
    id: str
    label: str
    path: str


class AssistantResponse(BaseModel):
    """Grounded reply, its evidence links and the active dataset provenance."""

    reply: str
    tools_used: list[AssistantToolUse]
    references: list[AssistantReference]
    endpoint_slot: Literal[1, 2]
    as_of: date
    simulated: bool
