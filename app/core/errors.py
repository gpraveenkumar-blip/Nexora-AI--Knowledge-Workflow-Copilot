"""Typed application errors and their HTTP mapping.

Errors are never swallowed.  Each one carries a stable machine-readable
``code`` and an HTTP status, and the API layer turns them into a single JSON
shape so the frontend can show the real reason something failed.
"""
from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

# Starlette renamed this constant; both spellings mean 422. Resolving it once
# keeps the import-time deprecation warning out of every startup log.
HTTP_422 = getattr(status, "HTTP_422_UNPROCESSABLE_CONTENT", 422)


class NexoraError(Exception):
    """Base class for every expected application failure."""

    status_code: int = status.HTTP_400_BAD_REQUEST
    code: str = "nexora_error"

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}

    def to_payload(self) -> dict[str, Any]:
        return {"error": {"code": self.code, "message": self.message, "details": self.details}}


class NotFoundError(NexoraError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "not_found"


class ValidationError(NexoraError):
    status_code = HTTP_422
    code = "validation_error"


class AuthenticationError(NexoraError):
    status_code = status.HTTP_401_UNAUTHORIZED
    code = "authentication_error"


class PermissionDeniedError(NexoraError):
    status_code = status.HTTP_403_FORBIDDEN
    code = "permission_denied"


class ConflictError(NexoraError):
    status_code = status.HTTP_409_CONFLICT
    code = "conflict"


class RateLimitError(NexoraError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "rate_limited"


class ConfigurationError(NexoraError):
    """The deployment is missing something; the message says what and how to fix it."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "configuration_error"


class LLMError(NexoraError):
    status_code = status.HTTP_502_BAD_GATEWAY
    code = "llm_error"


class LLMNotConfiguredError(ConfigurationError):
    code = "llm_not_configured"


class LLMRateLimitError(LLMError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "llm_rate_limited"


class LLMAuthError(LLMError):
    status_code = status.HTTP_502_BAD_GATEWAY
    code = "llm_auth_error"


class LLMTimeoutError(LLMError):
    status_code = status.HTTP_504_GATEWAY_TIMEOUT
    code = "llm_timeout"


class LLMEmptyResponseError(LLMError):
    code = "llm_empty_response"


class LLMReasoningBudgetError(LLMEmptyResponseError):
    """Empty content because the model spent its whole budget on reasoning."""

    code = "llm_reasoning_budget"


class IngestionError(NexoraError):
    status_code = HTTP_422
    code = "ingestion_error"


class ToolPermissionError(PermissionDeniedError):
    code = "tool_permission_denied"


class WorkflowStateError(ConflictError):
    code = "workflow_state_error"


class ApprovalRequiredError(ConflictError):
    status_code = status.HTTP_409_CONFLICT
    code = "approval_required"


def register_exception_handlers(app: FastAPI) -> None:
    """Attach handlers so every error leaves the API in one shape."""

    @app.exception_handler(NexoraError)
    async def _nexora(request: Request, exc: NexoraError) -> JSONResponse:
        headers = {}
        if exc.status_code == status.HTTP_401_UNAUTHORIZED:
            headers["WWW-Authenticate"] = "Bearer"
        return JSONResponse(
            status_code=exc.status_code,
            content={**exc.to_payload(), "request_id": getattr(request.state, "request_id", "")},
            headers=headers,
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=HTTP_422,
            content={
                "error": {
                    "code": "validation_error",
                    "message": "Request validation failed",
                    # jsonable_encoder turns pydantic's ctx objects (which may hold
                # ValueError instances) into JSON-safe values.
                "details": {"fields": jsonable_encoder(exc.errors())},
                },
                "request_id": getattr(request.state, "request_id", ""),
            },
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        from app.core.logging import get_logger

        get_logger(__name__).exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "error": {
                    "code": "internal_error",
                    "message": "An unexpected error occurred. The failure has been logged.",
                    "details": {"type": type(exc).__name__},
                },
                "request_id": getattr(request.state, "request_id", ""),
            },
        )
