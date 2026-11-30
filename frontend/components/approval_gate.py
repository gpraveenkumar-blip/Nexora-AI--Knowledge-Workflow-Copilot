"""Reusable Human Approval gate for AI Agents, AI Assistant, Workflows & Approvals.

Provides an immediate inline approval workflow right beneath an agent response
or chat answer wherever human review is required — wired 100% to the live
FastAPI ``/api/v1/workflows/*`` endpoints with cryptographic draft-version binding.
"""
from __future__ import annotations

import re

import streamlit as st

from frontend.components import art
from frontend.components.states import alert
from frontend.components.status_badges import status_badge
from frontend.services import workflow_service
from frontend.utils.error_handler import show_error
from frontend.utils.formatters import timestamp
from frontend.utils.navigation import safe_switch_page

_ACTION_PATTERNS = re.compile(
    r"\b("
    r"action\s*items?|next\s*steps?|follow[\s-]?up|approve|approval|workflow|"
    r"create\s+(?:a\s+)?(?:task|workflow|plan|ticket)|assign|schedule|remediat|"
    r"obligations?|deadlines?|renewal|terminate|submit|execute|propose|plan|"
    r"compliance\s+(?:check|risk|steps?)|review\s+and\s+approve|send\s+notice"
    r")\b",
    re.IGNORECASE,
)


def extract_workflow_ids(execution: dict | None) -> list[str]:
    """Extract real workflow IDs created by the agent during an execution."""
    if not execution:
        return []
    found: list[str] = []
    for call in execution.get("tool_executions") or []:
        if call.get("tool") == "create_workflow" and call.get("status") == "success":
            wf_id = (call.get("result") or {}).get("workflow_id")
            if wf_id and wf_id not in found:
                found.append(str(wf_id))
    for step in execution.get("trace") or []:
        if step.get("type") == "tool_call" and step.get("tool") == "create_workflow" and step.get("ok"):
            wf_id = (step.get("result") or {}).get("workflow_id")
            if wf_id and wf_id not in found:
                found.append(str(wf_id))
    return found


def needs_human_approval(
    prompt_text: str,
    response_text: str,
    *,
    tools_used: list[str] | None = None,
    refused: bool = False,
) -> tuple[bool, str]:
    """Determine whether an answer/agent output warrants immediate human approval."""
    if refused:
        return False, ""
    tools = set(tools_used or [])
    if "create_workflow" in tools:
        return True, "The agent drafted a workflow that requires your approval before execution."
    if "create_task" in tools:
        return True, "The agent created internal tasks; you can review or escalate a formal workflow."
    combined = f"{prompt_text or ''}\n{response_text or ''}"
    match = _ACTION_PATTERNS.search(combined)
    if match:
        return (
            True,
            f"Actionable steps detected (“{match.group(0)}”). Review and approve before executing.",
        )
    return False, ""


def _refresh_pending_badge(client) -> None:
    try:
        st.session_state["_nx_pending"] = len(workflow_service.pending(client).get("workflows", []))
    except Exception:
        pass


def render_draft_summary(payload: dict) -> None:
    """Render the exact draft version, summary, proposed actions and content hash."""
    draft = payload.get("draft", {})
    st.markdown(f"#### {payload.get('title', 'Untitled')}")
    st.markdown(
        f"{status_badge(payload.get('status', ''))} &nbsp; draft v{draft.get('version', 1)} "
        f"&nbsp; created {timestamp(payload.get('created_at'))}",
        unsafe_allow_html=True,
    )
    st.markdown(f"**AI-generated summary**  \n{draft.get('summary') or '_none_'}")
    if draft.get("rationale"):
        st.caption(f"Why: {draft['rationale']}")

    st.markdown("**Proposed actions — none of these have run yet**")
    actions = draft.get("actions", [])
    if not actions:
        alert("This draft contains no actions.", "warn")
    for index, action in enumerate(actions, start=1):
        st.markdown(
            f"""<div class="nx-card nx-card--flat" style="margin-bottom:.42rem">
                  <div style="font-weight:650;color:var(--nx-text);font-size:.86rem">
                    {index}. {action.get('title', 'Untitled')}
                  </div>
                  <div class="nx-hint">
                    type {action.get('type', 'task')} · priority {action.get('priority', 'medium')}
                    {(' · owner ' + action['owner']) if action.get('owner') else ''}
                  </div>
                  {('<div style="font-size:.83rem;color:var(--nx-text-soft);margin-top:.3rem">'
                    + str(action.get('detail')) + '</div>') if action.get('detail') else ''}
                </div>""",
            unsafe_allow_html=True,
        )

    if (st.session_state.get("user") or {}).get("role") == "admin":
        st.caption(
            f"Draft content hash: {draft.get('content_hash', '—')[:16]}… "
            "Approval is cryptographically bound to this exact version."
        )


