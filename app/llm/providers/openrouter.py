"""OpenRouter: one key, many vendors. Model ids are namespaced (vendor/model)."""
from __future__ import annotations

from app.llm.providers.openai_compatible import OpenAICompatibleProvider


class OpenRouterProvider(OpenAICompatibleProvider):
    provider_name = "openrouter"
    token_param = "max_tokens"
    accepts_json_schema = False
    # OpenRouter forwards attribution headers to the upstream vendor.
