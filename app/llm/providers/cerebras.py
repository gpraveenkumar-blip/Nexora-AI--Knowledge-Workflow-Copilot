"""Cerebras: OpenAI-compatible, wafer-scale inference. Tool support varies by model."""
from __future__ import annotations

from app.llm.providers.openai_compatible import OpenAICompatibleProvider


class CerebrasProvider(OpenAICompatibleProvider):
    provider_name = "cerebras"
    token_param = "max_completion_tokens"
    accepts_json_schema = False
    accepts_stream_options = False
