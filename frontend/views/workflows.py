"""Page 6 — Workflows: tabbed directory, template drafting, inspection and resume."""
from __future__ import annotations

import streamlit as st

from frontend.components import art
from frontend.components.approval_gate import render_decision_controls
from frontend.components.header import top_bar
from frontend.components.layout import kpi_row, panel
from frontend.components.states import alert, empty, page_header, section
from frontend.components.status_badges import status_badge
from frontend.services import document_service, workflow_service
from frontend.utils.context import api, user
from frontend.utils.error_handler import show_error
from frontend.utils.formatters import timestamp
from frontend.utils.session import ensure_session

TEMPLATES = {
    "Document Review Workflow": "Read the attached documents, summarise the obligations and propose "
                                "the follow-up tasks with owners.",
    "Compliance Check Workflow": "Check the attached documents for compliance risks and propose remediation "
                                 "steps.",
    "Vendor Review Workflow": "Review the vendor agreement: fees, term, service levels and termination, then "
                              "propose next steps.",
    "Meeting Preparation": "Prepare a briefing from the attached documents with the decisions needed "
                           "and open questions.",
}


def _workflow_cards(items: list[dict], *, empty_title: str, empty_body: str) -> None:
    if not items:
        empty(empty_title, empty_body)
        return
    for item in items:
        status = item.get("status", "")
        tone = "green" if status == "completed" else ("amber" if status == "awaiting_approval" else "indigo")
        st.markdown(
            f"""<div class="nx-entity-card">
                  <div class="nx-entity-left">
                    <div class="nx-kpi-icon nx-kpi-icon--{tone}" style="width:38px;height:38px;flex:0 0 38px">
                      {art.icon('workflow', 18, 1.9)}
                    </div>
                    <div style="min-width:0">
                      <div class="nx-entity-title">{item.get('title', 'Untitled')}</div>
                      <div class="nx-entity-sub">
                        v{item.get('current_version', 1)} · approved {item.get('approved_version') or '—'} ·
                        created {timestamp(item.get('created_at'))}
                      </div>
                    </div>
                  </div>
                  <div>{status_badge(status)}</div>
                </div>""",
            unsafe_allow_html=True,
        )


def _detail_panel(payload: dict) -> None:
    draft = payload.get("draft", {})
    section("Draft")
    st.markdown(f"**v{draft.get('version')} — {payload.get('title', '')}**")
    st.markdown(draft.get("summary", "") or "_No summary._")
    if draft.get("rationale"):
        st.caption(f"Rationale: {draft['rationale']}")

    if draft.get("actions"):
        st.markdown("**Proposed actions**")
        for index, action in enumerate(draft["actions"], start=1):
            st.markdown(
                f"{index}. **{action.get('title', 'Untitled')}** "
                f"({action.get('type', 'task')}, {action.get('priority', 'medium')})"
                + (f" — {action.get('detail')}" if action.get("detail") else "")
            )

    status = payload.get("status")
    if status == "awaiting_approval":
        alert("This draft has not been executed. Review and approve or reject it below.", "warn")
        with st.container(key=f"nxapproval_wf_{payload['id'][:12]}"):
            render_decision_controls(api(), payload, key_prefix="wfdetail")
    elif status == "completed":
        alert("Executed after human approval. Created tasks are listed below.", "ok")

    is_admin = (st.session_state.get("user") or {}).get("role") == "admin"

    if payload.get("tasks"):
        section("Created tasks")
        for idx, task_item in enumerate(payload["tasks"], start=1):
            st.markdown(
                f"""<div class="nx-card nx-card--flat" style="margin-bottom:.42rem">
                      <div style="font-weight:650;color:var(--nx-text);font-size:.86rem">
                        {idx}. {task_item.get('title', 'Untitled')}
                      </div>
                      <div class="nx-hint">
                        status {task_item.get('status', 'open')} · priority {task_item.get('priority', 'medium')}
                        {(' · owner ' + str(task_item['owner'])) if task_item.get('owner') else ''}
                      </div>
                    </div>""",
                unsafe_allow_html=True,
            )

    if is_admin:
        if payload.get("checkpoints"):
            section("Checkpoints")
            for checkpoint in payload["checkpoints"]:
                st.markdown(
                    f"""<div class="nx-step">
                          <div class="nx-step-title">{checkpoint.get('step')} · {checkpoint.get('status')}</div>
                          <div class="nx-step-body">v{checkpoint.get('version')} ·
                            {timestamp(checkpoint.get('created_at'))}</div>
                        </div>""",
                    unsafe_allow_html=True,
                )

        if payload.get("approvals"):
            section("Approval history")
            st.dataframe(payload["approvals"], width="stretch", hide_index=True)

        if payload.get("runs"):
            section("Runs")
            st.dataframe(payload["runs"], width="stretch", hide_index=True)

    if status in ("approved", "failed"):
        if st.button("Resume execution", key="resume_workflow", type="primary"):
            try:
                workflow_service.resume(api(), payload["id"])
                st.success("Resumed.")
                st.rerun()
            except Exception as error:
                show_error(error, context="Resume failed")


