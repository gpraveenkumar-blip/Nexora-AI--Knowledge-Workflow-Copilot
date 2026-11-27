"""Turning API failures into something a person can act on."""
from __future__ import annotations

import streamlit as st

from frontend.services.api_client import ApiError
from frontend.utils.session import is_authenticated, sign_out


def show_error(error: Exception, *, context: str = "") -> None:
    if isinstance(error, ApiError):
        if error.is_auth_error and is_authenticated():
            sign_out()
            st.error(f"Your session ended. Please sign in again. ({error.message})")
            return
        prefix = f"{context}: " if context else ""
        st.error(f"{prefix}{error.message}")
        if error.details:
            with st.expander("Technical details"):
                st.json(error.details)
        return
    st.error(f"{context + ': ' if context else ''}{type(error).__name__}: {error}")


def guard(callable_, *, context: str = "", default=None):
    """Run a call, showing a real error instead of a traceback."""
    try:
        return callable_()
    except Exception as error:  # noqa: BLE001 - this is the UI boundary
        show_error(error, context=context)
        return default
