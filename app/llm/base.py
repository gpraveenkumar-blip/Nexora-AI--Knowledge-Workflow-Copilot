"""The provider contract plus the HTTP machinery every adapter shares.

Design notes
------------
* One ``httpx.AsyncClient`` per provider instance, closed by :meth:`aclose`.
  Tests inject a client backed by ``httpx.MockTransport``, so every adapter can
  be exercised without a network or a paid key.
* Retries are explicit and bounded: 429 / 5xx / timeout only, exponential
  backoff with jitter, ``Retry-After`` honoured when the vendor sends it.
* Errors are translated into the application's own error types so the API layer
  reports "the provider key is invalid" instead of "502 Bad Gateway".
"""
from __future__ import annotations

import asyncio
import json
import random
import time
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.core.errors import (
    LLMAuthError,
    LLMEmptyResponseError,
    LLMError,
    LLMRateLimitError,
    LLMReasoningBudgetError,
    LLMTimeoutError,
    ValidationError,
)
from app.core.logging import get_logger
from app.core.text import approx_tokens
from app.llm.registry import ProviderSpec, estimate_cost
from app.llm.schemas import (
    ChatRequest,
    LLMResponse,
    Message,
    ProviderTestResult,
    StreamEvent,
    Usage,
)

logger = get_logger(__name__)

RETRYABLE_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}


# Budget for the "Test connection" probe. 16 tokens was enough for a plain chat
# model, but a reasoning model (Sarvam-105B, o-series, R1) spends the whole
# budget thinking and returns empty content — which looked like a broken key.
PROBE_MAX_TOKENS = 256


