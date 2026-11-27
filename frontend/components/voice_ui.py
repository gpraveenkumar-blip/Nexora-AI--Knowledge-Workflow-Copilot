"""Voice assistant UI: speak a question, hear the answer.

This is a real bidirectional Streamlit component (``declare_component``), not an
iframe that only renders: the browser's Web Speech API transcribes the question
and posts it back to Python through the component protocol, so the assistant can
answer it automatically — no copy/paste, no clicking "send" afterwards.

Two capabilities, both in the browser so they cost nothing:

* **Speech in** — ``SpeechRecognition`` (Chrome, Edge, Safari). The final
  transcript is returned to Python, which asks the question straight away.
* **Speech out** — ``speechSynthesis`` reads the answer back, automatically when
  "Speak answers" is on, or on demand with the Speak button.

Browsers without the Web Speech API (Firefox) still get a working path: the
``Audio clip`` recorder posts the audio to ``POST /voice/transcribe``, which uses
the configured OpenAI/Groq Whisper key.

The component folder is ``frontend/components/voice_component``; its test hook
``window.__nxVoiceEmit(text)`` drives exactly the same code path a real
transcript takes, which is how the automated check exercises the round trip.
"""
from __future__ import annotations

import streamlit as st
import streamlit.components.v1 as components

from frontend.config import ROOT_DIR

_COMPONENT_DIR = ROOT_DIR / "components" / "voice_component"

_voice_component = components.declare_component(
    "nexora_voice",
    path=str(_COMPONENT_DIR),
)

_LANG_LABELS = {
    "en-IN": "English (India)",
    "hi-IN": "Hindi",
    "bn-IN": "Bengali",
    "ta-IN": "Tamil",
    "te-IN": "Telugu",
    "mr-IN": "Marathi",
    "gu-IN": "Gujarati",
    "kn-IN": "Kannada",
    "ml-IN": "Malayalam",
    "pa-IN": "Punjabi",
    "ur-IN": "Urdu",
}


def _theme_colors() -> dict:
    """The palette the component draws itself with, per active theme."""
    if st.session_state.get("theme", "light") == "dark":
        return {
            "bg": "#070b18",
            "surface": "#131c3c",
            "border": "#2c3c6b",
            "text": "#eef2ff",
            "muted": "#8594b8",
            "indigo": "#a5b4fc",
        }
    return {
        "bg": "#ffffff",
        "surface": "#f8faff",
        "border": "#d4ddf0",
        "text": "#0b1533",
        "muted": "#5f6b8a",
        "indigo": "#4f46e5",
    }


def voice_panel(
    *,
    key: str = "assistant_voice",
    speak_text: str = "",
    speak_id: str | int | None = None,
    thinking: bool = False,
) -> str | None:
    """Render the mic + speech controls and return a new spoken question, if any.

    Streamlit re-delivers the last component value on every rerun, so the value is
    de-duplicated by its timestamp: only a *new* utterance is returned once.
    """
    state_key = f"_nx_voice_last_{key}"
    auto_key = f"_nx_voice_autospeak_{key}"
    hands_key = f"_nx_voice_handsfree_{key}"
    lang_key = f"_nx_voice_lang_{key}"

    value = _voice_component(
        key=key,
        state="thinking" if thinking else "ready",
        speak_text=speak_text or "",
        speak_id=speak_id,
        auto_speak=bool(st.session_state.get(auto_key, False)),
        hands_free=bool(st.session_state.get(hands_key, False)),
        lang=st.session_state.get(lang_key, "en-IN"),
        default=None,
        **_theme_colors(),
    )

    question: str | None = None
    if isinstance(value, dict):
        kind = value.get("type")
        stamp = value.get("ts")
        if kind == "ask" and stamp and st.session_state.get(state_key) != stamp:
            st.session_state[state_key] = stamp
            question = (value.get("text") or "").strip() or None
        elif kind == "autospeak":
            st.session_state[auto_key] = bool(value.get("value"))
        elif kind == "handsfree":
            st.session_state[hands_key] = bool(value.get("value"))
        elif kind == "lang":
            st.session_state[lang_key] = str(value.get("value") or "en-IN")
    return question


def speak_answer(text: str, *, key: str = "assistant_voice") -> None:
    """Ask the browser to read this answer aloud (used by the Speak button)."""
    if not text:
        return
    st.session_state[f"_nx_voice_autospeak_{key}"] = True
    st.session_state[f"_nx_voice_speak_{key}"] = f"{key}-{len(text)}-{abs(hash(text)) % 10**8}"


def audio_clip_fallback(client, *, key: str = "assistant_voice") -> str | None:
    """Record a clip and transcribe it server-side, for browsers without Web Speech."""
    if not hasattr(st, "popover"):
        return None
    transcribed: str | None = None
    with st.popover("🎤 Audio clip", help="Record a clip; it is transcribed by the configured "
                                        "Whisper provider."):
        audio_file = st.audio_input("Record your question", key=f"clip_{key}")
        if audio_file is not None:
            audio_bytes = audio_file.getvalue()
            sig_key = f"_nx_clip_sig_{key}"
            signature = hash(audio_bytes)
            if st.session_state.get(sig_key) != signature:
                st.session_state[sig_key] = signature
                from frontend.services import voice_service

                with st.spinner("Transcribing…"):
                    try:
                        result = voice_service.transcribe(
                            client, audio_bytes,
                            filename=getattr(audio_file, "name", "speech.wav") or "speech.wav",
                        )
                    except Exception as exc:  # surfaced, never swallowed
                        st.warning(f"Transcription error: {exc}")
                        result = {}
                text = (result.get("text") or "").strip()
                if text:
                    transcribed = text
                    st.caption(f"Heard: {text}")
                elif result.get("note"):
                    st.caption(result["note"])
    return transcribed


def render_voice_assistant(
    client,
    *,
    key: str = "assistant_voice",
    last_response_text: str = "",
    speak_id: str | int | None = None,
    thinking: bool = False,
) -> str | None:
    """Full voice bar: mic, language, speak-answers, hands-free, audio fallback."""
    spoken = voice_panel(key=key, speak_text=last_response_text, speak_id=speak_id,
                         thinking=thinking)
    fallback = audio_clip_fallback(client, key=key)
    return spoken or fallback
