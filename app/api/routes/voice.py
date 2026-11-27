"""Voice assistant endpoints: speech-to-text transcription and voice capability status.

Uses the active OpenAI-compatible audio transcription endpoint (OpenAI Whisper or
Groq Whisper) when configured, and falls back gracefully so the frontend can use
the browser's built-in Web Speech API with zero external cost.
"""
from __future__ import annotations

import httpx
from fastapi import APIRouter, File, UploadFile

from app.api.deps import DB, CurrentUser
from app.core.errors import ValidationError
from app.core.logging import get_logger
from app.services.provider_settings import active_config

logger = get_logger(__name__)

router = APIRouter(prefix="/voice", tags=["voice"])

_STT_PROVIDERS = {
    "openai": ("https://api.openai.com/v1/audio/transcriptions", "whisper-1"),
    "groq": ("https://api.groq.com/openai/v1/audio/transcriptions", "whisper-large-v3-turbo"),
}


@router.get("/status", summary="Voice assistant capability status")
def voice_status(user: CurrentUser, db: DB):
    config = active_config(db, user)
    server_stt = bool(config.api_key and config.provider in _STT_PROVIDERS)
    return {
        "browser_speech_supported": True,
        "server_stt_available": server_stt,
        "provider": config.provider if server_stt else "browser_web_speech",
    }


@router.post("/transcribe", summary="Transcribe uploaded speech audio to text")
async def transcribe_audio(
    user: CurrentUser,
    db: DB,
    file: UploadFile = File(...),
):
    raw = await file.read()
    if not raw:
        raise ValidationError("Audio file is empty.")

    config = active_config(db, user)
    if not config.api_key or config.provider not in _STT_PROVIDERS:
        return {
            "text": "",
            "provider": "browser_web_speech",
            "note": (
                "Server-side audio transcription requires an OpenAI or Groq API key. "
                "Use the built-in browser Live Mic button for instant, free speech-to-text."
            ),
        }

    endpoint, model_name = _STT_PROVIDERS[config.provider]
    filename = file.filename or "speech.wav"
    content_type = file.content_type or "audio/wav"

    try:
        async with httpx.AsyncClient(timeout=45.0) as client:
            resp = await client.post(
                endpoint,
                headers={"Authorization": f"Bearer {config.api_key}"},
                data={"model": model_name},
                files={"file": (filename, raw, content_type)},
            )
            resp.raise_for_status()
            data = resp.json()
            return {
                "text": (data.get("text") or "").strip(),
                "provider": config.provider,
                "note": "",
            }
    except Exception as exc:
        logger.warning("Server STT transcription failed: %s", exc)
        return {
            "text": "",
            "provider": config.provider,
            "note": f"Could not transcribe audio via {config.provider}: {exc}",
        }
