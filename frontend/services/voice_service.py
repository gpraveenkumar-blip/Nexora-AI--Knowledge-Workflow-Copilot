"""Voice assistant API service."""
from __future__ import annotations

from frontend.services.api_client import ApiClient


def status(api: ApiClient) -> dict:
    return api.get("/voice/status")


def transcribe(api: ApiClient, audio_bytes: bytes, filename: str = "speech.wav",
               content_type: str = "audio/wav") -> dict:
    return api.upload("/voice/transcribe", [(filename, audio_bytes, content_type)])
