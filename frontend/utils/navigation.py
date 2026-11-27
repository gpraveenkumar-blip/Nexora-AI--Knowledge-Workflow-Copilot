"""In-app Back & Forward navigation history and safe page switching for Streamlit multipage apps.

Browser Back/Forward can drop transient Streamlit widget state or fail to
re-sync after programmatic ``st.switch_page`` calls. This module maintains a
deterministic per-session history stack and resolves registered ``st.Page``
objects so every page gets working Back (←), Forward (→), and role-safe jumps.
"""
from __future__ import annotations

import streamlit as st

# Canonical mapping from st.Page url_path -> (page_file, display_title)
PAGE_REGISTRY: dict[str, tuple[str, str]] = {
    "dashboard": ("pages/overview.py", "Dashboard"),
    "assistant": ("pages/assistant.py", "AI Assistant"),
    "knowledge-base": ("pages/knowledge_base.py", "Knowledge Base"),
    "search": ("pages/search_explorer.py", "Search Explorer"),
    "agents": ("pages/agents.py", "AI Agents"),
    "workflows": ("pages/workflows.py", "Workflows"),
    "approvals": ("pages/approvals.py", "Approvals"),
    "tools": ("pages/tool_registry.py", "Tool Registry"),
    "activity": ("pages/activity.py", "Activity History"),
    "evals": ("pages/evaluations.py", "Evaluations"),
    "observability": ("pages/observability.py", "Pipeline Trace & Observability"),
    "settings": ("pages/settings.py", "Settings"),
    "help": ("pages/help_page.py", "Help & Documentation"),
}

PATH_TO_TITLE: dict[str, str] = dict(PAGE_REGISTRY.values())

_HISTORY_KEY = "_nx_nav_history"
_INDEX_KEY = "_nx_nav_index"
_JUMP_KEY = "_nx_nav_jumping"
_PAGES_KEY = "_nx_pages"
_MAX_HISTORY = 50


def safe_switch_page(page_path: str) -> None:
    """Switch pages using the registered st.Page object when available.

    Avoids StreamlitAPIException when a non-admin clicks a link to an
    admin-only page (such as Observability, Activity, or Search Explorer)
    or when Streamlit's relative path lookup differs across working directories.
    """
    if not page_path:
        return

    page_map: dict = st.session_state.get(_PAGES_KEY) or {}
    if page_map:
        target = page_map.get(page_path)
        if target is None:
            label = PATH_TO_TITLE.get(page_path, "This view")
            st.toast(f"{label} requires administrator access.", icon="🔒")
            return
        try:
            st.switch_page(target)
            return
        except Exception:
            pass

    for candidate in (page_path, f"frontend/{page_path}"):
        try:
            st.switch_page(candidate)
            return
        except Exception:
            continue

    label = PATH_TO_TITLE.get(page_path, "that view")
    st.toast(f"Could not open {label} in the current navigation state.", icon="⚠️")


def init_history() -> None:
    st.session_state.setdefault(_HISTORY_KEY, [])
    st.session_state.setdefault(_INDEX_KEY, -1)
    st.session_state.setdefault(_JUMP_KEY, False)


def reset_history() -> None:
    st.session_state[_HISTORY_KEY] = []
    st.session_state[_INDEX_KEY] = -1
    st.session_state[_JUMP_KEY] = False


def resolve_page_path(nav_page) -> str | None:
    """Resolve a Streamlit Page object (from ``st.navigation``) to ``pages/*.py``."""
    url_path = getattr(nav_page, "url_path", None)
    if url_path == "":
        return PAGE_REGISTRY["dashboard"][0]
    if url_path in PAGE_REGISTRY:
        return PAGE_REGISTRY[url_path][0]
    title = getattr(nav_page, "title", None)
    for path, label in PAGE_REGISTRY.values():
        if label == title:
            return path
    return None


def record_visit(page_path: str | None) -> None:
    """Record the active page in the session history stack.

    Called once per run in ``frontend/app.py`` after ``st.navigation(...)``.
    If this run was triggered by Back/Forward, keep the forward stack intact.
    """
    init_history()
    if not page_path:
        return

    history: list[str] = list(st.session_state.get(_HISTORY_KEY) or [])
    idx: int = int(st.session_state.get(_INDEX_KEY, -1))

    if st.session_state.pop(_JUMP_KEY, False):
        if 0 <= idx < len(history) and history[idx] == page_path:
            return

    if 0 <= idx < len(history) and history[idx] == page_path:
        return

    # Branching navigation truncates any stale forward entries (like a browser).
    history = history[: idx + 1]
    history.append(page_path)
    if len(history) > _MAX_HISTORY:
        overflow = len(history) - _MAX_HISTORY
        history = history[overflow:]

    st.session_state[_HISTORY_KEY] = history
    st.session_state[_INDEX_KEY] = len(history) - 1


def can_go_back() -> bool:
    init_history()
    idx = int(st.session_state.get(_INDEX_KEY, -1))
    history = st.session_state.get(_HISTORY_KEY) or []
    return idx > 0 and len(history) > 1


def can_go_forward() -> bool:
    init_history()
    idx = int(st.session_state.get(_INDEX_KEY, -1))
    history = st.session_state.get(_HISTORY_KEY) or []
    return 0 <= idx < len(history) - 1


def back_label() -> str:
    if not can_go_back():
        return "No previous page"
    history = st.session_state[_HISTORY_KEY]
    idx = int(st.session_state[_INDEX_KEY])
    target = history[idx - 1]
    return f"Back to {PATH_TO_TITLE.get(target, 'previous page')}"


def forward_label() -> str:
    if not can_go_forward():
        return "No next page"
    history = st.session_state[_HISTORY_KEY]
    idx = int(st.session_state[_INDEX_KEY])
    target = history[idx + 1]
    return f"Forward to {PATH_TO_TITLE.get(target, 'next page')}"


def go_back() -> None:
    if not can_go_back():
        return
    history = st.session_state[_HISTORY_KEY]
    new_idx = int(st.session_state[_INDEX_KEY]) - 1
    st.session_state[_INDEX_KEY] = new_idx
    st.session_state[_JUMP_KEY] = True
    safe_switch_page(history[new_idx])


def go_forward() -> None:
    if not can_go_forward():
        return
    history = st.session_state[_HISTORY_KEY]
    new_idx = int(st.session_state[_INDEX_KEY]) + 1
    st.session_state[_INDEX_KEY] = new_idx
    st.session_state[_JUMP_KEY] = True
    safe_switch_page(history[new_idx])
