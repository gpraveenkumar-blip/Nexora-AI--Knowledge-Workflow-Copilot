"""Provider metadata: endpoints, default models, pricing and capabilities.

One table, one place to look.  Nothing here is a secret; the keys come from the
environment or from the encrypted-at-rest provider configuration in the
database (see :mod:`app.services.provider_settings`).
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ProviderSpec:
    """Everything static we know about a vendor."""

    name: str
    label: str
    kind: str  # "openai_compatible" | "gemini_native"
    base_url: str
    default_model: str
    models: tuple[str, ...] = ()
    docs_url: str = ""
    env_var: str = ""
    supports_streaming: bool = True
    supports_tools: bool = True
    supports_json_mode: bool = True
    supports_json_schema: bool = False
    requires_base_url: bool = False
    default_headers: dict[str, str] = field(default_factory=dict)
    auth_style: str = "bearer"  # "bearer" | "x-api-key" | "query"
    # USD per 1M tokens; 0.0 means "not published here" and cost is reported as unknown.
    input_price_per_million: float = 0.0
    output_price_per_million: float = 0.0
    notes: str = ""


PROVIDERS: dict[str, ProviderSpec] = {
    "groq": ProviderSpec(
        name="groq",
        label="Groq",
        kind="openai_compatible",
        base_url="https://api.groq.com/openai/v1",
        default_model="openai/gpt-oss-120b",
        models=(
            "openai/gpt-oss-120b",
            "openai/gpt-oss-20b",
            "qwen/qwen3.8-27b",
        ),
        docs_url="https://console.groq.com/docs/deprecations",
        env_var="GROQ_API_KEY",
        supports_json_schema=True,
        input_price_per_million=0.15,
        output_price_per_million=0.60,
        notes=(
            "Fast OpenAI-compatible inference. The Llama 3.1/3.3 ids were shut down on "
            "2026-08-16; gpt-oss is the current hosted family."
        ),
    ),
    "gemini": ProviderSpec(
        name="gemini",
        label="Google Gemini",
        kind="gemini_native",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        default_model="gemini-3.8-flash",
        models=(
            "gemini-3.8-flash",
            "gemini-3.6-flash",
            "gemini-3.5-flash-lite",
            "gemini-3.1-flash-lite",
        ),
        docs_url="https://ai.google.dev/gemini-api/docs/deprecations",
        env_var="GEMINI_API_KEY",
        supports_json_schema=True,
        input_price_per_million=0.0,
        output_price_per_million=0.0,
        notes=(
            "Uses the native generateContent API (contents/parts), not the OpenAI shim. "
            "Gemini 2.0 was shut down on 2026-06-01; 3.8 Flash is the current stable Flash."
        ),
    ),
    "openai": ProviderSpec(
        name="openai",
        label="OpenAI",
        kind="openai_compatible",
        base_url="https://api.openai.com/v1",
        default_model="gpt-6-luna",
        models=("gpt-6-luna", "gpt-6.1-terra", "gpt-6.1-sol"),
        docs_url="https://platform.openai.com/docs/deprecations",
        env_var="OPENAI_API_KEY",
        supports_json_schema=True,
        input_price_per_million=0.0,
        output_price_per_million=0.0,
        notes=(
            "gpt-4o-mini and gpt-4.1-mini shut down on 2027-01-14; gpt-6-luna is the "
            "published replacement for that tier."
        ),
    ),
    "sarvam": ProviderSpec(
        name="sarvam",
        label="Sarvam AI",
        kind="openai_compatible",
        base_url="https://api.sarvam.ai/v1",
        default_model="sarvam-105b",
        models=("sarvam-105b", "sarvam-105b-conversations", "sarvam-30b"),
        docs_url="https://docs.sarvam.ai/api/token-factory/models/sarvam-105b",
        env_var="SARVAM_API_KEY",
        default_headers={"api-subscription-key": "{api_key}"},
        input_price_per_million=0.0,
        output_price_per_million=0.0,
        notes=(
            "Indian-language focused. Sends both Bearer and api-subscription-key headers. "
            "sarvam-m was removed from the Chat Completions API; use sarvam-105b."
        ),
    ),
    "openrouter": ProviderSpec(
        name="openrouter",
        label="OpenRouter",
        kind="openai_compatible",
        base_url="https://openrouter.ai/api/v1",
        default_model="meta-llama/llama-3.3-70b-instruct",
        models=(
            "meta-llama/llama-3.3-70b-instruct",
        ),
        docs_url="https://openrouter.ai/docs",
        env_var="OPENROUTER_API_KEY",
        default_headers={
            "HTTP-Referer": "https://github.com/nexora-ai",
            "X-Title": "NEXORA AI",
        },
        notes="Aggregator: the model id is namespaced (vendor/model).",
    ),
    "together": ProviderSpec(
        name="together",
        label="Together AI",
        kind="openai_compatible",
        base_url="https://api.together.xyz/v1",
        default_model="meta-models/Muse-Glimmer-30B",
        models=(
            "meta-models/Muse-Glimmer-30B",
            "Qwen/Qwen3.8-Flash",
            "moonshotai/Kimi-K3",
            "deepseek-ai/DeepSeek-V4.1-Flash",
        ),
        docs_url="https://docs.together.ai/docs/serverless/models",
        env_var="TOGETHER_API_KEY",
        input_price_per_million=0.35,
        output_price_per_million=1.50,
        notes=(
            "Llama-3.3-70B-Instruct-Turbo left the serverless catalog on 2026-10-22; "
            "Muse-Glimmer-30B is the replacement Together publishes for it."
        ),
    ),
    "cerebras": ProviderSpec(
        name="cerebras",
        label="Cerebras",
        kind="openai_compatible",
        base_url="https://api.cerebras.ai/v1",
        default_model="gpt-oss-120b",
        models=("gpt-oss-120b", "qwen-3.8-27b"),
        docs_url="https://inference-docs.cerebras.ai/models/overview",
        env_var="CEREBRAS_API_KEY",
        supports_json_schema=False,
        notes=(
            "Very high throughput. llama3.1-8b was deprecated on 2026-05-27; shared "
            "inference now serves gpt-oss-120b and qwen-3.8-27b."
        ),
    ),
    "mistral": ProviderSpec(
        name="mistral",
        label="Mistral AI",
        kind="openai_compatible",
        base_url="https://api.mistral.ai/v1",
        default_model="mistral-small-latest",
        models=("mistral-small-latest", "mistral-large-latest", "open-mistral-nemo"),
        docs_url="https://docs.mistral.ai",
        env_var="MISTRAL_API_KEY",
        supports_json_schema=False,
        input_price_per_million=0.20,
        output_price_per_million=0.60,
    ),
    "custom": ProviderSpec(
        name="custom",
        label="Custom (OpenAI-compatible)",
        kind="openai_compatible",
        base_url="",
        default_model="",
        models=(),
        docs_url="",
        env_var="CUSTOM_LLM_API_KEY",
        requires_base_url=True,
        notes="Any endpoint that speaks /chat/completions: vLLM, LM Studio, Azure OpenAI, an internal gateway.",
    ),
}

DEFAULT_PROVIDER = "groq"


def get_spec(name: str) -> ProviderSpec:
    key = (name or "").strip().lower()
    if key not in PROVIDERS:
        from app.core.errors import ValidationError

        raise ValidationError(
            f"Unknown LLM provider '{name}'. Supported: {', '.join(sorted(PROVIDERS))}",
            details={"supported": sorted(PROVIDERS)},
        )
    return PROVIDERS[key]


def list_specs() -> list[ProviderSpec]:
    return [PROVIDERS[name] for name in PROVIDERS]


def estimate_cost(provider: str, model: str, input_tokens: int, output_tokens: int) -> tuple[float, bool]:
    """Return (usd, known). ``known`` is False when the vendor publishes no price here."""
    spec = PROVIDERS.get(provider)
    if spec is None or (spec.input_price_per_million == 0 and spec.output_price_per_million == 0):
        return 0.0, False
    cost = (
        input_tokens / 1_000_000 * spec.input_price_per_million
        + output_tokens / 1_000_000 * spec.output_price_per_million
    )
    return round(cost, 8), True
