"""A chat turn: role, clean markdown answer bubble, citations, and optional developer metrics.

In clean User View (developer_mode=False), technical metrics (token counts, model IDs,
cost, chunk internals) stay out of the main bubble and live cleanly inside the
collapsible ``View RAG & LLM Trace`` expander.
"""
from __future__ import annotations

import streamlit as st

from frontend.components.citations import citation_cards
from frontend.components.status_badges import badge_html
from frontend.utils.formatters import money_usd, ms, timestamp


def render_message(
    message: dict,
    *,
    show_citations: bool = True,
    show_technical_meta: bool | None = None,
) -> None:
    role = message.get("role", "assistant")
    is_user = role == "user"
    avatar = "You" if is_user else "NX"
    label = "You" if is_user else "NEXORA AI"
    css_role = "nx-msg--user" if is_user else ""

    if show_technical_meta is None:
        show_technical_meta = bool(st.session_state.get("developer_mode", False))

    st.markdown(
        f"""<div class="nx-msg {css_role}">
              <div class="nx-msg-avatar">{avatar}</div>
              <div class="nx-msg-role">{label}</div>
            </div>""",
        unsafe_allow_html=True,
    )

    with st.container():
        st.markdown(message.get("content", "") or "_No content_")

        meta_bits: list[str] = []
        if message.get("generation_mode") == "extractive_fallback":
            meta_bits.append(badge_html("Extractive fallback — not model generated", "warn"))
        if message.get("refused"):
            meta_bits.append(badge_html("Refused: insufficient evidence", "warn"))

        if show_technical_meta and not is_user:
            if message.get("model"):
                meta_bits.append(badge_html(f"{message.get('provider', '')}/{message['model']}", "info"))
            if message.get("chunk_count"):
                meta_bits.append(f"{message['chunk_count']} chunk(s) retrieved")
            if message.get("latency_ms"):
                meta_bits.append(ms(message["latency_ms"]))
            usage_in = message.get("input_tokens", 0)
            usage_out = message.get("output_tokens", 0)
            if usage_in or usage_out:
                meta_bits.append(f"{usage_in} in / {usage_out} out tokens")
            cost_val = message.get("cost_usd", 0.0)
            meta_bits.append(money_usd(cost_val))
        if message.get("created_at"):
            meta_bits.append(timestamp(message["created_at"]))

        if meta_bits:
            st.markdown(
                '<div class="nx-msg-meta">' + " · ".join(meta_bits) + "</div>",
                unsafe_allow_html=True,
            )

        citations = message.get("citations") or []
        if show_citations and citations:
            with st.expander(f"Sources ({len(citations)})"):
                citation_cards(citations)


def copy_block(text: str, key: str) -> None:
    """A copy affordance that needs no JavaScript: a code block with a hint."""
    with st.expander("Copy answer"):
        st.code(text, language="markdown")
        st.caption("Use the copy icon at the top-right of the block.")
