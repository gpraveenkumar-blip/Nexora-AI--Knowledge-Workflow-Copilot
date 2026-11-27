"""Page 9 — Activity History: live backend audit trail with category & text filtering."""
from __future__ import annotations

import streamlit as st

from frontend.components.header import top_bar
from frontend.components.layout import activity_feed, kpi_row, panel
from frontend.components.states import empty, page_header
from frontend.services import health_service
from frontend.utils.context import api, user
from frontend.utils.error_handler import show_error

ACTION_GROUPS = {
    "All events": (),
    "Documents": ("document.",),
    "Chat": ("chat.",),
    "Agents": ("agent.",),
    "Workflows": ("workflow.", "approval."),
    "Tools": ("tool.",),
    "Security & Auth": ("security.", "user."),
    "Settings & Providers": ("settings.", "provider."),
}


def render() -> None:
    client, account = api(), user()
    top_bar(client, account)
    page_header("Activity History", "Every audited event recorded by the backend, newest first.",
                icon_name="history")

    with panel("Filters", key="actfilters", subtitle="Narrow the audit trail by category or keyword",
               icon_name="search"):
        col_a, col_b, col_c = st.columns([1.4, 1.8, 0.8], gap="small")
        with col_a:
            group = st.selectbox("Filter", list(ACTION_GROUPS), key="activity_group",
                                 label_visibility="collapsed")
        with col_b:
            keyword = st.text_input("Search", placeholder="Filter event summary or action…",
                                    key="activity_keyword", label_visibility="collapsed")
        with col_c:
            limit = st.number_input("Events", min_value=10, max_value=200, value=50, step=10,
                                    label_visibility="collapsed")

    try:
        events = health_service.activity(client, limit=int(limit)).get("events", [])
    except Exception as error:
        show_error(error, context="Activity")
        return

    prefixes = ACTION_GROUPS[group]
    if prefixes:
        events = [event for event in events if event.get("action", "").startswith(prefixes)]
    if keyword.strip():
        q = keyword.strip().lower()
        events = [
            e for e in events
            if q in (e.get("action") or "").lower()
            or q in (e.get("summary") or "").lower()
            or q in (e.get("label") or "").lower()
        ]

    ok_count = sum(1 for e in events if e.get("status") == "success")
    warn_count = sum(1 for e in events if e.get("status") == "warning")
    err_count = sum(1 for e in events if e.get("status") == "error")

    st.markdown('<div class="nx-spacer"></div>', unsafe_allow_html=True)
    kpi_row([
        {"label": "Matching events", "value": str(len(events)), "icon": "activity",
         "tone": "indigo", "note": f"limit {int(limit)}"},
        {"label": "Success", "value": str(ok_count), "icon": "check-circle",
         "tone": "green", "note": "completed cleanly"},
        {"label": "Warnings", "value": str(warn_count), "icon": "alert",
         "tone": "amber", "note": "attention items"},
        {"label": "Errors", "value": str(err_count), "icon": "x-circle",
         "tone": "rose" if err_count else "cyan", "note": "failed operations"},
    ])

    with panel("Audit Timeline", key="actfeed", subtitle=f"{len(events)} event(s)",
               icon_name="activity"):
        if not events:
            empty("No events match", "Nothing has happened yet, or your filter returned no matches.")
        else:
            activity_feed(events)

    if events:
        st.markdown('<div class="nx-spacer"></div>', unsafe_allow_html=True)
        with st.expander("Raw event payloads (latest 25)"):
            for event in events[:25]:
                st.markdown(f"**{event.get('action')}** · {event.get('summary', '')}")
                st.json(event.get("details") or {})
                st.divider()


render()
