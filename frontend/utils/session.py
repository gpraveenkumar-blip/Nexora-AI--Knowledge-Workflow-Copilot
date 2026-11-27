"""Session state helpers.

Streamlit reruns the whole script on every interaction, so anything that must
survive a rerun lives here, in one place, with defaults set once.
"""
from __future__ import annotations

import streamlit as st

DEFAULTS = {
    "token": "",
    "refresh_token": "",
    "user": None,
    "theme": "light",
    "developer_mode": False,
    "conversation_id": None,
    "chat_messages": [],
    "selected_documents": [],
    "page": "Overview",
    "provider_choice": "",
    "_nx_nav_history": [],
    "_nx_nav_index": -1,
    "_nx_nav_jumping": False,
}


def init_state() -> None:
    for key, value in DEFAULTS.items():
        st.session_state.setdefault(key, value)


def sign_in(payload: dict) -> None:
    st.session_state.token = payload.get("access_token", "")
    st.session_state.refresh_token = payload.get("refresh_token", "")
    st.session_state.user = payload.get("user")


def sign_out() -> None:
    st.session_state.token = ""
    st.session_state.refresh_token = ""
    st.session_state.user = None
    st.session_state.conversation_id = None
    st.session_state.chat_messages = []
    st.session_state.developer_mode = False
    st.session_state.pop("_nx_inline_approvals", None)
    st.session_state.pop("_nx_force_chat_approval", None)
    st.session_state["_nx_nav_history"] = []
    st.session_state["_nx_nav_index"] = -1
    st.session_state["_nx_nav_jumping"] = False


def is_authenticated() -> bool:
    return bool(st.session_state.get("token"))


def current_user() -> dict:
    return st.session_state.get("user") or {}
