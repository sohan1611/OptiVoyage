"""RFC 9457 problem responses for API failures."""

from http import HTTPStatus
from math import isfinite

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

from optivoyage_api.schemas.models import Problem

_ACCOUNT_FIELDS = {
    "body",
    "path",
    "id",
    "email",
    "password",
    "credential",
    "current_password",
    "new_password",
    "tenant",
    "role",
}


def problem_responses(*statuses: int) -> dict[int | str, dict[str, object]]:
    """Describe RFC 9457 errors using their actual problem+json media type."""
    return {
        status: {
            "description": HTTPStatus(status).phrase,
            "content": {"application/problem+json": {"schema": Problem.model_json_schema()}},
        }
        for status in statuses
    }


class ProblemError(Exception):
    """An explicit application problem with an HTTP status and actionable detail."""

    def __init__(self, status: int, title: str, detail: str, type: str = "about:blank") -> None:
        super().__init__(detail)
        self.status = status
        self.title = title
        self.detail = detail
        self.type = type


def register_problem_handlers(app: FastAPI) -> None:
    """Register problem responses for domain, HTTP, and request validation errors."""

    @app.exception_handler(ProblemError)
    async def problem_handler(request: Request, exc: ProblemError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status,
            media_type="application/problem+json",
            content={
                "type": exc.type,
                "title": exc.title,
                "status": exc.status,
                "detail": exc.detail,
                "instance": request.url.path,
            },
        )

    @app.exception_handler(HTTPException)
    async def http_handler(request: Request, exc: HTTPException) -> JSONResponse:
        try:
            title = HTTPStatus(exc.status_code).phrase
        except ValueError:
            title = "HTTP Error"
        response = await problem_handler(
            request, ProblemError(exc.status_code, title, str(exc.detail))
        )
        if exc.headers:
            response.headers.update(exc.headers)
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = exc.errors()
        if request.url.path.startswith(("/api/v1/auth/", "/api/v1/admin/users")):
            # Validation inputs and unexpected field names can contain credentials.
            errors = [
                {
                    "type": error["type"],
                    "loc": [part for part in error["loc"] if part in _ACCOUNT_FIELDS],
                    "msg": error["msg"],
                }
                for error in errors
            ]
        elif request.url.path.endswith("/api/v1/assistant/chat"):
            # Chat validation names the failing field without reflecting conversation text.
            errors = [{key: error[key] for key in ("type", "loc", "msg")} for error in errors]
        return JSONResponse(
            status_code=422,
            media_type="application/problem+json",
            content={
                "type": "about:blank",
                "title": "Unprocessable Entity",
                "status": 422,
                "detail": "Invalid fields: "
                + ", ".join(
                    dict.fromkeys(
                        ".".join(map(str, error["loc"][1:])) or error["msg"] for error in errors
                    )
                ),
                "instance": request.url.path,
                "errors": jsonable_encoder(
                    errors,
                    custom_encoder={float: lambda value: value if isfinite(value) else str(value)},
                ),
            },
        )
