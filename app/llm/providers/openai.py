"""OpenAI: the reference implementation of the chat-completions dialect."""
from __future__ import annotations

from app.llm.providers.openai_compatible import OpenAICompatibleProvider


class OpenAIProvider(OpenAICompatibleProvider):
    provider_name = "openai"
    # Reasoning models (o-series) require max_completion_tokens; the chat models
    # accept it too, so one field covers the whole catalogue.
    token_param = "max_completion_tokens"
    accepts_json_schema = True
