"""Build a provider from configuration.

The factory is the only place that knows which class implements which vendor.
It never reads the database and never invents a key: the caller resolves
credentials (environment or the encrypted provider row) and hands them over.
That keeps the factory trivially testable and keeps secrets out of the request
path it does not control.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.core.config import settings
from app.core.errors import ConfigurationError
from app.llm.base import BaseLLMProvider
from app.llm.providers.cerebras import CerebrasProvider
from app.llm.providers.custom import CustomProvider
from app.llm.providers.gemini import GeminiProvider
from app.llm.providers.groq import GroqProvider
from app.llm.providers.mistral import MistralProvider
from app.llm.providers.openai import OpenAIProvider
from app.llm.providers.openrouter import OpenRouterProvider
from app.llm.providers.sarvam import SarvamProvider
from app.llm.providers.together import TogetherProvider
from app.llm.registry import DEFAULT_PROVIDER, get_spec

PROVIDER_CLASSES: dict[str, type[BaseLLMProvider]] = {
    "groq": GroqProvider,
    "gemini": GeminiProvider,
    "openai": OpenAIProvider,
    "sarvam": SarvamProvider,
    "openrouter": OpenRouterProvider,
    "together": TogetherProvider,
    "cerebras": CerebrasProvider,
    "mistral": MistralProvider,
    "custom": CustomProvider,
}


@dataclass
class LLMConfig:
    """A resolved, ready-to-use provider configuration."""

    provider: str
    model: str
    base_url: str
    api_key: str
    source: str = "environment"  # "environment" | "database" | "none"

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    @property
    def masked_key(self) -> str:
        from app.core.security import mask_secret

        return mask_secret(self.api_key)
def resolve_base_url(spec, base_url: str | None) -> str:
    """Pick the endpoint for a provider.

    ``LLM_BASE_URL`` is an override for the provider the deployment actually
    selected (and the only way to point ``custom`` somewhere) — it must not
    hijack a named vendor. Passing an explicit ``""`` means "no endpoint", which
    keeps the "custom requires a base URL" guard honest.
    """
    if base_url is not None:
        return base_url
    active = (settings.llm_provider or "").strip().lower()
    if spec.requires_base_url or active == spec.name:
        return settings.llm_base_url or spec.base_url
    return spec.base_url

def resolve_provider_name(raw: str | None) -> str:
    """``auto`` means "use the configured provider, else the default"."""
    candidate = (raw or settings.llm_provider or "").strip().lower()
    if candidate in ("", "auto"):
        return settings.llm_provider.strip().lower() if settings.llm_provider.strip().lower() != "auto" else DEFAULT_PROVIDER
    return candidate


def create_provider(
    provider: str,
    api_key: str,
    model: str | None = None,
    base_url: str | None = None,
    *,
    timeout: int | None = None,
    max_retries: int | None = None,
    backoff: float | None = None,
    client=None,
    headers: dict[str, str] | None = None,
) -> BaseLLMProvider:
    """Instantiate an adapter. Raises a configuration error, never returns None."""
    name = resolve_provider_name(provider)
    spec = get_spec(name)
    cls = PROVIDER_CLASSES.get(name)
    if cls is None:  # defensive: registry and factory must agree
        raise ConfigurationError(
            f"No adapter is implemented for provider '{name}'.",
            details={"supported": sorted(PROVIDER_CLASSES)},
        )
    return cls(
        spec=spec,
        api_key=api_key,
        model=model or settings.llm_model or spec.default_model,
        base_url=resolve_base_url(spec, base_url),
        timeout=timeout or settings.request_timeout,
        max_retries=settings.llm_max_retries if max_retries is None else max_retries,
        backoff=settings.llm_retry_backoff if backoff is None else backoff,
        client=client,
        default_headers=headers,
    )


def create_from_settings(
    provider: str | None = None,
    api_key: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
    *,
    client=None,
) -> BaseLLMProvider:
    """Build the provider described by the environment."""
    name = resolve_provider_name(provider)
    return create_provider(
        name,
        api_key if api_key is not None else settings.llm_api_key,
        model=model,
        base_url=base_url,
        client=client,
    )


def provider_summary() -> dict:
    """Non-secret description of the active provider, for /health and Settings."""
    name = resolve_provider_name(settings.llm_provider)
    spec = get_spec(name)
    return {
        "provider": name,
        "label": spec.label,
        "model": settings.llm_model or spec.default_model,
        "base_url": resolve_base_url(spec, None),
        "configured": settings.llm_configured,
        "supports_streaming": spec.supports_streaming,
        "supports_tools": spec.supports_tools,
        "supports_json_mode": spec.supports_json_mode,
    }
