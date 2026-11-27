"""The single door to a language model.

Everything that generates text — chat, agents, workflows, the evaluation judge —
goes through here so that usage, cost, latency and failures are recorded exactly
once, in one place, with one shape.

It also owns the honest-failure policy: with no key configured the caller gets a
:class:`LLMNotConfiguredError` (HTTP 503 with a fix), not a fabricated answer.
"""
from __future__ import annotations

import time
from collections.abc import AsyncIterator, Sequence

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import LLMError, LLMNotConfiguredError, NexoraError
from app.core.logging import get_logger, trace_id_var
from app.db.models import User
from app.llm.factory import LLMConfig, create_provider
from app.llm.schemas import ChatRequest, LLMResponse, Message, StreamEvent, ToolSpec, Usage
from app.services import usage as usage_service
from app.services.provider_settings import active_config

logger = get_logger(__name__)


def resolve_config(db: Session, user: User | None) -> LLMConfig:
    return active_config(db, user)


def require_configured(config: LLMConfig) -> None:
    if not config.configured:
        raise LLMNotConfiguredError(
            f"No API key is configured for {config.provider}. "
            "Open Settings → LLM configuration and save a key, or set LLM_API_KEY in .env. "
            "Nothing is generated until a provider is configured.",
            details={"provider": config.provider, "model": config.model,
                     "docs": "docs/providers.md"},
        )


def build_request(
    messages: Sequence[Message],
    *,
    model: str | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
    tools: list[ToolSpec] | None = None,
    response_format: dict | None = None,
) -> ChatRequest:
    return ChatRequest(
        messages=list(messages),
        model=model,
        temperature=settings.llm_temperature if temperature is None else temperature,
        max_tokens=max_tokens or settings.max_output_tokens,
        tools=tools or [],
        response_format=response_format,
    )


async def complete(
    db: Session,
    user: User | None,
    request: ChatRequest,
    *,
    operation: str = "chat",
    config: LLMConfig | None = None,
    provider=None,
) -> LLMResponse:
    """One non-streaming completion, recorded in ``llm_usage`` either way."""
    config = config or resolve_config(db, user)
    require_configured(config)
    trace_id = trace_id_var.get()
    provider = provider or create_provider(
        config.provider, config.api_key, model=config.model, base_url=config.base_url
    )
    request.model = request.model or config.model
    started = time.perf_counter()
    owns_provider = provider is not None

    try:
        response = await provider.chat(request)
    except NexoraError as exc:
        usage_service.record_usage(
            db, usage=None, provider=config.provider, model=request.model or config.model,
            operation=operation, user=user,
            latency_ms=(time.perf_counter() - started) * 1000,
            status="error", error_code=exc.code,
            prompt_version=settings.prompt_version, trace_id=trace_id,
        )
        raise
    except Exception as exc:  # unexpected: still recorded, then re-raised
        usage_service.record_usage(
            db, usage=None, provider=config.provider, model=request.model or config.model,
            operation=operation, user=user,
            latency_ms=(time.perf_counter() - started) * 1000,
            status="error", error_code="unexpected_error",
            prompt_version=settings.prompt_version, trace_id=trace_id,
        )
        raise LLMError(f"{config.provider} call failed unexpectedly: {type(exc).__name__}") from exc
    finally:
        if owns_provider:
            await provider.aclose()

    usage_service.record_usage(
        db, usage=response.usage, provider=response.provider or config.provider,
        model=response.model or config.model, operation=operation, user=user,
        latency_ms=response.latency_ms, status="success",
        prompt_version=settings.prompt_version, trace_id=trace_id,
    )
    return response


async def stream(
    db: Session,
    user: User | None,
    request: ChatRequest,
    *,
    operation: str = "chat",
    config: LLMConfig | None = None,
) -> AsyncIterator[StreamEvent]:
    """Stream events from the provider, recording usage when the stream ends."""
    config = config or resolve_config(db, user)
    require_configured(config)
    trace_id = trace_id_var.get()
    provider = create_provider(
        config.provider, config.api_key, model=config.model, base_url=config.base_url
    )
    request.model = request.model or config.model
    started = time.perf_counter()
    final_usage: Usage | None = None
    status = "success"
    error_code = ""

    try:
        async for event in provider.stream(request):
            if event.usage is not None:
                final_usage = event.usage
            if event.type == "error":
                status, error_code = "error", "llm_stream_error"
            yield event
    except NexoraError as exc:
        status, error_code = "error", exc.code
        raise
    finally:
        await provider.aclose()
        usage_service.record_usage(
            db, usage=final_usage, provider=config.provider,
            model=request.model or config.model, operation=operation, user=user,
            latency_ms=(time.perf_counter() - started) * 1000, status=status,
            error_code=error_code, prompt_version=settings.prompt_version,
            trace_id=trace_id,
        )


async def test_provider(provider) -> dict:
    """Run the adapter's own connection test and return its verdict."""
    result = await provider.test_connection()
    try:
        await provider.aclose()
    except Exception:
        pass
    return result.as_dict()