class BaseLLMProvider(ABC):
    """Adapter base class. Subclasses implement :meth:`chat` and :meth:`stream`."""

    kind = "base"

    def __init__(
        self,
        spec: ProviderSpec,
        api_key: str,
        model: str | None = None,
        base_url: str | None = None,
        timeout: int = 60,
        max_retries: int = 3,
        backoff: float = 1.5,
        client: httpx.AsyncClient | None = None,
        default_headers: dict[str, str] | None = None,
    ) -> None:
        self.spec = spec
        self.name = spec.name
        self.api_key = (api_key or "").strip()
        self.model = (model or spec.default_model or "").strip()
        self.base_url = (base_url or spec.base_url or "").rstrip("/")
        self.timeout = timeout
        self.max_retries = max(0, max_retries)
        self.backoff = max(0.1, backoff)
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(timeout),
            follow_redirects=True,
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
        )
        self._extra_headers = dict(spec.default_headers or {})
        self._extra_headers.update(default_headers or {})

    # ------------------------------------------------------------ lifecycle
    async def aclose(self) -> None:
        if self._owns_client and not self._client.is_closed:
            await self._client.aclose()

    async def __aenter__(self) -> BaseLLMProvider:
        return self

    async def __aexit__(self, *exc_info) -> None:
        await self.aclose()

    # -------------------------------------------------------------- headers
    def headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.spec.auth_style == "bearer":
            headers["Authorization"] = f"Bearer {self.api_key}"
        elif self.spec.auth_style == "x-api-key":
            headers["x-api-key"] = self.api_key
        for key, value in self._extra_headers.items():
            headers[key] = value.replace("{api_key}", self.api_key) if "{api_key}" in value else value
        return headers

    def url(self, path: str) -> str:
        if not self.base_url:
            raise ValidationError(
                f"{self.spec.label} needs a base URL. Set LLM_BASE_URL "
                "(for example https://your-gateway.example.com/v1)."
            )
        return f"{self.base_url}/{path.lstrip('/')}"

    # ----------------------------------------------------------------- http
    async def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        stream: bool = False,
    ) -> httpx.Response:
        """POST/GET with bounded retries and translated errors."""
        if not self.api_key and self.spec.name != "custom":
            raise LLMAuthError(
                f"No API key configured for {self.spec.label}. "
                f"Add it in Settings, or set LLM_API_KEY / {self.spec.env_var} in .env.",
                details={"provider": self.spec.name},
            )

        url = self.url(path)
        attempt = 0
        last_error: Exception | None = None

        while attempt <= self.max_retries:
            started = time.perf_counter()
            try:
                request = self._client.build_request(
                    method, url, headers=self.headers(), json=json_body
                )
                response = await self._client.send(request, stream=stream)
                elapsed = (time.perf_counter() - started) * 1000
                if response.status_code < 400:
                    logger.debug(
                        "llm request ok",
                        extra={"extra_fields": {
                            "provider": self.name, "status": response.status_code,
                            "latency_ms": round(elapsed, 1), "model": self.model,
                        }},
                    )
                    return response

                body = (await response.aread()).decode("utf-8", "replace") if stream else response.text
                if response.status_code in RETRYABLE_STATUS and attempt < self.max_retries:
                    delay = self._retry_delay(attempt, response)
                    logger.warning(
                        "llm retryable error",
                        extra={"extra_fields": {
                            "provider": self.name, "status": response.status_code,
                            "attempt": attempt + 1, "delay_s": round(delay, 2),
                        }},
                    )
                    await asyncio.sleep(delay)
                    attempt += 1
                    continue
                raise self._translate_error(response.status_code, body)

            except httpx.TimeoutException as exc:
                last_error = exc
                if attempt < self.max_retries:
                    await asyncio.sleep(self._retry_delay(attempt, None))
                    attempt += 1
                    continue
                raise LLMTimeoutError(
                    f"{self.spec.label} did not respond within {self.timeout}s. "
                    "Increase REQUEST_TIMEOUT or try a smaller model.",
                    details={"provider": self.name, "timeout_s": self.timeout},
                ) from exc
            except httpx.HTTPError as exc:
                last_error = exc
                if attempt < self.max_retries:
                    await asyncio.sleep(self._retry_delay(attempt, None))
                    attempt += 1
                    continue
                raise LLMError(
                    f"Could not reach {self.spec.label} at {self.base_url}: "
                    f"{type(exc).__name__} — {_connect_reason(exc)}.",
                    details={"provider": self.name, "base_url": self.base_url,
                             "error": type(exc).__name__},
                ) from exc

        raise LLMError(
            f"{self.spec.label} request failed after {self.max_retries + 1} attempts.",
            details={"provider": self.name, "reason": str(last_error or "")},
        )

    def _retry_delay(self, attempt: int, response: httpx.Response | None) -> float:
        if response is not None:
            header = response.headers.get("retry-after")
            if header:
                try:
                    return min(float(header), 30.0)
                except ValueError:
                    pass
        base = self.backoff ** attempt
        return min(base + random.uniform(0, 0.25), 20.0)

    def _translate_error(self, status_code: int, body: str) -> LLMError:
        """Map a vendor status onto our error vocabulary, keeping the vendor message."""
        detail = _extract_error_message(body)
        provider = self.spec.label
        details = {"provider": self.name, "status": status_code, "vendor_message": detail[:600]}

        if status_code in (401, 403):
            return LLMAuthError(
                f"{provider} rejected the API key ({status_code}). "
                f"Verify it in Settings → LLM configuration. Vendor said: {detail[:200]}",
                details=details,
            )
        if status_code == 429:
            return LLMRateLimitError(
                f"{provider} rate limit reached. Wait a moment or choose another model.",
                details=details,
            )
        if status_code == 404:
            return LLMError(
                f"{provider} does not recognise model '{self.model}' or the endpoint path. "
                f"Pick a different model. Vendor said: {detail[:200]}",
                details=details,
            )
        if status_code == 400:
            return LLMError(
                f"{provider} rejected the request (400): {detail[:300]}",
                details=details,
            )
        if status_code in (413,):
            return LLMError(
                f"{provider} rejected the request as too large. Reduce context or MAX_OUTPUT_TOKENS.",
                details=details,
            )
        return LLMError(
            f"{provider} returned HTTP {status_code}: {detail[:300]}", details=details
        )

    # ------------------------------------------------------------- usage
    def build_usage(self, input_tokens: int, output_tokens: int, estimated: bool = False) -> Usage:
        cost, known = estimate_cost(self.name, self.model, input_tokens, output_tokens)
        return Usage(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=input_tokens + output_tokens,
            estimated=estimated,
            cost_usd=cost if known else 0.0,
        )

    @staticmethod
    def estimate_usage(request: ChatRequest, text: str) -> Usage:
        prompt = "\n".join(m.content or "" for m in request.messages)
        return Usage(
            input_tokens=approx_tokens(prompt),
            output_tokens=approx_tokens(text),
            total_tokens=approx_tokens(prompt) + approx_tokens(text),
            estimated=True,
        )

    # ---------------------------------------------------------- interface
    @abstractmethod
    async def chat(self, request: ChatRequest) -> LLMResponse:
        """Single completion."""

    @abstractmethod
    async def stream(self, request: ChatRequest) -> AsyncIterator[StreamEvent]:
        """Yield tokens as they arrive, then a final ``done`` event with usage."""

    # ------------------------------------------------------------- health
    async def test_connection(self) -> ProviderTestResult:
        """A cheap, real call: proves the key, the model and the network path."""
        started = time.perf_counter()
        try:
            response = await self.chat(
                ChatRequest(
                    messages=[Message(role="user", content="Reply with the single word: ok")],
                    model=self.model,
                    temperature=0.0,
                    max_tokens=PROBE_MAX_TOKENS,
                )
            )
        except LLMError as exc:
            return ProviderTestResult(
                ok=False,
                provider=self.name,
                model=self.model,
                latency_ms=(time.perf_counter() - started) * 1000,
                message=exc.message,
                error_code=exc.code,
            )
        latency = (time.perf_counter() - started) * 1000
        text = response.text.strip()
        if text:
            return ProviderTestResult(
                ok=True, provider=self.name, model=response.model,
                latency_ms=latency, message="Connection successful", sample=text[:120],
            )
        truncated = response.finish_reason in ("length", "max_tokens", "MAX_TOKENS")
        message = (
            f"The key works, but {self.spec.label} returned no text: the model used the "
            f"whole {PROBE_MAX_TOKENS}-token probe on reasoning. Raise MAX_OUTPUT_TOKENS "
            "for chat, or pick a non-reasoning model."
            if truncated else
            "Provider returned an empty response"
        )
        return ProviderTestResult(
            ok=False, provider=self.name, model=response.model, latency_ms=latency,
            message=message, error_code="llm_reasoning_budget" if truncated else "llm_empty_response",
        )

    # ------------------------------------------------------------- helpers
    def require_text(self, text: str, finish_reason: str = "stop") -> str:
        if not text or not text.strip():
            if finish_reason in ("length", "max_tokens", "MAX_TOKENS"):
                raise LLMReasoningBudgetError(
                    f"{self.spec.label} returned no text: the model used its whole output "
                    "budget on reasoning before answering. Raise MAX_OUTPUT_TOKENS, or use "
                    "a non-reasoning model for this provider.",
                    details={"provider": self.name, "model": self.model,
                             "finish_reason": finish_reason},
                )
            raise LLMEmptyResponseError(
                f"{self.spec.label} returned an empty response. "
                "Try another model, or raise MAX_OUTPUT_TOKENS.",
                details={"provider": self.name, "model": self.model},
            )
        return text.strip()


