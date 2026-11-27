# LLM providers

Generation is served **only** by external APIs. There is no Ollama, no local model and no
in-process inference anywhere in this project.

## The abstraction

```
app/llm/
├── base.py              BaseLLMProvider: HTTP, retries, error translation, usage, health check
├── registry.py          ProviderSpec table: endpoint, default model, pricing, capabilities
├── factory.py           name → adapter instance; resolves model and base URL
├── schemas.py           ChatRequest / Message / ToolSpec / LLMResponse / StreamEvent / Usage
└── providers/
    ├── openai_compatible.py   shared implementation for OpenAI-shaped APIs
    ├── gemini.py              native generateContent adapter (different wire format)
    ├── groq.py  openai.py  sarvam.py  openrouter.py
    ├── together.py  cerebras.py  mistral.py  custom.py
```

`OpenAICompatibleProvider` handles `POST {base}/chat/completions` and lets a subclass override only
what actually differs: `token_param` (`max_tokens` vs `max_completion_tokens`), `accepts_json_schema`,
`accepts_stream_options`, `extra_body` and headers. `GeminiProvider` is a real adapter, not a shim:
it translates messages into `contents`/`parts`, lifts the system prompt into `systemInstruction`,
maps roles to `user`/`model`, converts tool calls to `functionCall` parts and reads
`usageMetadata`.

## Choosing a provider

Three ways, in order of precedence:

1. **UI** — Settings → LLM configuration → pick provider, paste key, **Test connection**, **Save**.
   Stored in `llm_providers`, encrypted with Fernet, activated per user.
2. **Environment** — `LLM_PROVIDER` + `LLM_API_KEY` (+ optional `LLM_MODEL`, `LLM_BASE_URL`).
3. **CLI** — `python scripts/switch_provider.py <provider> --key … --model …` writes `.env`.

Verify with `python scripts/doctor.py --test`.

## Per-provider notes

### Groq — `groq`
```ini
LLM_PROVIDER=groq
LLM_API_KEY=gsk_...
LLM_MODEL=openai/gpt-oss-120b
```
Base `https://api.groq.com/openai/v1`. Uses `max_completion_tokens`. Very low latency; the model
catalogue changes often — check the console. Streaming and tool calling supported.

### Google Gemini — `gemini`
```ini
LLM_PROVIDER=gemini
LLM_API_KEY=AIza...
LLM_MODEL=gemini-3.8-flash
```
Base `https://generativelanguage.googleapis.com/v1beta`. The key travels in the `x-goog-api-key`
header (never the URL, so it cannot leak into access logs). JSON-Schema keywords Gemini rejects
(`additionalProperties`, `$schema`, `default`, …) are stripped recursively before the request.

### OpenAI — `openai`
```ini
LLM_PROVIDER=openai
LLM_API_KEY=sk-...
LLM_MODEL=gpt-6-luna
```
Uses `max_completion_tokens`, which covers both chat and reasoning models. Full JSON-schema support.

### Sarvam AI — `sarvam`
```ini
LLM_PROVIDER=sarvam
LLM_API_KEY=...
LLM_MODEL=sarvam-105b
```
Base `https://api.sarvam.ai/v1`. Sarvam documents `api-subscription-key` as its native credential
header and also accepts `Bearer`; both are sent so either contract works. Strong for Indian
languages. No published per-token price here, so cost is reported as unknown rather than zero.

### OpenRouter — `openrouter`
```ini
LLM_PROVIDER=openrouter
LLM_API_KEY=sk-or-...
LLM_MODEL=meta-llama/llama-3.3-70b-instruct
```
Model ids are namespaced (`vendor/model`). Attribution headers (`HTTP-Referer`, `X-Title`) are sent.

### Together AI — `together`
```ini
LLM_PROVIDER=together
LLM_API_KEY=...
LLM_MODEL=meta-models/Muse-Glimmer-30B
```
Model ids are case-sensitive.

### Cerebras — `cerebras`
```ini
LLM_PROVIDER=cerebras
LLM_API_KEY=csk-...
LLM_MODEL=gpt-oss-120b
```
Uses `max_completion_tokens`; tool support varies by model.

### Mistral — `mistral`
```ini
LLM_PROVIDER=mistral
LLM_API_KEY=...
LLM_MODEL=mistral-small-latest
```
JSON **object** mode only, so a `json_schema` request is downgraded to `json_object`.

### Custom (any OpenAI-compatible endpoint) — `custom`
```ini
LLM_PROVIDER=custom
LLM_BASE_URL=https://your-gateway.example.com/v1
LLM_MODEL=your-model-id
LLM_API_KEY=...
```
Works with vLLM, LM Studio, llama.cpp's OpenAI server, Azure OpenAI (with the deployment path as
`LLM_BASE_URL`), LiteLLM and internal gateways. Both the base URL and the model are mandatory and
validated at construction.

## What every adapter guarantees

| Behaviour | Implementation |
|---|---|
| API key handling | from environment or the encrypted DB row; never logged, never returned |
| Retries | 429 / 408 / 5xx / timeout, exponential backoff with jitter, `Retry-After` honoured, bounded by `LLM_MAX_RETRIES` |
| Auth failure | `LLMAuthError` → `502` with the provider's own message and a fix |
| Rate limit | `LLMRateLimitError` → `429` |
| Unknown model | names the model and suggests choosing another |
| Timeout | `LLMTimeoutError` → `504`, mentions `REQUEST_TIMEOUT` |
| Empty completion | `LLMEmptyResponseError` — never turned into a fake answer |
| Streaming | SSE parsing, incremental tool-call assembly, final usage event |
| Tool calling | OpenAI tool schema, converted for Gemini |
| Structured output | `json_schema` where supported, `json_object` where not, ignored where neither |
| Usage | real token counts when the vendor returns them, otherwise an **estimate flagged** `estimated` |
| Cost | registry prices per million tokens; unknown prices report `0.0` with `known=false` |

## Adding a provider

1. Add a `ProviderSpec` to `app/llm/registry.py` (endpoint, default model, capabilities, pricing).
2. If it is OpenAI-shaped, subclass `OpenAICompatibleProvider` and override what differs.
   Otherwise subclass `BaseLLMProvider` and implement `chat()` and `stream()`.
3. Register the class in `app/llm/factory.py::PROVIDER_CLASSES`.
4. Add a mocked-HTTP test in `tests/test_llm_providers.py` asserting URL, headers, payload and
   error mapping.

## Testing providers

The suite mocks HTTP with `httpx.MockTransport`, so every adapter is exercised without a network or
a key:

```bash
pytest tests/test_llm_providers.py -q      # 19 tests
```

To test a real key:

```bash
python scripts/doctor.py --test
# or in the UI: Settings → Test connection
```
