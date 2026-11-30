"""Google Gemini, via the native ``generateContent`` API.

Gemini is not OpenAI-shaped: prompts are ``contents`` with ``parts``, the
system prompt is a separate ``systemInstruction``, roles are ``user``/``model``,
tool calls arrive as ``functionCall`` parts, and token counts live in
``usageMetadata``.  Translating here keeps that difference out of the rest of
the application.
"""
from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator
from typing import Any

from app.core.errors import LLMEmptyResponseError
from app.llm.base import BaseLLMProvider, iter_sse_lines
from app.llm.schemas import ChatRequest, LLMResponse, Message, StreamEvent, ToolCall, Usage


class GeminiProvider(BaseLLMProvider):
    kind = "gemini_native"

    # ------------------------------------------------------------ payload
    def build_payload(self, request: ChatRequest) -> dict[str, Any]:
        system_parts: list[str] = []
        contents: list[dict[str, Any]] = []

        for message in request.messages:
            if message.role == "system":
                if message.content:
                    system_parts.append(message.content)
                continue
            if message.role == "tool":
                contents.append({
                    "role": "user",
                    "parts": [{
                        "functionResponse": {
                            "name": message.name or "tool",
                            "response": {"result": message.content},
                        }
                    }],
                })
                continue
            parts: list[dict[str, Any]] = []
            if message.content:
                parts.append({"text": message.content})
            for call in message.tool_calls:
                parts.append({"functionCall": {"name": call.name, "args": call.arguments}})
            if parts:
                contents.append({
                    "role": "model" if message.role == "assistant" else "user",
                    "parts": parts,
                })

        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {
                "temperature": request.temperature,
            },
        }
        if request.max_tokens:
            payload["generationConfig"]["maxOutputTokens"] = request.max_tokens
        if request.stop:
            payload["generationConfig"]["stopSequences"] = request.stop
        if system_parts:
            payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}

        if request.tools:
            payload["tools"] = [{
                "functionDeclarations": [
                    {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": _clean_schema(tool.parameters),
                    }
                    for tool in request.tools
                ]
            }]

        if request.response_format:
            fmt = request.response_format
            if fmt.get("type") in {"json_object", "json_schema"}:
                payload["generationConfig"]["responseMimeType"] = "application/json"
                schema = fmt.get("json_schema", {}).get("schema") if fmt.get("type") == "json_schema" else None
                if schema:
                    payload["generationConfig"]["responseSchema"] = _clean_schema(schema)

        payload.update(request.extra or {})
        return payload

    def headers(self) -> dict[str, str]:
        # Gemini accepts the key as a header; keeping it out of the URL avoids
        # leaking it into access logs and proxy traces.
        return {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "x-goog-api-key": self.api_key,
        }

    def url(self, path: str) -> str:
        return f"{self.base_url}/{path.lstrip('/')}"

    def model_path(self, model: str, verb: str) -> str:
        name = model[7:] if model.startswith("models/") else model
        return f"models/{name}:{verb}"

    # --------------------------------------------------------------- chat
    async def chat(self, request: ChatRequest) -> LLMResponse:
        started = time.perf_counter()
        model = request.model or self.model
        payload = self.build_payload(request)
        response = await self._request("POST", self.model_path(model, "generateContent"), json_body=payload)
        try:
            data = response.json()
        except json.JSONDecodeError as exc:
            from app.core.errors import LLMError

            raise LLMError(
                "Gemini returned a non-JSON response.",
                details={"provider": self.name, "body": response.text[:300]},
            ) from exc

        candidates = data.get("candidates") or []
        if not candidates:
            feedback = data.get("promptFeedback") or {}
            raise LLMEmptyResponseError(
                "Gemini returned no candidates"
                + (f" (blocked: {feedback.get('blockReason')})" if feedback.get("blockReason") else "."),
                details={"provider": self.name, "feedback": feedback},
            )

        candidate = candidates[0]
        parts = (candidate.get("content") or {}).get("parts") or []
        text = "".join(part.get("text", "") for part in parts if "text" in part)
        tool_calls = [
            ToolCall(id=f"gemini_{index}", name=part["functionCall"].get("name", ""),
                     arguments=part["functionCall"].get("args") or {})
            for index, part in enumerate(parts)
            if "functionCall" in part
        ]

        if not text.strip() and not tool_calls:
            self.require_text(text, (candidate.get("finishReason") or "").upper())

        usage = self.parse_usage(data.get("usageMetadata") or {}, request, text)
        return LLMResponse(
            text=text.strip(),
            provider=self.name,
            model=data.get("modelVersion") or model,
            usage=usage,
            tool_calls=tool_calls,
            finish_reason=(candidate.get("finishReason") or "stop").lower(),
            latency_ms=(time.perf_counter() - started) * 1000,
            request_id=data.get("responseId") or "",
            raw={"usage_metadata": data.get("usageMetadata") or {}},
        )

    # ------------------------------------------------------------- stream
    async def stream(self, request: ChatRequest) -> AsyncIterator[StreamEvent]:
        model = request.model or self.model
        payload = self.build_payload(request)
        response = await self._request(
            "POST", f"{self.model_path(model, 'streamGenerateContent')}?alt=sse",
            json_body=payload, stream=True,
        )

        collected: list[str] = []
        calls: list[ToolCall] = []
        finish_reason = ""
        usage: Usage | None = None

        try:
            async for raw in iter_sse_lines(response):
                try:
                    event = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                for candidate in event.get("candidates") or []:
                    for part in (candidate.get("content") or {}).get("parts") or []:
                        if part.get("text"):
                            collected.append(part["text"])
                            yield StreamEvent(type="token", text=part["text"])
                        if "functionCall" in part:
                            calls.append(
                                ToolCall(id=f"gemini_{len(calls)}",
                                         name=part["functionCall"].get("name", ""),
                                         arguments=part["functionCall"].get("args") or {})
                            )
                    if candidate.get("finishReason"):
                        finish_reason = candidate["finishReason"].lower()
                if event.get("usageMetadata"):
                    usage = self.parse_usage(event["usageMetadata"], request, "".join(collected))
        finally:
            await response.aclose()

        if calls:
            yield StreamEvent(type="tool_call", tool_calls=calls)
        final_usage = usage or self.estimate_usage(request, "".join(collected))
        yield StreamEvent(type="usage", usage=final_usage)
        yield StreamEvent(type="done", text="".join(collected), usage=final_usage,
                          finish_reason=finish_reason or "stop")

    # -------------------------------------------------------------- usage
    def parse_usage(self, metadata: dict[str, Any], request: ChatRequest, text: str) -> Usage:
        prompt = metadata.get("promptTokenCount") or 0
        completion = metadata.get("candidatesTokenCount") or 0
        if not prompt and not completion:
            return self.estimate_usage(request, text)
        return self.build_usage(int(prompt), int(completion))


def _clean_schema(schema: dict[str, Any] | None) -> dict[str, Any]:
    """Gemini rejects several JSON-Schema keywords; drop them recursively."""
    if not isinstance(schema, dict):
        return {"type": "object", "properties": {}}
    banned = {"additionalProperties", "$schema", "$id", "default", "examples", "title"}
    cleaned: dict[str, Any] = {}
    for key, value in schema.items():
        if key in banned:
            continue
        if key == "properties" and isinstance(value, dict):
            cleaned[key] = {name: _clean_schema(sub) for name, sub in value.items()}
        elif key in {"items", "anyOf", "allOf", "oneOf"}:
            if isinstance(value, dict):
                cleaned[key] = _clean_schema(value)
            elif isinstance(value, list):
                cleaned[key] = [_clean_schema(item) if isinstance(item, dict) else item for item in value]
        else:
            cleaned[key] = value
    return cleaned


def gemini_message(role: str, content: str) -> Message:
    return Message(role=role, content=content)