def _connect_reason(exc: Exception) -> str:
    """Turn a transport exception into the one sentence a user can act on."""
    text = str(exc).lower()
    if isinstance(exc, httpx.ConnectTimeout) or "timed out" in text:
        return "the connection timed out — wrong port, or a firewall is dropping it"
    if "name or service not known" in text or "nodename nor servname" in text \
            or "temporary failure in name resolution" in text:
        return "the hostname does not resolve — check the base URL for a typo"
    if "connection refused" in text or "connect call failed" in text:
        return "the port is closed — is the server running, and bound to 0.0.0.0?"
    if "certificate" in text or "ssl" in text:
        return "TLS failed — the URL scheme or certificate is wrong"
    return "check the base URL, the port, and that the container can reach it"


def _extract_error_message(body: str) -> str:
    """Pull the human-readable message out of a vendor error envelope."""
    if not body:
        return "no response body"
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return body.strip()[:400]
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            return str(error.get("message") or error.get("type") or error)[:400]
        if isinstance(error, str):
            return error[:400]
        for key in ("message", "detail", "error_description"):
            if key in payload:
                return str(payload[key])[:400]
    return json.dumps(payload)[:400]


async def iter_sse_lines(response: httpx.Response) -> AsyncIterator[str]:
    """Yield the ``data:`` payloads of a server-sent-event stream."""
    async for raw in response.aiter_lines():
        line = raw.strip()
        if not line or line.startswith(":"):
            continue
        if line.startswith("data:"):
            payload = line[5:].strip()
            if payload == "[DONE]":
                return
            yield payload
        elif line.startswith("{"):
            # Some gateways omit the "data:" prefix.
            yield line
