"""Compact inline Voice Assistant bar positioned right next to the chat input."""
from __future__ import annotations

import json
import re

import streamlit as st
import streamlit.components.v1 as components

from frontend.services import voice_service


def _clean_for_speech(text: str) -> str:
    """Strip markdown syntax so speech synthesis sounds natural."""
    cleaned = re.sub(r"```[\s\S]*?```", " code block omitted. ", text or "")
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    cleaned = re.sub(r"[#*_>~|]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:2500]


def render_inline_voice_dock(
    client,
    *,
    key_prefix: str,
    last_response_text: str = "",
    mic_label: str = "Voice Input",
) -> str | None:
    """Render a compact voice bar directly above the chat input box.

    Combines Live Mic dictation, optional audio recording transcription,
    Listen/Stop playback of the latest answer, and Auto-speak toggle in one
    slim strip right above the chat bar.
    """
    safe_id = re.sub(r"[^a-zA-Z0-9_]", "_", key_prefix)
    spoken_text = _clean_for_speech(last_response_text)
    auto_speak = bool(st.session_state.get("voice_auto_speak", False))
    dark_mode = st.session_state.get("theme", "light") == "dark"
    status_color = "#cbd5e1" if dark_mode else "#475569"
    sp_bg = "#1e2952" if dark_mode else "#eef2ff"
    sp_fg = "#c7d2fe" if dark_mode else "#4338ca"
    sp_bd = "#3b4c82" if dark_mode else "#c7d2fe"
    st_bg = "#182248" if dark_mode else "#f1f5f9"
    st_fg = "#e2e8f0" if dark_mode else "#334155"
    st_bd = "#2c3c6b" if dark_mode else "#cbd5e1"

    col_mic, col_tts, col_auto = st.columns([1.4, 1.5, 1.1], gap="small")

    with col_mic:
        mic_html = f"""
        <div style="display:flex;align-items:center;gap:6px;font-family:system-ui,-apple-system,sans-serif;">
          <button id="mic_{safe_id}" type="button" style="
            background:linear-gradient(135deg,#6366f1,#4f46e5);color:#fff;border:none;
            border-radius:999px;padding:5px 12px;font-size:12px;font-weight:600;
            cursor:pointer;display:inline-flex;align-items:center;gap:5px;white-space:nowrap;">
            <span>🎙️</span><span>{mic_label}</span>
          </button>
          <span id="mic_st_{safe_id}" style="font-size:11px;color:{status_color};overflow:hidden;text-overflow:ellipsis;white-space:nowrap;"></span>
        </div>
        <script>
          (function() {{
            const btn = document.getElementById("mic_{safe_id}");
            const stEl = document.getElementById("mic_st_{safe_id}");
            const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
            if (!SR) {{
              btn.title = "Use Chrome/Edge for live speech recognition";
              return;
            }}
            let rec = null;
            let active = false;
            btn.addEventListener("click", () => {{
              if (active && rec) {{ rec.stop(); return; }}
              rec = new SR();
              rec.lang = "en-US";
              rec.interimResults = false;
              rec.continuous = false;
              rec.onstart = () => {{
                active = true;
                btn.style.background = "#dc2626";
                stEl.textContent = "Listening…";
              }};
              rec.onresult = (ev) => {{
                const transcript = (ev.results[0] && ev.results[0][0] && ev.results[0][0].transcript) || "";
                if (transcript) {{
                  if (navigator.clipboard) {{
                    navigator.clipboard.writeText(transcript).catch(() => {{}});
                  }}
                  stEl.textContent = "Copied: " + transcript;
                }}
              }};
              rec.onerror = (e) => {{
                stEl.textContent = e.error || "mic error";
              }};
              rec.onend = () => {{
                active = false;
                btn.style.background = "linear-gradient(135deg,#6366f1,#4f46e5)";
              }};
              rec.start();
            }});
          }})();
        </script>
        """
        components.html(mic_html, height=34)

    with col_tts:
        if spoken_text:
            safe_js = json.dumps(spoken_text)
            auto_js = "true" if auto_speak else "false"
            tts_html = f"""
            <div style="display:flex;align-items:center;gap:6px;font-family:system-ui,-apple-system,sans-serif;">
              <button id="sp_{safe_id}" type="button" style="
                background:{sp_bg};color:{sp_fg};border:1px solid {sp_bd};
                border-radius:999px;padding:5px 11px;font-size:12px;font-weight:600;
                cursor:pointer;white-space:nowrap;">
                🔊 Speak Answer
              </button>
              <button id="st_{safe_id}" type="button" style="
                background:{st_bg};color:{st_fg};border:1px solid {st_bd};
                border-radius:999px;padding:5px 9px;font-size:12px;cursor:pointer;">
                ⏹
              </button>
              <span id="sp_st_{safe_id}" style="font-size:11px;color:{status_color};"></span>
            </div>
            <script>
              (function() {{
                const txt = {safe_js};
                const sp = document.getElementById("sp_{safe_id}");
                const stp = document.getElementById("st_{safe_id}");
                const lbl = document.getElementById("sp_st_{safe_id}");
                function play() {{
                  if (!("speechSynthesis" in window)) return;
                  window.speechSynthesis.cancel();
                  const u = new SpeechSynthesisUtterance(txt);
                  u.onstart = () => {{ lbl.textContent = "Playing"; }};
                  u.onend = () => {{ lbl.textContent = ""; }};
                  u.onerror = () => {{ lbl.textContent = ""; }};
                  window.speechSynthesis.speak(u);
                }}
                sp.addEventListener("click", play);
                stp.addEventListener("click", () => {{
                  if ("speechSynthesis" in window) window.speechSynthesis.cancel();
                  lbl.textContent = "";
                }});
                if ({auto_js}) {{
                  setTimeout(play, 200);
                }}
              }})();
            </script>
            """
            components.html(tts_html, height=34)

    with col_auto:
        toggled = st.toggle(
            "Auto-speak",
            value=auto_speak,
            key=f"{safe_id}_auto_speak",
        )
        st.session_state["voice_auto_speak"] = bool(toggled)

    # Optional server-side audio clip transcription (compact popover if used)
    transcribed_text: str | None = None
    if hasattr(st, "popover"):
        with st.popover("🎤 Audio clip"):
            audio_file = st.audio_input("Record voice clip", key=f"clip_{safe_id}")
            if audio_file is not None:
                audio_bytes = audio_file.getvalue()
                sig_key = f"_nx_clip_sig_{safe_id}"
                sig = hash(audio_bytes)
                if st.session_state.get(sig_key) != sig:
                    st.session_state[sig_key] = sig
                    with st.spinner("Transcribing…"):
                        try:
                            res = voice_service.transcribe(
                                client,
                                audio_bytes,
                                filename=getattr(audio_file, "name", "speech.wav") or "speech.wav",
                            )
                        except Exception as exc:
                            st.warning(f"Transcription error: {exc}")
                            res = {}
                    txt = (res.get("text") or "").strip()
                    if txt:
                        transcribed_text = txt
                    elif res.get("note"):
                        st.caption(res["note"])

    return transcribed_text