def render_decision_controls(client, payload: dict, *, key_prefix: str = "appr") -> None:
    """Render Approve & Execute, Reject, and Request Changes wired to live endpoints."""
    workflow_id = payload["id"]
    uid = f"{key_prefix}_{workflow_id}"

    col_a, col_b = st.columns(2, gap="small")
    with col_a:
        if st.button("Approve & Execute", type="primary", key=f"approve_{uid}", width="stretch"):
            with st.spinner("Executing the approved actions…"):
                try:
                    result = workflow_service.approve(
                        client, workflow_id, st.session_state.get(f"note_{uid}", "")
                    )
                    _refresh_pending_badge(client)
                    st.success(f"Approved and executed: {result.get('status')}.")
                    st.rerun()
                except Exception as error:
                    show_error(error, context="Approval failed")
    with col_b:
        if st.button("Reject", key=f"reject_{uid}", width="stretch"):
            reason = st.session_state.get(f"reason_{uid}", "")
            if len(reason.strip()) < 3:
                st.warning("Write a rejection reason in the box below first.")
            else:
                try:
                    workflow_service.reject(client, workflow_id, reason)
                    _refresh_pending_badge(client)
                    st.success("Rejected. Nothing was executed.")
                    st.rerun()
                except Exception as error:
                    show_error(error, context="Rejection failed")

    st.text_input(
        "Reviewer note (used on approval)",
        key=f"note_{uid}",
        placeholder="Approved as drafted",
    )
    st.text_area(
        "Reason for rejection, or changes requested",
        key=f"reason_{uid}",
        height=72,
        placeholder="Drop the third action or adjust the owner, then re-draft.",
    )
    if st.button("Request changes (creates a new draft)", key=f"revise_{uid}"):
        feedback = st.session_state.get(f"reason_{uid}", "")
        if len(feedback.strip()) < 3:
            st.warning("Describe the changes you want first.")
        else:
            with st.spinner("Re-drafting with your feedback…"):
                try:
                    result = workflow_service.revise(client, workflow_id, feedback)
                    _refresh_pending_badge(client)
                    st.success(f"New draft v{result.get('current_version')} is waiting for review.")
                    st.rerun()
                except Exception as error:
                    show_error(error, context="Revision failed")


def inline_workflow_approval(
    client,
    workflow_id: str,
    *,
    key_prefix: str,
    heading: str = "Human Approval Required",
) -> None:
    """Fetch a live workflow and render its inline approval gate (or final decision)."""
    try:
        payload = workflow_service.detail(client, workflow_id)
    except Exception as error:
        show_error(error, context="Could not load workflow approval")
        return

    status = (payload.get("status") or "").lower()
    safe_key = re.sub(r"[^a-zA-Z0-9_]", "_", f"{key_prefix}_{workflow_id[:12]}")

    with st.container(key=f"nxapproval_{safe_key}"):
        st.markdown(
            f"""<div class="nx-approval-head">
                  <div style="display:flex;align-items:center;gap:.55rem">
                    <div class="nx-approval-icon">{art.icon('shield', 16, 2)}</div>
                    <div>
                      <div class="nx-approval-title">{heading}</div>
                      <div class="nx-approval-sub">Human-in-the-loop gate · version-bound execution</div>
                    </div>
                  </div>
                  <div>{status_badge(status)}</div>
                </div>""",
            unsafe_allow_html=True,
        )

        if status == "awaiting_approval":
            render_draft_summary(payload)
            st.divider()
            render_decision_controls(client, payload, key_prefix=safe_key)
        elif status == "completed":
            alert(
                f"Approved (v{payload.get('approved_version')}) and executed. "
                f"{len(payload.get('tasks') or [])} task(s) created.",
                "ok",
            )
        elif status == "rejected":
            alert("Rejected by human reviewer — no actions were executed.", "err")
        else:
            render_draft_summary(payload)


