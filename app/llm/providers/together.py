"""Together AI: OpenAI-compatible hosted open-weight models."""
from __future__ import annotations

from app.llm.providers.openai_compatible import OpenAICompatibleProvider


class TogetherProvider(OpenAICompatibleProvider):
    provider_name = "together"
    token_param = "max_tokens"
    accepts_json_schema = False
