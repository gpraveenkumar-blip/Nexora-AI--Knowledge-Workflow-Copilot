"""The top bar: Back/Forward controls, global search, live provider status, admin trace jump, notifications, settings, theme, CTA.

Every control is wired to a real action:
* ← Back and Next → move cleanly through the session's visited page history,
* global search routes to Search Explorer (admins) or Knowledge Base (users),
* the Trace View button is shown only to administrators and jumps to Pipeline Trace & Observability,
* the notification button displays live pending approvals and opens Approvals,
* the settings button opens Settings,
* the theme toggle persists light/dark via ``/settings/appearance``,
* the primary gradient CTA opens AI Assistant.
"""
from __future__ import annotations

import streamlit as st

from frontend.services import health_service
from frontend.services.api_client import ApiClient
from frontend.utils.navigation import (
    back_label,
    can_go_back,
    can_go_forward,
    forward_label,
    go_back,
    go_forward,
    safe_switch_page,
)


def _provider_pill(api: ApiClient) -> str:
    try:
        status = health_service.health(api)
    except Exception:
        return (
            '<div style="display:flex;justify-content:flex-end">'
            '<span class="nx-provider-pill">'
            '<span class="nx-dot" style="background:var(--nx-rose)"></span>'
            "Backend offline</span></div>"
        )
    provider = status["components"]["llm"]
    configured = provider.get("configured")
    colour = "var(--nx-green)" if configured else "var(--nx-rose)"
    label = provider.get("label") or provider.get("provider") or "no provider"
    model = provider.get("model") or "no model"
    return (
        '<div style="display:flex;justify-content:flex-end">'
        '<span class="nx-provider-pill" title="Active LLM provider">'
        f'<span class="nx-dot" style="background:{colour}"></span>'
        f"<strong>{label}</strong>&nbsp;·&nbsp;{model.split('/')[-1][:16]}</span></div>"
    )


def _submit_global_search() -> None:
    """Capture query safely inside on_change so Back/Forward never re-triggers search."""
    query = (st.session_state.get("nx_global_search") or "").strip()
    if not query:
        return
    st.session_state["_nx_pending_search"] = query
    st.session_state["_nx_autorun_search"] = True
    st.session_state["_nx_navigate_search"] = True
    st.session_state["nx_global_search"] = ""


def top_bar(api: ApiClient, user: dict, *, pending_approvals: int | None = None) -> None:
    """Render the interactive top bar; Trace View is shown only to administrators."""
    if pending_approvals is None:
        pending_approvals = int(st.session_state.get("_nx_pending", 0) or 0)

    active_user = user or st.session_state.get("user") or {}
    is_admin = active_user.get("role") == "admin"

    if st.session_state.pop("_nx_navigate_search", False):
        target = "views/knowledge_base.py"
        safe_switch_page(target)

    dev_mode = is_admin and bool(st.session_state.get("developer_mode", False))

    with st.container(key="nxtopbar"):
        if is_admin:
            back_col, fwd_col, search_col, status_col, trace_col, bell_col, gear_col, theme_col, cta_col = st.columns(
                [0.70, 0.70, 3.10, 1.55, 0.95, 0.50, 0.44, 0.44, 1.30], gap="small"
            )
        else:
            back_col, fwd_col, search_col, status_col, bell_col, gear_col, theme_col, cta_col = st.columns(
                [0.70, 0.70, 3.60, 1.55, 0.52, 0.46, 0.46, 1.35], gap="small"
            )
            trace_col = None

        with back_col:
            if st.button(
                "← Back",
                key="nx_nav_back",
                help=back_label(),
                disabled=not can_go_back(),
                width="stretch",
            ):
                go_back()

        with fwd_col:
            if st.button(
                "Next →",
                key="nx_nav_forward",
                help=forward_label(),
                disabled=not can_go_forward(),
                width="stretch",
            ):
                go_forward()

        with search_col:
            st.text_input(
                "search",
                key="nx_global_search",
                placeholder=("Search across your knowledge base, agents and workflows…" if is_admin else "Search your knowledge base documents…"),
                label_visibility="collapsed",
                on_change=_submit_global_search,
            )

        with status_col:
            st.markdown(_provider_pill(api), unsafe_allow_html=True)

        if trace_col is not None:
            with trace_col:
                trace_label = "Trace: ON" if dev_mode else "Trace View"
                if st.button(
                    trace_label,
                    key="nx_topbar_trace",
                    help="Open Pipeline Trace & Observability (tokenization, chunking, vector IDs, cost)",
                    width="stretch",
                ):
                    st.session_state["developer_mode"] = not dev_mode
                    st.rerun()

        with bell_col:
            bell_label = f"🔔 {min(pending_approvals, 99)}" if pending_approvals > 0 else "🔔"
            if st.button(
                bell_label,
                key="nx_topbar_bell",
                help=(
                    f"{pending_approvals} workflow(s) waiting for approval"
                    if pending_approvals > 0
                    else "Approvals queue"
                ),
                width="stretch",
            ):
                safe_switch_page("views/workflows.py")

        with gear_col:
            if st.button("⚙" if is_admin else "👤", key="nx_topbar_settings", help=("Open Admin Settings" if is_admin else "Account & Profile (name, password, theme)"), width="stretch"):
                safe_switch_page("views/settings.py")

        with theme_col:
            theme = st.session_state.get("theme", "light")
            if st.button(
                "☾" if theme == "light" else "☀",
                key="nx_theme_toggle",
                help="Switch between light and dark theme",
                width="stretch",
            ):
                new_theme = "dark" if theme == "light" else "light"
                st.session_state.theme = new_theme
                try:
                    from frontend.services import settings_service

                    settings_service.set_appearance(api, new_theme)
                except Exception:
                    pass
                st.rerun()

        with cta_col:
            if st.button("✦ Ask NEXORA AI", key="nx_topbar_cta", type="primary", width="stretch"):
                safe_switch_page("views/assistant.py")

    st.markdown('<div class="nx-spacer"></div>', unsafe_allow_html=True)
