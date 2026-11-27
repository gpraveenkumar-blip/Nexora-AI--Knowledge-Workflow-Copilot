"""Mistral AI: OpenAI-compatible, JSON object mode but no json_schema."""
from __future__ import annotations

from app.llm.providers.openai_compatible import OpenAICompatibleProvider


class MistralProvider(OpenAICompatibleProvider):
    provider_name = "mistral"
    token_param = "max_tokens"
    accepts_json_schema = False
