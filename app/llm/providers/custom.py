"""Any OpenAI-compatible endpoint: vLLM, LM Studio, Azure OpenAI, an internal gateway.

The base URL is mandatory here — there is no sensible default — and is validated
at construction time so the failure is a clear configuration error rather than a
confusing 404 later.
"""
from __future__ import annotations

from app.core.errors import ConfigurationError
from app.llm.providers.openai_compatible import OpenAICompatibleProvider


class CustomProvider(OpenAICompatibleProvider):
    provider_name = "custom"
    token_param = "max_tokens"
    accepts_json_schema = False

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        if not self.base_url:
            raise ConfigurationError(
                "The custom provider needs a base URL. Set LLM_BASE_URL to an "
                "endpoint that serves /chat/completions, for example "
                "https://gateway.internal/v1",
                details={"provider": "custom"},
            )
        if not self.model:
            raise ConfigurationError(
                "The custom provider needs a model name. Set LLM_MODEL to the id "
                "your endpoint serves.",
                details={"provider": "custom"},
            )
