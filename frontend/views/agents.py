"""Page 5 — AI Agents: clean user results, guided follow-ups, and collapsible traces."""
from __future__ import annotations

import json

import streamlit as st

from frontend.components import art
from frontend.components.approval_gate import extract_workflow_ids, inline_response_approval
from frontend.components.header import top_bar
from frontend.components.layout import panel
from frontend.components.states import alert, empty, page_header, section
from frontend.components.status_badges import status_badge
from frontend.components.trace_panel import render_recommended_questions, render_trace_expander
from frontend.components.voice_ui import render_voice_assistant
from frontend.services import agent_service, document_service
from frontend.utils.context import api, user
from frontend.utils.error_handler import show_error
from frontend.utils.formatters import ms, timestamp
from frontend.utils.session import ensure_session

_AGENT_VISUALS = {
    "copilot": ("indigo", "sparkles"),
    "researcher": ("cyan", "search"),
    "analyst": ("violet", "chart"),
    "planner": ("amber", "workflow"),
}


def _agent_directory(agents: list[dict], selected_name: str) -> None:
    """Visual card strip matching the reference AI Agents view."""
    if not agents:
        return
    cols = st.columns(min(len(agents), 4), gap="small")
    for idx, item in enumerate(agents):
        tone, icon_name = _AGENT_VISUALS.get(item.get("name", ""), ("indigo", "bot"))
        is_selected = item.get("name") == selected_name
        sel_cls = " nx-entity-card--selected" if is_selected else ""
        badge = '<span class="nx-badge nx-badge--ok">Selected</span>' if is_selected else '<span class="nx-badge nx-badge--info">Ready</span>'
        with cols[idx % len(cols)]:
            st.markdown(
                f"""<div class="nx-card{sel_cls}" style="height:100%;padding:.95rem 1rem">
                      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:.55rem">
                        <div class="nx-kpi-icon nx-kpi-icon--{tone}" style="width:38px;height:38px;flex:0 0 38px">
                          {art.icon(icon_name, 18, 1.9)}
                        </div>
                        {badge}
                      </div>
                      <div class="nx-entity-title">{item.get('label', item.get('name'))}</div>
                      <div class="nx-entity-sub">{item.get('description', '')}</div>
                    </div>""",
                unsafe_allow_html=True,
            )
    st.markdown('<div class="nx-spacer"></div>', unsafe_allow_html=True)


def _trace_timeline(trace: list[dict]) -> None:
    if not trace:
        empty("No trace", "The agent produced no steps.")
        return
    for step in trace:
        kind = step.get("type")
        if kind == "llm_call":
            tools = ", ".join(step.get("tool_calls", [])) or "final answer"
            st.markdown(
                f"""<div class="nx-step">
                      <div class="nx-step-title">Step {step.get('step')} — model call</div>
                      <div class="nx-step-body">
                        {step.get('provider', '')}/{step.get('model', '')} ·
                        {ms(step.get('latency_ms'))} · {step.get('input_tokens', 0)} in /
                        {step.get('output_tokens', 0)} out · {tools}
                      </div>
                      <div class="nx-step-body">{(step.get('text') or '')[:300]}</div>
                    </div>""",
                unsafe_allow_html=True,
            )
        elif kind == "tool_call":
            ok = step.get("ok")
            st.markdown(
                f"""<div class="nx-step {'nx-step--error' if not ok else ''}">
                      <div class="nx-step-title">
                        Step {step.get('step')} — tool <code>{step.get('tool')}</code>
                        {'· success' if ok else '· failed'}
                      </div>
                      <div class="nx-step-body">
                        risk {step.get('risk_level', '—')} · {ms(step.get('latency_ms'))}
                        {('· ' + step.get('error', '')) if not ok else ''}
                      </div>
                    </div>""",
                unsafe_allow_html=True,
            )
            with st.expander(f"Arguments and result · {step.get('tool')}"):
                st.markdown("**Arguments**")
                st.code(json.dumps(step.get("arguments", {}), indent=2), language="json")
                if ok:
                    st.markdown("**Result**")
                    st.code(json.dumps(step.get("result", {}), indent=2, default=str)[:4000],
                            language="json")
        elif kind == "llm_error":
            st.markdown(
                f"""<div class="nx-step nx-step--error">
                      <div class="nx-step-title">Step {step.get('step')} — model error</div>
                      <div class="nx-step-body">{step.get('error', '')}</div>
                    </div>""",
                unsafe_allow_html=True,
            )


