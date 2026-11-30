"""Provider adapters, exercised against a mocked HTTP transport.

No network and no paid key: ``httpx.MockTransport`` answers instead.  Each test
asserts what the adapter actually sent (URL, headers, body) and how it mapped the
reply, which is the part that breaks when a vendor changes shape.
"""
from __future__ import annotations

import json

import httpx
import pytest

from app.core.errors import (
    LLMAuthError,
    LLMEmptyResponseError,
    LLMError,
    LLMRateLimitError,
    LLMTimeoutError,
)
from app.llm.factory import create_provider
from app.llm.registry import PROVIDERS, estimate_cost, get_spec
from app.llm.schemas import ChatRequest, Message, ToolSpec

OPENAI_STYLE_REPLY = {
    "id": "chatcmpl-test",
    "model": "test-model",
    "choices": [
        {
            "index": 0,
            "message": {"role": "assistant", "content": "The policy covers 30 days."},
            "finish_reason": "stop",
        }
    ],
    "usage": {"prompt_tokens": 120, "completion_tokens": 12, "total_tokens": 132},
}


def make_client(handler, status_sequence=None):
    """Build an httpx client whose transport is the given handler."""
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def json_response(payload: dict, status_code: int = 200) -> httpx.Response:
    return httpx.Response(status_code, json=payload)


def request_of() -> ChatRequest:
    return ChatRequest(
        messages=[
            Message(role="system", content="You answer from the context only."),
            Message(role="user", content="How long is the return window?"),
        ],
        temperature=0.0,
        max_tokens=256,
    )


@pytest.mark.asyncio
async def test_groq_sends_bearer_and_correct_model():
    seen: dict = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["headers"] = dict(request.headers)
        seen["body"] = json.loads(request.content)
        return json_response(OPENAI_STYLE_REPLY)

    provider = create_provider("groq", "gsk_test_key", model="llama-3.3-70b-versatile",
                               client=make_client(handler))
    result = await provider.chat(request_of())

    assert seen["url"].endswith("/chat/completions")
    assert seen["headers"]["authorization"] == "Bearer gsk_test_key"
    assert seen["body"]["model"] == "llama-3.3-70b-versatile"
    assert seen["body"]["stream"] is False
    # Groq uses the modern output-token field.
    assert seen["body"]["max_completion_tokens"] == 256
    assert "max_tokens" not in seen["body"]
    assert result.text == "The policy covers 30 days."
    assert result.usage.input_tokens == 120
    assert result.usage.output_tokens == 12
    assert result.provider == "groq"
    await provider.aclose()


@pytest.mark.asyncio
async def test_sarvam_sends_subscription_key_header():
    seen: dict = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        seen["headers"] = dict(request.headers)
        seen["url"] = str(request.url)
        return json_response(OPENAI_STYLE_REPLY)

    provider = create_provider("sarvam", "sarvam_test_key", client=make_client(handler))
    await provider.chat(request_of())

    assert seen["headers"]["api-subscription-key"] == "sarvam_test_key"
    assert seen["headers"]["authorization"] == "Bearer sarvam_test_key"
    assert "api.sarvam.ai" in seen["url"]
    await provider.aclose()


@pytest.mark.asyncio
async def test_openrouter_sends_attribution_headers():
    seen: dict = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        seen["headers"] = dict(request.headers)
        return json_response(OPENAI_STYLE_REPLY)

    provider = create_provider("openrouter", "or_test", client=make_client(handler))
    await provider.chat(request_of())
    assert seen["headers"]["x-title"] == "NEXORA AI"
    await provider.aclose()


@pytest.mark.asyncio
async def test_tools_are_serialised_in_openai_shape():
    seen: dict = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return json_response({
            "id": "x", "model": "m",
            "choices": [{
                "message": {
                    "role": "assistant", "content": "",
                    "tool_calls": [{
                        "id": "call_1", "type": "function",
                        "function": {"name": "calculator", "arguments": "{\"expression\": \"2+2\"}"},
                    }],
                },
                "finish_reason": "tool_calls",
            }],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        })

    request = request_of()
    request.tools = [ToolSpec(name="calculator", description="Add numbers",
                              parameters={"type": "object", "properties": {}})]
    provider = create_provider("openai", "sk-test", client=make_client(handler))
    result = await provider.chat(request)

    assert seen["body"]["tools"][0]["function"]["name"] == "calculator"
    assert result.has_tool_calls
    assert result.tool_calls[0].name == "calculator"
    assert result.tool_calls[0].arguments == {"expression": "2+2"}
    await provider.aclose()


