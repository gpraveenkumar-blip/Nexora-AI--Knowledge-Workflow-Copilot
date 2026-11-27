"""HTTP middleware: request ids, timing, rate limiting and security headers.

Order matters and is explicit in ``app.main``: request id first (so every later
log line has one), then rate limiting, then CORS.
"""
from __future__ import annotations

import time
import uuid

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse, Response

from app.core.config import settings
from app.core.logging import get_logger, request_id_var, trace_id_var
from app.core.rate_limit import ENDPOINT_COSTS, limiter
from app.observability.tracing import new_trace_id

logger = get_logger(__name__)

# Paths that must stay reachable when a client is over the limit.
EXEMPT_PATHS = ("/health", "/ready", "/docs", "/openapi.json", "/redoc", "/api/v1/health",
                "/api/v1/ready", "/api/v1/auth/login", "/api/v1/auth/register",
                "/api/v1/auth/config")


def _endpoint_key(path: str) -> str:
    cleaned = path.replace(settings.api_prefix, "").strip("/").replace("/", ".")
    for key in ENDPOINT_COSTS:
        if cleaned.startswith(key):
            return key
    return cleaned


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Assign a request id and a trace id, and record the duration."""

    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("x-request-id") or f"req-{uuid.uuid4().hex[:12]}"
        request.state.request_id = request_id
        request_token = request_id_var.set(request_id)
        trace_token = trace_id_var.set(new_trace_id())
        started = time.perf_counter()
        try:
            response: Response = await call_next(request)
        finally:
            request_id_var.reset(request_token)
            trace_id_var.reset(trace_token)

        elapsed_ms = (time.perf_counter() - started) * 1000
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Response-Time-ms"] = f"{elapsed_ms:.1f}"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if not settings.debug:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

        if elapsed_ms > 3000:
            logger.warning("Slow request",
                           extra={"extra_fields": {"path": request.url.path,
                                                   "method": request.method,
                                                   "ms": round(elapsed_ms, 1)}})
        return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Sliding-window limiter, keyed by user when known, otherwise by IP."""

    async def dispatch(self, request: Request, call_next):
        if request.url.path in EXEMPT_PATHS or request.method == "OPTIONS":
            return await call_next(request)

        client = request.client.host if request.client else "unknown"
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            client = forwarded.split(",")[0].strip()

        # The bearer token identifies the user; using it avoids one noisy client
        # exhausting a shared NAT address for everyone.
        identity = request.headers.get("authorization") or request.headers.get("x-api-key") or client
        key = f"{client}:{hash(identity) & 0xFFFF}"
        cost = ENDPOINT_COSTS.get(_endpoint_key(request.url.path), 1)
        result = limiter.check(key, cost)

        if not result.allowed:
            logger.warning("Rate limit hit",
                           extra={"extra_fields": {"path": request.url.path, "client": client}})
            return JSONResponse(
                status_code=429,
                content={"error": {"code": "rate_limited",
                                   "message": f"Too many requests. Retry in {result.retry_after}s.",
                                   "details": {"retry_after": result.retry_after}},
                         "request_id": getattr(request.state, "request_id", "")},
                headers={"Retry-After": str(result.retry_after)},
            )

        response = await call_next(request)
        response.headers["X-RateLimit-Remaining"] = str(result.remaining)
        return response