def _render_execution(client, payload: dict, *, document_ids: list[str] | None = None, is_admin: bool = False) -> None:
    dev_mode = is_admin and bool(st.session_state.get("developer_mode", False))
    section("Result")
    st.markdown(
        f"**{payload.get('agent_label', payload.get('agent'))}** · "
        f"{status_badge(payload.get('status', ''))}",
        unsafe_allow_html=True,
    )
    if payload.get("error"):
        alert(payload["error"], "err")
    if payload.get("answer"):
        st.markdown(payload["answer"])
    if is_admin and payload.get("tools_used"):
        st.caption("Tools used: " + ", ".join(payload["tools_used"]))

    # Context-grounded follow-up questions/tasks
    if payload.get("recommended_questions"):
        render_recommended_questions(
            payload.get("recommended_questions"),
            key_prefix=f"agent_rec_{payload.get('id', 'latest')}",
            state_key="pending_agent_task",
            heading="Recommended Next Tasks",
        )

    # Immediate Human Approval gate right after the agent responds.
    if payload.get("status") == "completed" or extract_workflow_ids(payload):
        exec_id = str(payload.get("id") or "latest")
        inline_response_approval(
            client,
            source_key=f"agent_{exec_id}",
            prompt_text=payload.get("task", ""),
            response_text=payload.get("answer", ""),
            document_ids=document_ids,
            title_hint=f"{payload.get('agent_label', 'Agent')}: {(payload.get('task') or '')[:60]}",
            workflow_ids=extract_workflow_ids(payload),
            tools_used=payload.get("tools_used") or [],
            always_show_trigger=(payload.get("agent") == "planner"),
        )

    # Technical observability strictly restricted to admin users
    if is_admin:
        if payload.get("trace_metadata"):
            render_trace_expander(
                payload.get("trace_metadata"),
                expanded=dev_mode,
                key_prefix=f"agent_trace_{payload.get('id', 'latest')}",
            )
        with st.expander("Step-by-Step Tool Trace", expanded=dev_mode):
            st.caption(
                f"Engine: {payload.get('engine', '—')} · provider "
                f"{payload.get('provider', '—')}/{payload.get('model', '—')} · "
                f"{payload.get('iterations', 0)} step(s) · {ms(payload.get('latency_ms'))}"
            )
            _trace_timeline(payload.get("trace", []))


