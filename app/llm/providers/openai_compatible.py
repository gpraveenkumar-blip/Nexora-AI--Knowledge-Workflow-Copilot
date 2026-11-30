"""Shared implementation for every OpenAI-shaped chat-completions API.

Groq, OpenAI, Sarvam, OpenRouter, Together, Cerebras, Mistral and any custom
gateway speak the same dialect: ``POST {base}/chat/completions`` with a
``messages`` array.  They differ in headers, default models and which optional
fields they accept, so those are class attributes a subclass overrides rather
than branches scattered through the request code.
"""
from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

from app.llm.base import BaseLLMProvider, iter_sse_lines
from app.llm.schemas import ChatRequest, LLMResponse, StreamEvent, ToolCall, Usage


class OpenAICompatibleProvider(BaseLLMProvider):
    kind = "openai_compatible"

    #: name of the output-token field this vendor expects
    token_param: str = "max_tokens"
    #: some vendors reject unknown fields outright
    accepts_stream_options: bool = True
    accepts_tool_choice: bool = True
    accepts_json_schema: bool = False
    #: extra body fields a vendor requires (e.g. Together's repetition penalty)
    extra_body: dict[str, Any] = {}

    # ---------------------------------------------------------- payloads
    def build_payload(self, request: ChatRequest, stream: bool) -> dict[str, Any]:
        model = request.model or self.model
        if not model:
            from app.core.errors import ValidationError

            raise ValidationError(
                f"No model selected for {self.spec.label}. Set LLM_MODEL or choose one in Settings.",
                details={"provider": self.name},
            )

        payload: dict[str, Any] = {
            "model": model,
            "messages": [message.to_wire() for message in request.messages],
            "temperature": request.temperature,
            "stream": stream,
        }
        if request.max_tokens:
            payload[self.token_param] = request.max_tokens
        if request.stop:
            payload["stop"] = request.stop

        if request.tools:
            payload["tools"] = [tool.to_wire() for tool in request.tools]
            if request.tool_choice and self.accepts_tool_choice:
                payload["tool_choice"] = request.tool_choice

        if request.response_format and self.spec.supports_json_mode:
            fmt = dict(request.response_format)
            if fmt.get("type") == "json_schema" and not self.accepts_json_schema:
                fmt = {"type": "json_object"}
            payload["response_format"] = fmt

        if stream and self.accepts_stream_options:
            payload["stream_options"] = {"include_usage": True}

        payload.update(self.extra_body)
        payload.update(request.extra or {})
        return payload

    def parse_usage(self, payload: dict[str, Any], request: ChatRequest, text: str) -> Usage:
        usage = payload.get("usage") or {}
        input_tokens = usage.get("prompt_tokens") or usage.get("input_tokens") or 0
        output_tokens = usage.get("completion_tokens") or usage.get("output_tokens") or 0
        if not input_tokens and not output_tokens:
            return self.estimate_usage(request, text)
        return self.build_usage(int(input_tokens), int(output_tokens))

    # --------------------------------------------------------------- chat
    async def chat(self, request: ChatRequest) -> LLMResponse:
        import time

        started = time.perf_counter()
        payload = self.build_payload(request, stream=False)
        response = await self._request("POST", "chat/completions", json_body=payload)
        try:
            data = response.json()
        except json.JSONDecodeError as exc:
            from app.core.errors import LLMError

            raise LLMError(
                f"{self.spec.label} returned a response that is not JSON.",
                details={"provider": self.name, "body": response.text[:300]},
            ) from exc

        if "choices" not in data or not data["choices"]:
            from app.core.errors import LLMEmptyResponseError

            raise LLMEmptyResponseError(
                f"{self.spec.label} returned no choices. "
                f"Vendor payload: {json.dumps(data)[:300]}",
                details={"provider": self.name},
            )

        choice = data["choices"][0]
        message = choice.get("message") or {}
        text = message.get("content") or ""
        if isinstance(text, list):  # some gateways return content parts
            text = "".join(part.get("text", "") for part in text if isinstance(part, dict))

        tool_calls = [ToolCall.from_wire(call) for call in (message.get("tool_calls") or [])]
        if not text.strip() and not tool_calls:
            # A model may legitimately answer with an empty string; the caller
            # decides. We surface it as an empty response, never as a fake answer.
            self.require_text(text, choice.get("finish_reason") or "stop")

        return LLMResponse(
            text=text.strip(),
            provider=self.name,
            model=data.get("model") or payload["model"],
            usage=self.parse_usage(data, request, text),
            tool_calls=tool_calls,
            finish_reason=choice.get("finish_reason") or "stop",
            latency_ms=(time.perf_counter() - started) * 1000,
            request_id=data.get("id") or "",
            raw={k: v for k, v in data.items() if k != "choices"},
        )

    # ------------------------------------------------------------- stream
    async def stream(self, request: ChatRequest) -> AsyncIterator[StreamEvent]:
        payload = self.build_payload(request, stream=True)
        response = await self._request("POST", "chat/completions", json_body=payload, stream=True)

        collected: list[str] = []
        calls: dict[int, dict[str, Any]] = {}
        finish_reason = ""
        usage: Usage | None = None

        try:
            async for raw in iter_sse_lines(response):
                try:
                    event = json.loads(raw)
                except json.JSONDecodeError:
                    continue

                if event.get("usage"):
                    usage = self.parse_usage(event, request, "".join(collected))

                for choice in event.get("choices") or []:
                    delta = choice.get("delta") or {}
                    piece = delta.get("content")
                    if isinstance(piece, list):
                        piece = "".join(p.get("text", "") for p in piece if isinstance(p, dict))
                    if piece:
                        collected.append(piece)
                        yield StreamEvent(type="token", text=piece)

                    for call in delta.get("tool_calls") or []:
                        index = call.get("index", 0)
                        slot = calls.setdefault(index, {"id": "", "name": "", "arguments": ""})
                        if call.get("id"):
                            slot["id"] = call["id"]
                        function = call.get("function") or {}
                        if function.get("name"):
                            slot["name"] += function["name"]
                        if function.get("arguments"):
                            slot["arguments"] += function["arguments"]

                    if choice.get("finish_reason"):
                        finish_reason = choice["finish_reason"]
        finally:
            await response.aclose()

        text = "".join(collected)
        tool_calls: list[ToolCall] = []
        for index in sorted(calls):
            slot = calls[index]
            if not slot["name"]:
                continue
            tool_calls.append(
                ToolCall.from_wire({
                    "id": slot["id"] or f"call_{index}",
                    "function": {"name": slot["name"], "arguments": slot["arguments"]},
                })
            )

        if tool_calls:
            yield StreamEvent(type="tool_call", tool_calls=tool_calls)

        final_usage = usage or self.estimate_usage(request, text)
        yield StreamEvent(type="usage", usage=final_usage)
        yield StreamEvent(
            type="done",
            text=text,
            usage=final_usage,
            finish_reason=finish_reason or "stop",
        )
