"""Chat over the inventory workspace's read-only data."""

from typing import cast

from fastapi import APIRouter, Request

from optivoyage_api.errors import problem_responses
from optivoyage_api.schemas.assistant import AssistantRequest, AssistantResponse
from optivoyage_api.services.assistant.chat import Assistant

router = APIRouter()
responses = problem_responses(422, 429, 503)
responses[429]["headers"] = {"Retry-After": {"schema": {"type": "integer", "minimum": 1}}}


@router.post(
    "/assistant/chat",
    response_model=AssistantResponse,
    operation_id="chatWithAssistant",
    tags=["assistant"],
    responses=responses,
)
async def chat_with_assistant(body: AssistantRequest, request: Request) -> AssistantResponse:
    """Answer a buyer's question using read-only inventory lookups."""
    return await cast(Assistant, request.app.state.assistant).chat(body, request)
