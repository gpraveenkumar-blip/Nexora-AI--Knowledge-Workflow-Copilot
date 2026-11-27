"""HTTP transport for the NEXORA API.

One place that knows about base URLs, bearer tokens, error envelopes and SSE.
Every page goes through this, so error handling and auth behave identically
everywhere instead of being re-invented per page.
"""
from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import httpx

from frontend.config import API_BASE_URL, REQUEST_TIMEOUT


@dataclass
class ApiError(Exception):
    """A failure the user should see, with the backend's own message."""

    message: str
    status_code: int = 0
    code: str = "api_error"
    details: dict[str, Any] = field(default_factory=dict)

    def __str__(self) -> str:  # pragma: no cover - display helper
        return self.message

    @property
    def is_auth_error(self) -> bool:
        return self.status_code == 401

    @property
    def is_permission_error(self) -> bool:
        return self.status_code == 403


class ApiClient:
    def __init__(self, base_url: str = API_BASE_URL, token: str = "") -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token

    # ----------------------------------------------------------- transport
    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def request(self, method: str, path: str, *, params: dict | None = None,
                json_body: dict | None = None, files=None, timeout: float | None = None
                ) -> dict[str, Any]:
        url = f"{self.base_url}/{path.lstrip('/')}"
        try:
            with httpx.Client(timeout=timeout or REQUEST_TIMEOUT) as client:
                response = client.request(method, url, headers=self._headers(),
                                          params=params, json=json_body, files=files)
        except httpx.ConnectError as exc:
            raise ApiError(
                f"Cannot reach the backend at {self.base_url}. "
                "Start it with: uvicorn app.main:app --reload",
                status_code=0, code="backend_unreachable",
            ) from exc
        except httpx.TimeoutException as exc:
            raise ApiError("The backend took too long to respond.", code="timeout") from exc

        if response.status_code >= 400:
            raise self._error_from(response)
        if not response.content:
            return {}
        try:
            return response.json()
        except json.JSONDecodeError as exc:
            raise ApiError("The backend returned a non-JSON response.",
                           status_code=response.status_code) from exc

    @staticmethod
    def _error_from(response: httpx.Response) -> ApiError:
        try:
            payload = response.json()
        except Exception:
            return ApiError(f"HTTP {response.status_code}: {response.text[:200]}",
                            status_code=response.status_code)
        error = payload.get("error") or {}
        message = error.get("message") or payload.get("detail") or f"HTTP {response.status_code}"
        if isinstance(message, list):  # FastAPI validation detail list
            message = "; ".join(str(item.get("msg", item)) for item in message)
        return ApiError(str(message), status_code=response.status_code,
                        code=error.get("code", "api_error"),
                        details=error.get("details", {}))

    # ------------------------------------------------------------- verbs
    def get(self, path: str, **params) -> dict:
        return self.request("GET", path, params=params or None)

    def post(self, path: str, json_body: dict | None = None, **params) -> dict:
        return self.request("POST", path, json_body=json_body, params=params or None)

    def patch(self, path: str, json_body: dict | None = None) -> dict:
        return self.request("PATCH", path, json_body=json_body)

    def delete(self, path: str) -> dict:
        return self.request("DELETE", path)

    def upload(self, path: str, files: list[tuple[str, bytes, str]]) -> dict:
        return self.request("POST", path, files=[("files", item) for item in files],
                            timeout=REQUEST_TIMEOUT)

    # -------------------------------------------------------------- SSE
    def stream(self, path: str, params: dict | None = None) -> Iterator[tuple[str, dict]]:
        """Yield ``(event, data)`` pairs from a server-sent-event endpoint."""
        url = f"{self.base_url}/{path.lstrip('/')}"
        with httpx.Client(timeout=REQUEST_TIMEOUT) as client:
            try:
                with client.stream("GET", url, headers=self._headers(), params=params) as response:
                    if response.status_code >= 400:
                        response.read()
                        raise self._error_from(response)
                    event = "message"
                    for line in response.iter_lines():
                        if not line:
                            continue
                        if line.startswith("event:"):
                            event = line[6:].strip()
                        elif line.startswith("data:"):
                            raw = line[5:].strip()
                            try:
                                yield event, json.loads(raw)
                            except json.JSONDecodeError:
                                yield event, {"text": raw}
            except httpx.ConnectError as exc:
                raise ApiError(f"Cannot reach the backend at {self.base_url}.",
                               code="backend_unreachable") from exc


def client_for(token: str) -> ApiClient:
    return ApiClient(token=token)