def render() -> None:
    ensure_session()
    client, account = api(), user()
    top_bar(client, account)
    is_admin = (account or {}).get("role") == "admin"
    page_header("AI Agents",
                ("Permission-checked tool-using agents with clean results and on-demand traces." if is_admin else "Run specialized AI agents over your documents with human-approved workflows."),
                icon_name="bot")

    try:
        agents = agent_service.agents(client).get("agents", [])
    except Exception as error:
        show_error(error, context="Agents")
        return

    # If the user clicked a Recommended Next Task button, pre-fill and run it cleanly.
    pending_task = st.session_state.pop("pending_agent_task", None)
    if pending_task:
        st.session_state["agent_task"] = pending_task

    labels = {item["name"]: item for item in agents}
    current_choice = st.session_state.get("agent_choice") or (list(labels)[0] if labels else "")
    _agent_directory(agents, current_choice)

    with panel("Launch Agent Run", key="agentform",
               subtitle="Every tool call is schema-validated and checked against your role policy",
               icon_name="play"):
        col_a, col_b = st.columns([1.35, 2.65], gap="medium")
        with col_a:
            choice = st.selectbox("Agent", list(labels),
                                  format_func=lambda name: labels[name]["label"],
                                  key="agent_choice")
            st.caption(labels[choice]["description"])
            try:
                documents = document_service.list_documents(client, status="indexed").get("documents", [])
            except Exception:
                documents = []
            labels_by_id = {doc["id"]: doc["filename"] for doc in documents}
            scope = st.multiselect("Attach documents", list(labels_by_id),
                                   format_func=lambda i: labels_by_id[i], key="agent_scope")
        with col_b:
            task = st.text_area(
                "Task", height=132, key="agent_task",
                placeholder="Summarise the vendor agreement and calculate the late fee for 2 months.")
            if st.button("Run Agent →", type="primary", key="run_agent", width="stretch"):
                if len(task.strip()) < 3:
                    alert("Describe the task first.", "warn")
                else:
                    with st.spinner("The agent is reasoning and calling tools…"):
                        try:
                            payload = agent_service.run(
                                client,
                                task,
                                choice,
                                scope or None,
                                conversation_id=st.session_state.get("agent_conversation_id"),
                            )
                        except Exception as error:
                            show_error(error, context="Agent run failed")
                            payload = None
                    if payload:
                        st.session_state.setdefault("agent_chat_messages", [])
                        st.session_state["agent_conversation_id"] = payload.get("conversation_id") or st.session_state.get("agent_conversation_id")
                        st.session_state["agent_chat_messages"].append({"role": "user", "content": task})
                        st.session_state["agent_chat_messages"].append({"role": "assistant", "content": payload.get("answer") or payload.get("error") or ""})
                        st.session_state["last_execution"] = payload
                        st.rerun()

    execution = st.session_state.get("last_execution")
    is_admin = account.get("role") == "admin"
    st.session_state.setdefault("agent_chat_messages", [])
    st.session_state.setdefault("agent_conversation_id", None)

    if st.session_state.get("agent_chat_messages"):
        st.markdown('<div class="nx-spacer"></div>', unsafe_allow_html=True)
        with panel("Agent Conversation", key="agentchat",
                   subtitle="Multi-turn agent session — ask follow-up questions seamlessly",
                   icon_name="chat"):
            if st.button("+ New Agent Conversation", key="new_agent_conv"):
                st.session_state["agent_chat_messages"] = []
                st.session_state["agent_conversation_id"] = None
                st.session_state["last_execution"] = None
                st.rerun()
            for turn in st.session_state["agent_chat_messages"]:
                with st.chat_message(turn["role"]):
                    st.markdown(turn["content"])

    latest_agent_reply = (st.session_state.get("last_execution") or {}).get("answer", "")
    voiced_followup = render_voice_assistant(
        client,
        key="agents_voice",
        last_response_text=latest_agent_reply,
        speak_id=str(len(latest_agent_reply)),
    )
    followup = st.chat_input("Continue chatting with the AI Agent or give a follow-up task…") or voiced_followup
    if followup:
        with st.spinner("The agent is reasoning…"):
            try:
                payload = agent_service.run(
                    client,
                    followup,
                    current_choice,
                    st.session_state.get("agent_scope") or None,
                    conversation_id=st.session_state.get("agent_conversation_id"),
                )
            except Exception as error:
                show_error(error, context="Agent follow-up failed")
                payload = None
        if payload:
            st.session_state["agent_conversation_id"] = payload.get("conversation_id") or st.session_state.get("agent_conversation_id")
            st.session_state["agent_chat_messages"].append({"role": "user", "content": followup})
            st.session_state["agent_chat_messages"].append({"role": "assistant", "content": payload.get("answer") or payload.get("error") or ""})
            st.session_state["last_execution"] = payload
            st.rerun()

    if execution:
        st.markdown('<div class="nx-spacer"></div>', unsafe_allow_html=True)
        with panel("Latest Agent Output", key="agentresult",
                   subtitle="Answer, follow-up suggestions, and approval controls",
                   icon_name="activity"):
            _render_execution(client, execution, document_ids=st.session_state.get("agent_scope") or None, is_admin=is_admin)

    st.markdown('<div class="nx-spacer"></div>', unsafe_allow_html=True)
    with panel("Recent Executions", key="agenthistory", subtitle="Click Open to inspect any previous run",
               icon_name="history"):
        try:
            recent = agent_service.recent(client, limit=15).get("executions", [])
        except Exception as error:
            show_error(error, context="Recent executions")
            return

        if not recent:
            empty("No agent runs yet", ("Run an agent above and its full trace will appear here." if is_admin else "Run an agent above and your recent results will appear here."))
        else:
            for run in recent:
                tone, icon_name = _AGENT_VISUALS.get(run.get("agent", ""), ("indigo", "bot"))
                col_info, col_btn = st.columns([5.2, 0.9], gap="small")
                with col_info:
                    st.markdown(
                        f"""<div class="nx-entity-card">
                              <div class="nx-entity-left">
                                <div class="nx-kpi-icon nx-kpi-icon--{tone}" style="width:36px;height:36px;flex:0 0 36px">
                                  {art.icon(icon_name, 17, 1.9)}
                                </div>
                                <div style="min-width:0">
                                  <div class="nx-entity-title">{run.get('agent')} · {(run.get('task') or '')[:92]}</div>
                                  <div class="nx-entity-sub">
                                    {run.get('iterations', 0)} step(s) ·
                                    {', '.join(run.get('tools_used', [])) or 'no tools'} ·
                                    {ms(run.get('latency_ms'))} · {timestamp(run.get('started_at'))}
                                  </div>
                                </div>
                              </div>
                              <div>{status_badge(run.get('status', ''))}</div>
                            </div>""",
                        unsafe_allow_html=True,
                    )
                with col_btn:
                    st.markdown('<div style="height:0.65rem"></div>', unsafe_allow_html=True)
                    if st.button("Open", key=f"open_{run['id']}", width="stretch"):
                        try:
                            st.session_state["last_execution"] = agent_service.execution(client, run["id"])
                            st.rerun()
                        except Exception as error:
                            show_error(error, context="Load execution")


render()
