"""Provider-neutral request and response objects.

Every adapter translates these into its own wire format and back.  Nothing
above this layer knows which vendor answered, and nothing below it knows what a
document or a chunk is.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Literal

Role = Literal["system", "user", "assistant", "tool"]


# ------------------------------------------------------------------ request
@dataclass
class Message:
    role: Role
    content: str = ""
    name: str | None = None
    tool_call_id: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)

    def to_wire(self) -> dict[str, Any]:
        """OpenAI-compatible message shape."""
        payload: dict[str, Any] = {"role": self.role, "content": self.content}
        if self.name:
            payload["name"] = self.name
        if self.tool_call_id:
            payload["tool_call_id"] = self.tool_call_id
        if self.tool_calls:
            payload["tool_calls"] = [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {
                        "name": call.name,
                        "arguments": json.dumps(call.arguments or {}),
                    },
                }
                for call in self.tool_calls
            ]
        return payload


@dataclass
class ToolSpec:
    """A function the model may call, in OpenAI's tool schema."""

    name: str
    description: str
    parameters: dict[str, Any]

    def to_wire(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


@dataclass
class ChatRequest:
    messages: list[Message]
    model: str | None = None
    temperature: float = 0.2
    max_tokens: int | None = None
    tools: list[ToolSpec] = field(default_factory=list)
    tool_choice: str | None = None
    response_format: dict[str, Any] | None = None
    stop: list[str] | None = None
    extra: dict[str, Any] = field(default_factory=dict)


# ----------------------------------------------------------------- response
@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    estimated: bool = False
    cost_usd: float = 0.0

    def as_dict(self) -> dict[str, Any]:
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": self.total_tokens or (self.input_tokens + self.output_tokens),
            "estimated": self.estimated,
            "cost_usd": round(self.cost_usd, 8),
        }


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)
    raw_arguments: str = ""

    @classmethod
    def from_wire(cls, payload: dict[str, Any]) -> ToolCall:
        function = payload.get("function", {}) or {}
        raw = function.get("arguments") or ""
        parsed: dict[str, Any] = {}
        if isinstance(raw, dict):
            parsed = raw
            raw = json.dumps(raw)
        elif raw:
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError:
                parsed = {}
        return cls(
            id=payload.get("id") or "",
            name=function.get("name") or payload.get("name") or "",
            arguments=parsed if isinstance(parsed, dict) else {},
            raw_arguments=raw if isinstance(raw, str) else json.dumps(raw),
        )


@dataclass
class LLMResponse:
    text: str
    provider: str
    model: str
    usage: Usage = field(default_factory=Usage)
    tool_calls: list[ToolCall] = field(default_factory=list)
    finish_reason: str = "stop"
    latency_ms: float = 0.0
    request_id: str = ""
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def has_tool_calls(self) -> bool:
        return bool(self.tool_calls)


@dataclass
class StreamEvent:
    """One item in a streaming response."""

    type: Literal["token", "usage", "tool_call", "done", "error"]
    text: str = ""
    usage: Usage | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)
    finish_reason: str = ""
    error: str = ""


@dataclass
class ProviderTestResult:
    ok: bool
    provider: str
    model: str
    latency_ms: float = 0.0
    message: str = ""
    error_code: str = ""
    sample: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "provider": self.provider,
            "model": self.model,
            "latency_ms": round(self.latency_ms, 1),
            "message": self.message,
            "error_code": self.error_code,
            "sample": self.sample,
        }
