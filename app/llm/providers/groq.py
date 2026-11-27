"""Groq: OpenAI-compatible, extremely low latency, reasoning models available."""
from __future__ import annotations

from app.llm.providers.openai_compatible import OpenAICompatibleProvider


class GroqProvider(OpenAICompatibleProvider):
    provider_name = "groq"
    # Groq's current output-token field; ``max_tokens`` is deprecated there.
    token_param = "max_completion_tokens"
    accepts_stream_options = True
    accepts_json_schema = False  # json_object is the portable subset
