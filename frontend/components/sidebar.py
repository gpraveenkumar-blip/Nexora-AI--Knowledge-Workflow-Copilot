"""Sidebar composition: brand, developer mode toggle, live system status, user card.

The sidebar uses the dark navy gradient in both themes as NEXORA AI's signature.
"""
from __future__ import annotations

import streamlit as st

from frontend.components import art
from frontend.config import APP_TAGLINE
from frontend.services import health_service
from frontend.services.api_client import ApiClient
from frontend.utils.session import sign_out


def brand_block() -> None:
    st.markdown(
        art.logo(wordmark=True, tagline=APP_TAGLINE),
        unsafe_allow_html=True,
    )


def nav_label(text: str) -> None:
    st.markdown(f'<div class="nx-nav-label">{text}</div>', unsafe_allow_html=True)


def developer_mode_block() -> None:
    """Clean switch between User View (distraction-free) and Technical Trace View."""
    current = bool(st.session_state.get("developer_mode", False))
    st.markdown('<div class="nx-dev-card">', unsafe_allow_html=True)
    enabled = st.toggle(
        "Developer Mode",
        value=current,
        key="nx_dev_mode_toggle",
        help="Auto-expand RAG & LLM pipeline traces (tokenization, chunking, vector IDs, cost) under every answer.",
    )
    st.session_state["developer_mode"] = bool(enabled)
    mode_desc = (
        "Technical Trace View active · RAG & LLM internals expanded."
        if enabled
        else "Clean User View · technical traces tucked inside collapsible expanders."
    )
    st.markdown(f'<div class="nx-dev-caption">{mode_desc}</div></div>', unsafe_allow_html=True)


def system_block(api: ApiClient) -> None:
    """Compact live status: provider, embeddings, vector index chunks."""
    try:
        status = health_service.health(api)
    except Exception:
        st.markdown(
            '<div class="nx-syscard"><div class="nx-syscard-head">'
            '<span class="nx-syscard-title">System</span>'
            '<span class="nx-badge nx-badge--err">offline</span></div>'
            '<div class="nx-sysrow"><span>Backend</span><span>unreachable</span></div></div>',
            unsafe_allow_html=True,
        )
        return

    provider = status["components"]["llm"]
    embedding = status["components"]["embeddings"]
    index = status["components"]["vector_index"]
    healthy = status.get("status") == "ok"
    kind = "ok" if healthy else "warn"
    label = "live" if healthy else "degraded"

    emb_label = embedding.get("provider") or "—"
    if embedding.get("dimension"):
        emb_label = f"{emb_label} ({embedding['dimension']}d)"

    rows = [
        ("Provider", (provider.get("provider") or "—")),
        ("Embeddings", emb_label),
        ("Index", f"{(index.get('backend') or '—')} · {index.get('chunks', 0):,}"),
    ]
    body = "".join(
        f'<div class="nx-sysrow"><span>{key}</span><span>{value}</span></div>'
        for key, value in rows
    )
    st.markdown(
        f"""<div class="nx-syscard">
              <div class="nx-syscard-head">
                <span class="nx-syscard-title">System</span>
                <span class="nx-badge nx-badge--{kind}">{label}</span>
              </div>
              {body}
            </div>""",
        unsafe_allow_html=True,
    )
    if status.get("notes"):
        with st.expander("Health notes"):
            for note in status["notes"]:
                st.markdown(f"- {note}")


def user_block(user: dict) -> None:
    name = user.get("full_name") or user.get("email", "signed in").split("@")[0]
    role = user.get("role", "user")
    initials = "".join(part[0] for part in name.replace(".", " ").split()[:2]).upper() or "NX"
    st.markdown(
        f"""<div class="nx-usercard">
              <div class="nx-avatar">{initials}</div>
              <div class="nx-user-meta">
                <div class="nx-user-name">{name}</div>
                <div class="nx-user-role">{role}</div>
              </div>
              <div style="margin-left:auto;color:rgba(210,222,255,.52);display:flex">
                {art.icon('logout', 15)}
              </div>
            </div>""",
        unsafe_allow_html=True,
    )
    if st.button("Sign out", key="sidebar_signout", width="stretch"):
        sign_out()
        st.rerun()
