"""Per-run context: the API client and the signed-in user."""
from __future__ import annotations

import streamlit as st

from frontend.services.api_client import ApiClient


def api() -> ApiClient:
    return ApiClient(token=st.session_state.get("token", ""))


def user() -> dict:
    return st.session_state.get("user") or {}