def inline_response_approval(
    client,
    *,
    source_key: str,
    prompt_text: str,
    response_text: str,
    document_ids: list[str] | None = None,
    title_hint: str = "",
    workflow_ids: list[str] | None = None,
    tools_used: list[str] | None = None,
    refused: bool = False,
    always_show_trigger: bool = False,
) -> None:
    """Render an immediate Human Approval section right below an agent or chat response.

    * If the agent already created one or more workflows (via ``create_workflow``),
      or the user previously drafted one for this turn, renders the live Approve /
      Reject / Request Changes gate directly inline.
    * Otherwise, when the response/question requires human approval (or when
      ``always_show_trigger=True``), displays an immediate Human Approval card
      with a one-click button to draft the action plan via ``POST /workflows``
      and open the inline approval gate right in place.
    """
    store: dict[str, str] = st.session_state.setdefault("_nx_inline_approvals", {})
    linked_ids = list(workflow_ids or [])
    saved_id = store.get(source_key)
    if saved_id and saved_id not in linked_ids:
        linked_ids.append(saved_id)

    if linked_ids:
        for idx, wf_id in enumerate(linked_ids):
            inline_workflow_approval(
                client,
                wf_id,
                key_prefix=f"{source_key}_{idx}",
                heading="Human Approval Required",
            )
        return

    required, reason = needs_human_approval(
        prompt_text, response_text, tools_used=tools_used, refused=refused
    )
    if not required and not always_show_trigger:
        return
    if refused:
        return

    safe_key = re.sub(r"[^a-zA-Z0-9_]", "_", f"req_{source_key}")
    with st.container(key=f"nxapproval_{safe_key}"):
        st.markdown(
            f"""<div class="nx-approval-head">
                  <div style="display:flex;align-items:center;gap:.55rem">
                    <div class="nx-approval-icon">{art.icon('shield', 16, 2)}</div>
                    <div>
                      <div class="nx-approval-title">Human Approval</div>
                      <div class="nx-approval-sub">
                        {reason or 'Turn this response into a versioned plan for human review before executing.'}
                      </div>
                    </div>
                  </div>
                  <span class="nx-badge nx-badge--warn">Review before action</span>
                </div>""",
            unsafe_allow_html=True,
        )
        col_btn, col_link = st.columns([1.4, 1.0], gap="small")
        with col_btn:
            if st.button(
                "Draft & Open Human Approval →",
                type="primary",
                key=f"draft_inline_{safe_key}",
                width="stretch",
            ):
                draft_request = (
                    f"User request: {(prompt_text or '').strip()[:600]}\n\n"
                    f"Proposed response to review and turn into approved actions:\n"
                    f"{(response_text or '').strip()[:1400]}"
                )
                draft_title = (title_hint or prompt_text or "Review & Execute Plan").strip()[:80]
                with st.spinner("Drafting versioned plan for human approval…"):
                    try:
                        created = workflow_service.create(
                            client,
                            draft_request,
                            title=draft_title,
                            document_ids=document_ids or None,
                        )
                    except Exception as error:
                        show_error(error, context="Could not create approval draft")
                        return
                store[source_key] = created["id"]
                _refresh_pending_badge(client)
                st.rerun()
        with col_link:
            if st.button(
                "Open Approvals Queue",
                key=f"open_queue_{safe_key}",
                width="stretch",
            ):
                safe_switch_page("views/workflows.py")
