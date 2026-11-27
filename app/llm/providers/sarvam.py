"""Sarvam AI: OpenAI-compatible with an extra subscription-key header.

Sarvam documents ``api-subscription-key`` as its native credential header and
also accepts ``Authorization: Bearer``.  Both are sent (see the registry's
``default_headers``) so either contract keeps working; the key itself still only
ever comes from configuration.
"""
from __future__ import annotations

from app.llm.providers.openai_compatible import OpenAICompatibleProvider


class SarvamProvider(OpenAICompatibleProvider):
    provider_name = "sarvam"
    token_param = "max_tokens"
    accepts_json_schema = False
    accepts_stream_options = False  # Sarvam does not document stream_options