@pytest.mark.asyncio
async def test_gemini_native_request_and_response_shape():
    seen: dict = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["headers"] = dict(request.headers)
        seen["body"] = json.loads(request.content)
        return json_response({
            "candidates": [{
                "content": {"parts": [{"text": "Thirty days."}], "role": "model"},
                "finishReason": "STOP",
            }],
            "usageMetadata": {"promptTokenCount": 50, "candidatesTokenCount": 4},
            "modelVersion": "gemini-2.0-flash",
        })

    provider = create_provider("gemini", "AIza_test", model="gemini-2.0-flash",
                               client=make_client(handler))
    result = await provider.chat(request_of())

    assert ":generateContent" in seen["url"]
    assert "models/gemini-2.0-flash" in seen["url"]
    assert seen["headers"]["x-goog-api-key"] == "AIza_test"
    # Native shape: contents/parts plus a separate systemInstruction.
    assert seen["body"]["contents"][0]["role"] == "user"
    assert seen["body"]["contents"][0]["parts"][0]["text"].startswith("How long")
    assert seen["body"]["systemInstruction"]["parts"][0]["text"].startswith("You answer")
    assert seen["body"]["generationConfig"]["maxOutputTokens"] == 256
    assert result.text == "Thirty days."
    assert result.usage.input_tokens == 50
    await provider.aclose()


@pytest.mark.asyncio
async def test_invalid_key_maps_to_auth_error_with_guidance():
    async def handler(request: httpx.Request) -> httpx.Response:
        return json_response({"error": {"message": "Invalid API Key"}}, status_code=401)

    provider = create_provider("groq", "gsk_bad", client=make_client(handler))
    with pytest.raises(LLMAuthError) as excinfo:
        await provider.chat(request_of())
    assert "rejected the API key" in excinfo.value.message
    assert "Invalid API Key" in excinfo.value.details["vendor_message"]
    await provider.aclose()


@pytest.mark.asyncio
async def test_rate_limit_maps_to_rate_limit_error():
    async def handler(request: httpx.Request) -> httpx.Response:
        return json_response({"error": {"message": "rate limited"}}, status_code=429)

    provider = create_provider("groq", "gsk_key", client=make_client(handler), max_retries=0)
    with pytest.raises(LLMRateLimitError):
        await provider.chat(request_of())
    await provider.aclose()


@pytest.mark.asyncio
async def test_server_error_is_retried_then_succeeds():
    calls = {"n": 0}

    async def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return json_response({"error": {"message": "overloaded"}}, status_code=503)
        return json_response(OPENAI_STYLE_REPLY)

    provider = create_provider("groq", "gsk_key", client=make_client(handler),
                               max_retries=2, backoff=1.0)
    result = await provider.chat(request_of())
    assert calls["n"] == 2
    assert result.text
    await provider.aclose()


@pytest.mark.asyncio
async def test_unknown_model_reports_the_model_name():
    async def handler(request: httpx.Request) -> httpx.Response:
        return json_response({"error": {"message": "model_not_found"}}, status_code=404)

    provider = create_provider("openai", "sk-key", model="gpt-9-ultra",
                               client=make_client(handler), max_retries=0)
    with pytest.raises(LLMError) as excinfo:
        await provider.chat(request_of())
    assert "gpt-9-ultra" in excinfo.value.message
    await provider.aclose()


@pytest.mark.asyncio
async def test_timeout_is_reported_as_a_timeout():
    async def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("too slow", request=request)

    provider = create_provider("groq", "gsk_key", client=make_client(handler),
                               max_retries=0, timeout=1)
    with pytest.raises(LLMTimeoutError):
        await provider.chat(request_of())
    await provider.aclose()


@pytest.mark.asyncio
async def test_empty_completion_is_not_a_fake_answer():
    async def handler(request: httpx.Request) -> httpx.Response:
        return json_response({
            "id": "x", "model": "m",
            "choices": [{"message": {"role": "assistant", "content": ""}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 0},
        })

    provider = create_provider("groq", "gsk_key", client=make_client(handler))
    with pytest.raises(LLMEmptyResponseError):
        await provider.chat(request_of())
    await provider.aclose()


@pytest.mark.asyncio
async def test_streaming_yields_tokens_then_usage():
    sse = (
        b'data: {"choices":[{"delta":{"content":"Hello"}}]}\n\n'
        b'data: {"choices":[{"delta":{"content":" world"}}]}\n\n'
        b'data: {"choices":[{"delta":{},"finish_reason":"stop"}],'
        b'"usage":{"prompt_tokens":9,"completion_tokens":2}}\n\n'
        b"data: [DONE]\n\n"
    )

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["stream"] is True
        return httpx.Response(200, content=sse, headers={"content-type": "text/event-stream"})

    provider = create_provider("groq", "gsk_key", client=make_client(handler))
    events = [event async for event in provider.stream(request_of())]

    tokens = "".join(e.text for e in events if e.type == "token")
    assert tokens == "Hello world"
    assert events[-1].type == "done"
    assert events[-1].usage.input_tokens == 9
    await provider.aclose()


@pytest.mark.asyncio
async def test_streaming_accumulates_tool_call_fragments():
    sse = (
        b'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"call_9",'
        b'"function":{"name":"calculator","arguments":"{\\"expr"}}]}}]}\n\n'
        b'data: {"choices":[{"delta":{"tool_calls":[{"index":0,'
        b'"function":{"arguments":"ession\\": \\"2+2\\"}"}}]}}]}\n\n'
        b"data: [DONE]\n\n"
    )

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=sse, headers={"content-type": "text/event-stream"})

    provider = create_provider("groq", "gsk_key", client=make_client(handler))
    events = [event async for event in provider.stream(request_of())]
    tool_events = [e for e in events if e.type == "tool_call"]
    assert tool_events, "expected a tool_call event"
    call = tool_events[0].tool_calls[0]
    assert call.name == "calculator"
    assert call.arguments == {"expression": "2+2"}
    await provider.aclose()


