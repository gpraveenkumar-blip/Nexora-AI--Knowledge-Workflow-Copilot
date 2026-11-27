"""Page 7 — Approvals: human-in-the-loop gate with tabbed queue and draft review."""
from __future__ import annotations

import streamlit as st

from frontend.components import art
from frontend.components.approval_gate import render_decision_controls, render_draft_summary
from frontend.components.header import top_bar
from frontend.components.layout import kpi_row, panel
from frontend.components.states import empty, page_header
from frontend.components.status_badges import status_badge
from frontend.services import workflow_service
from frontend.utils.context import api, user
from frontend.utils.error_handler import show_error
from frontend.utils.formatters import timestamp


def _history_cards(client, items: list[dict], *, empty_title: str, empty_body: str) -> None:
    if not items:
        empty(empty_title, empty_body)
        return
    for item in items:
        status = item.get("status", "")
        tone = "green" if status in ("approved", "completed") else "rose"
        st.markdown(
            f"""<div class="nx-entity-card">
                  <div class="nx-entity-left">
                    <div class="nx-kpi-icon nx-kpi-icon--{tone}" style="width:36px;height:36px;flex:0 0 36px">
                      {art.icon('shield', 17, 1.9)}
                    </div>
                    <div style="min-width:0">
                      <div class="nx-entity-title">{item['title'][:52]}</div>
                      <div class="nx-entity-sub">v{item['current_version']} · approved
                        {item.get('approved_version') or '—'} ·
                        {timestamp(item.get('updated_at'))}</div>
                    </div>
                  </div>
                  <div>{status_badge(status)}</div>
                </div>""",
            unsafe_allow_html=True,
        )
        if (st.session_state.get("user") or {}).get("role") == "admin":
            with st.expander(f"Decision trail · {item['title'][:30]}"):
                try:
                    detail = workflow_service.detail(client, item["id"])
                    st.dataframe(detail.get("approvals", []), width="stretch", hide_index=True)
                    st.dataframe(detail.get("checkpoints", []), width="stretch", hide_index=True)
                except Exception as error:
                    show_error(error, context="History")


def render() -> None:
    client, account = api(), user()
    top_bar(client, account)
    page_header("Approvals", "Nothing executes until a human approves the exact draft version.",
                icon_name="shield")

    try:
        pending = workflow_service.pending(client).get("workflows", [])
    except Exception as error:
        show_error(error, context="Pending approvals")
        return

    try:
        workflows = workflow_service.list_workflows(client).get("workflows", [])
    except Exception:
        workflows = []

    approved_items = [i for i in workflows if i["status"] in {"approved", "completed"}]
    rejected_items = [i for i in workflows if i["status"] in {"rejected", "failed"}]
    decided = approved_items + rejected_items

    kpi_row([
        {"label": "Pending review", "value": str(len(pending)), "icon": "clock",
         "tone": "amber" if pending else "green",
         "note": "waiting for a human" if pending else "queue empty"},
        {"label": "Decided", "value": str(len(decided)), "icon": "check-circle",
         "tone": "indigo", "note": "approved or rejected"},
        {"label": "Completed", "value": str(sum(1 for i in decided if i["status"] == "completed")),
         "icon": "workflow", "tone": "green", "note": "executed after approval"},
        {"label": "Rejected", "value": str(sum(1 for i in decided if i["status"] == "rejected")),
         "icon": "x-circle", "tone": "rose", "note": "nothing was executed"},
    ])

    tabs = st.tabs([
        f"Pending ({len(pending)})",
        f"Approved ({len(approved_items)})",
        f"Rejected ({len(rejected_items)})",
    ])

    with tabs[0]:
        with panel("Review Pending Drafts", key="apprreview",
                   subtitle="Approve, reject, or request revisions bound to the exact version hash",
                   icon_name="shield"):
            if not pending:
                empty("Nothing to approve",
                      "Drafts appear here as soon as an agent or the Workflows page creates one.")
            else:
                labels = {f"{item['title'][:56]} · v{item['current_version']}": item["id"]
                          for item in pending}
                chosen = st.selectbox("Select a draft", list(labels), key="approval_select",
                                      label_visibility="collapsed")
                try:
                    payload = workflow_service.detail(client, labels[chosen])
                except Exception as error:
                    show_error(error, context="Draft detail")
                    return
                render_draft_summary(payload)
                st.divider()
                render_decision_controls(client, payload, key_prefix='apprpage')

    with tabs[1]:
        with panel("Approved & Executed", key="apprapproved", subtitle="Audit log of approved drafts",
                   icon_name="check-circle"):
            _history_cards(client, approved_items,
                           empty_title="No approved workflows yet",
                           empty_body="Approved workflows and their checkpoints will appear here.")

    with tabs[2]:
        with panel("Rejected", key="apprrejected", subtitle="Drafts stopped before execution",
                   icon_name="x-circle"):
            _history_cards(client, rejected_items,
                           empty_title="No rejected workflows",
                           empty_body="Rejected drafts with reviewer reasons appear here.")


render()
