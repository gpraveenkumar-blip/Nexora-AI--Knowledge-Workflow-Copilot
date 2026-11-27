"""Page 8 — Tool Registry: contracts, risk levels, permissions, execution history."""
from __future__ import annotations

import json

import streamlit as st

from frontend.components import art
from frontend.components.header import top_bar
from frontend.components.layout import kpi_row, panel
from frontend.components.states import empty, page_header
from frontend.components.status_badges import status_badge
from frontend.services import tool_service
from frontend.utils.context import api, user
from frontend.utils.error_handler import show_error
from frontend.utils.formatters import ms, timestamp

_RISK_TONE = {"low": "green", "medium": "amber", "high": "rose"}


def render() -> None:
    client, account = api(), user()
    top_bar(client, account)
    page_header("Tool Registry", "What the agent can call, its risk tier, JSON schemas and live stats.",
                icon_name="wrench")

    try:
        payload = tool_service.tools(client)
    except Exception as error:
        show_error(error, context="Tool registry")
        return

    tools = payload.get("tools", [])
    policy = payload.get("policy", {})
    low = sum(1 for tool in tools if tool.get("risk_level") == "low")
    medium = sum(1 for tool in tools if tool.get("risk_level") == "medium")
    high = sum(1 for tool in tools if tool.get("risk_level") == "high")

    kpi_row([
        {"label": "Registered tools", "value": str(len(tools)), "icon": "wrench",
         "tone": "indigo", "note": "callable by agents"},
        {"label": "Low risk", "value": str(low), "icon": "check-circle", "tone": "green",
         "note": "read-only or compute"},
        {"label": "Medium risk", "value": str(medium), "icon": "alert", "tone": "amber",
         "note": "reversible internal writes"},
        {"label": "High risk", "value": str(high), "icon": "shield",
         "tone": "rose" if high else "cyan",
         "note": "requires approval" if high else "none shipped"},
    ])

    with panel("Permission Policy for Your Role", key="toolpolicy",
               subtitle="Enforced server-side before any tool executes", icon_name="shield"):
        st.markdown(
            f"""<div class="nx-chip-row">
                  <span class="nx-badge nx-badge--info">role: {policy.get('user_role')}</span>
                  <span class="nx-badge nx-badge--cyan">max risk: {policy.get('max_risk')}</span>
                  {''.join(f'<span class="nx-badge nx-badge--muted">{p}</span>'
                           for p in policy.get('allowed_permissions', []))}
                </div>""",
            unsafe_allow_html=True,
        )

    st.markdown('<div class="nx-spacer"></div>', unsafe_allow_html=True)

    if not tools:
        empty("No tools registered", "The registry is populated at startup from the backend.")
        return

    with panel("Registered Tools", key="toollist", subtitle=f"{len(tools)} tool(s) registered",
               icon_name="layers"):
        f_col1, f_col2 = st.columns([2.2, 1.0], gap="small")
        with f_col1:
            query = st.text_input("Filter tools", placeholder="Search tool name or description…",
                                  key="tool_search", label_visibility="collapsed")
        with f_col2:
            risk_filter = st.selectbox("Risk filter", ["All risk levels", "low", "medium", "high"],
                                       key="tool_risk_filter", label_visibility="collapsed")

        filtered = tools
        if query.strip():
            q = query.strip().lower()
            filtered = [t for t in filtered if q in t["name"].lower() or q in t.get("description", "").lower()]
        if risk_filter != "All risk levels":
            filtered = [t for t in filtered if t.get("risk_level") == risk_filter]

        if not filtered:
            empty("No tools match", "Adjust your search or risk filter above.")
        else:
            for tool in filtered:
                stats = tool.get("execution_stats", {})
                tone = _RISK_TONE.get(tool.get("risk_level", "low"), "indigo")
                st.markdown(
                    f"""<div class="nx-card nx-card--flat" style="margin-bottom:.55rem">
                          <div style="display:flex;justify-content:space-between;gap:.65rem;
                                      align-items:flex-start">
                            <div style="display:flex;gap:.7rem;align-items:flex-start">
                              <div class="nx-kpi-icon nx-kpi-icon--{tone}" style="width:38px;height:38px;flex:0 0 38px">
                                {art.icon('wrench', 17, 1.9)}
                              </div>
                              <div>
                                <div class="nx-entity-title">
                                  {tool['name']} <span class="nx-hint">v{tool.get('version')}</span>
                                </div>
                                <div class="nx-entity-sub">{tool['description']}</div>
                              </div>
                            </div>
                            <div style="text-align:right;white-space:nowrap">
                              {status_badge(tool.get('risk_level', 'low'))}<br/>
                              <span class="nx-hint">
                                {'available' if tool.get('available_to_caller') else 'not permitted'}
                              </span>
                            </div>
                          </div>
                          <div class="nx-chip-row" style="margin-top:.55rem">
                            {''.join(f'<span class="nx-badge nx-badge--muted">{p}</span>'
                                     for p in tool.get('permissions', []))}
                          </div>
                          <div class="nx-hint" style="margin-top:.32rem">
                            executions: <strong>{stats.get('executions', 0)}</strong> ·
                            errors: <strong>{stats.get('errors', 0)}</strong>
                            {(' · requires human approval' if tool.get('requires_approval') else '')}
                          </div>
                        </div>""",
                    unsafe_allow_html=True,
                )
                with st.expander(f"JSON Schemas · {tool['name']}"):
                    left, right = st.columns(2)
                    with left:
                        st.markdown("**Input schema**")
                        st.code(json.dumps(tool.get("input_schema", {}), indent=2), language="json")
                    with right:
                        st.markdown("**Output schema**")
                        st.code(json.dumps(tool.get("output_schema", {}), indent=2), language="json")

    st.markdown('<div class="nx-spacer"></div>', unsafe_allow_html=True)
    with panel("Recent Tool Executions", key="toolexec", subtitle="Newest first",
               icon_name="history"):
        try:
            executions = tool_service.executions(client, limit=30).get("executions", [])
        except Exception as error:
            show_error(error, context="Executions")
            return
        if not executions:
            empty("No tool executions yet", "Run an agent and its tool calls will appear here.")
        else:
            st.dataframe(
                [{"Tool": item["tool"], "Status": item["status"], "Risk": item["risk_level"],
                  "Latency": ms(item["latency_ms"]),
                  "Arguments": json.dumps(item.get("arguments", {}))[:60],
                  "When": timestamp(item.get("created_at"))}
                 for item in executions],
                width="stretch", hide_index=True,
            )


render()