@pytest.mark.asyncio
async def test_missing_key_is_a_configuration_error_not_a_crash():
    provider = create_provider("groq", "", client=make_client(lambda r: json_response({})))
    with pytest.raises(LLMAuthError) as excinfo:
        await provider.chat(request_of())
    assert "No API key configured" in excinfo.value.message
    await provider.aclose()


@pytest.mark.asyncio
async def test_test_connection_reports_failure_without_raising():
    async def handler(request: httpx.Request) -> httpx.Response:
        return json_response({"error": {"message": "nope"}}, status_code=401)

    provider = create_provider("groq", "bad", client=make_client(handler), max_retries=0)
    result = await provider.test_connection()
    assert result.ok is False
    assert result.error_code == "llm_auth_error"
    assert "rejected" in result.message
    await provider.aclose()


@pytest.mark.asyncio
async def test_test_connection_reports_success():
    async def handler(request: httpx.Request) -> httpx.Response:
        return json_response({
            "id": "x", "model": "m",
            "choices": [{"message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 8, "completion_tokens": 1},
        })

    provider = create_provider("groq", "gsk_key", client=make_client(handler))
    result = await provider.test_connection()
    assert result.ok is True
    assert result.sample == "ok"
    await provider.aclose()


def test_registry_covers_every_required_provider():
    required = {"groq", "gemini", "openai", "sarvam", "openrouter", "together",
                "cerebras", "mistral", "custom"}
    assert required <= set(PROVIDERS)
    for name in required:
        spec = get_spec(name)
        assert spec.label
        assert spec.kind in {"openai_compatible", "gemini_native"}


def test_cost_estimate_is_zero_and_flagged_when_price_unknown():
    cost, known = estimate_cost("sarvam", "sarvam-m", 1000, 1000)
    assert cost == 0.0 and known is False
    cost, known = estimate_cost("groq", "openai/gpt-oss-120b", 1_000_000, 0)
    assert known is True and cost == pytest.approx(0.15)


def test_custom_provider_requires_a_base_url():
    from app.core.errors import ConfigurationError

    with pytest.raises(ConfigurationError):
        create_provider("custom", "key", model="whatever", base_url="")


# ------------------------------------------------------- test-connection probe
@pytest.mark.asyncio
async def test_connection_probe_asks_for_enough_tokens_for_a_reasoning_model():
    """16 tokens was spent entirely on reasoning, so a working key looked broken."""
    seen: dict = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        import json as _json
        seen.update(_json.loads(request.content))
        return json_response(OPENAI_STYLE_REPLY)

    provider = create_provider("sarvam", "k", client=make_client(handler))
    await provider.test_connection()
    assert seen["max_tokens"] >= 128


@pytest.mark.asyncio
async def test_empty_reply_from_a_truncated_model_is_explained_not_blamed_on_the_key():
    async def handler(request: httpx.Request) -> httpx.Response:
        return json_response({
            "id": "x", "model": "sarvam-105b",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": ""},
                         "finish_reason": "length"}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 256, "total_tokens": 261},
        })

    provider = create_provider("sarvam", "k", client=make_client(handler))
    result = await provider.test_connection()
    assert result.ok is False
    assert result.error_code == "llm_reasoning_budget"
    assert "reasoning" in result.message.lower()
    assert "max_output_tokens" in result.message.lower()


@pytest.mark.asyncio
async def test_unreachable_host_names_the_url_and_the_reason():
    """'ConnectError' alone told the user nothing; the message must say where and why."""
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("[Errno -2] Name or service not known")

    provider = create_provider("custom", "k", model="m",
                               base_url="https://api.example-typo.invalid/v1",
                               client=make_client(handler))
    with pytest.raises(LLMError) as exc:
        await provider.chat(request_of())

    message = str(exc.value)
    assert "api.example-typo.invalid" in message      # which URL was tried
    assert "does not resolve" in message.lower()      # and what is wrong with it