def render() -> None:
    ensure_session()
    client, account = api(), user()
    top_bar(client, account)
    page_header("Workflows", "Multi-step plans that pause for human approval before anything runs.",
                icon_name="workflow")

    try:
        workflows = workflow_service.list_workflows(client).get("workflows", [])
    except Exception as error:
        show_error(error, context="Workflows")
        return

    pending = [w for w in workflows if w.get("status") == "awaiting_approval"]
    completed = [w for w in workflows if w.get("status") == "completed"]

    kpi_row([
        {"label": "Total workflows", "value": str(len(workflows)), "icon": "workflow",
         "tone": "indigo", "note": "all versions"},
        {"label": "Awaiting approval", "value": str(len(pending)), "icon": "clock",
         "tone": "amber" if pending else "green", "note": "human gate"},
        {"label": "Completed", "value": str(len(completed)), "icon": "check-circle",
         "tone": "green", "note": "executed safely"},
        {"label": "Templates", "value": str(len(TEMPLATES)), "icon": "layers",
         "tone": "violet", "note": "ready to draft"},
    ])

    with panel("Create Workflow", key="wfcreate",
               subtitle="The agent drafts a versioned plan; you approve before anything executes",
               icon_name="plus"):
        col_a, col_b = st.columns([1.2, 2.2], gap="medium")
        with col_a:
            template = st.selectbox("Template", list(TEMPLATES), key="workflow_template")
            try:
                documents = document_service.list_documents(client, status="indexed").get("documents", [])
            except Exception:
                documents = []
            labels = {doc["id"]: doc["filename"] for doc in documents}
            scope = st.multiselect("Attach documents", list(labels), format_func=lambda i: labels[i],
                                   key="workflow_scope")
        with col_b:
            if st.session_state.get("_last_workflow_template") != template:
                st.session_state["_last_workflow_template"] = template
                st.session_state["workflow_request"] = TEMPLATES[template]
            request = st.text_area("What should the workflow do?",
                                   height=115, key="workflow_request")
            if st.button("+ Draft Workflow", type="primary", key="create_workflow", width="stretch"):
                if len(request.strip()) < 5:
                    alert("Describe what the workflow should do first.", "warn")
                    return
                with st.spinner("Drafting a plan from your documents…"):
                    try:
                        payload = workflow_service.create(client, request, template, scope or None)
                        st.session_state["workflow_id"] = payload["id"]
                        st.success("Draft created. Waiting for approval — nothing has run.")
                        st.rerun()
                    except Exception as error:
                        show_error(error, context="Could not draft the workflow")

    st.markdown('<div class="nx-spacer"></div>', unsafe_allow_html=True)

    with panel("Workflow Directory", key="wfdir", subtitle="Filter by status or browse starter templates",
               icon_name="layers"):
        tabs = st.tabs([
            f"All Workflows ({len(workflows)})",
            f"Pending ({len(pending)})",
            f"Completed ({len(completed)})",
            "Templates",
        ])
        with tabs[0]:
            _workflow_cards(workflows, empty_title="No workflows yet",
                            empty_body="Draft one above. The agent proposes a plan; you approve it before anything executes.")
        with tabs[1]:
            _workflow_cards(pending, empty_title="No pending workflows",
                            empty_body="Drafts waiting for human approval appear here.")
        with tabs[2]:
            _workflow_cards(completed, empty_title="No completed workflows",
                            empty_body="Approved and executed workflows appear here.")
        with tabs[3]:
            for name, prompt in TEMPLATES.items():
                st.markdown(
                    f"""<div class="nx-entity-card">
                          <div class="nx-entity-left">
                            <div class="nx-kpi-icon nx-kpi-icon--violet" style="width:36px;height:36px;flex:0 0 36px">
                              {art.icon('sparkles', 17, 1.9)}
                            </div>
                            <div>
                              <div class="nx-entity-title">{name}</div>
                              <div class="nx-entity-sub">{prompt}</div>
                            </div>
                          </div>
                          <span class="nx-badge nx-badge--info">Template</span>
                        </div>""",
                    unsafe_allow_html=True,
                )

    if not workflows:
        return

    st.markdown('<div class="nx-spacer"></div>', unsafe_allow_html=True)
    wf_labels = {f"{item['title'][:52]} · {item['status']}": item["id"] for item in workflows}
    default = st.session_state.get("workflow_id")
    keys = list(wf_labels)
    index = 0
    if default:
        for position, key in enumerate(keys):
            if wf_labels[key] == default:
                index = position
                break

    with panel("Workflow Detail", key="wfdetail", subtitle="Inspect draft actions, checkpoints and tasks",
               icon_name="workflow"):
        chosen = st.selectbox("Open a workflow", keys, index=index, key="workflow_select")
        try:
            payload = workflow_service.detail(client, wf_labels[chosen])
        except Exception as error:
            show_error(error, context="Workflow detail")
            return
        st.markdown(f"Status: {status_badge(payload.get('status', ''))}", unsafe_allow_html=True)
        _detail_panel(payload)


render()
