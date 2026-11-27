"""Page 11 — Pipeline Trace & Observability.

Dedicated technical view isolating RAG & LLM pipeline internals (query tokenization,
chunking parameters, embedding model & dimension, retrieved vector DB IDs & scores,
context chunks, latency breakdown, and $0.00-safe cost estimation) alongside
aggregate usage charts, provider breakdowns, failures, and raw execution spans.
"""
from __future__ import annotations

import streamlit as st

from frontend.components.charts import dual_axis_chart, grouped_bars, line_chart
from frontend.components.header import top_bar
from frontend.components.layout import kpi_row, panel, stat_line
from frontend.components.states import alert, empty, page_header
from frontend.components.trace_panel import render_trace_inspector
from frontend.services import health_service
from frontend.utils.context import api, user
from frontend.utils.error_handler import show_error
from frontend.utils.formatters import human_int, money_usd, ms, percent, timestamp


def render() -> None:
    client, account = api(), user()
    top_bar(client, account)
    head_col, win_col = st.columns([3.4, 1.0], gap="small")
    with head_col:
        page_header(
            "Pipeline Trace & Observability",
            "Inspect per-query RAG tokenization, chunking, vector IDs, latency, and $0.00-safe cost estimates.",
            icon_name="eye",
        )
    with win_col:
        st.markdown('<div style="height:0.55rem"></div>', unsafe_allow_html=True)
        days = st.selectbox(
            "Window", [7, 14, 30, 90], index=2, key="obs_window",
            format_func=lambda d: f"Last {d} days",
            label_visibility="collapsed",
        )

    try:
        metrics = health_service.metrics(client, days=int(days))
    except Exception as error:
        show_error(error, context="Metrics")
        return

    kpi_row([
        {"label": "Requests", "value": human_int(metrics.get("requests")), "icon": "activity",
         "tone": "indigo", "note": f"last {days} days"},
        {"label": "Input tokens", "value": human_int(metrics.get("input_tokens")), "icon": "layers",
         "tone": "violet", "note": "prompt side"},
        {"label": "Output tokens", "value": human_int(metrics.get("output_tokens")), "icon": "chat",
         "tone": "cyan", "note": "completion side"},
        {"label": "Estimated cost", "value": money_usd(metrics.get("estimated_cost_usd")),
         "icon": "gauge", "tone": "amber", "note": "$0.00 for free/local"},
    ])

    tab_inspector, tab_metrics, tab_providers = st.tabs([
        "Pipeline Trace Inspector",
        "Usage, Latency & Cost",
        "Providers, Failures & Spans",
    ])

    # ------------------------------------------------- Tab 1: Pipeline Trace Inspector
    with tab_inspector:
        with panel(
            "Live RAG & Agent Pipeline Traces",
            key="obspipeline",
            subtitle="Inspect tokenization, chunking config, vector DB IDs, relevance scores, and cost per query",
            icon_name="eye",
        ):
            try:
                p_data = health_service.pipeline_traces(client, limit=50)
                items = p_data.get("traces", [])
            except Exception as error:
                show_error(error, context="Pipeline traces")
                items = []

            if not items:
                empty(
                    "No pipeline traces recorded yet",
                    "Ask a question in AI Assistant or run an AI Agent — every query's tokenization, "
                    "chunking, vector IDs, and cost breakdown will appear here automatically.",
                )
            else:
                labels = [
                    f"{row.get('operation', 'rag')} · {row.get('trace_id', '')} · "
                    f"{(row.get('question') or '')[:64]} ({timestamp(row.get('timestamp'))})"
                    for row in items
                ]
                chosen_idx = st.selectbox(
                    "Select a pipeline run to inspect",
                    options=list(range(len(items))),
                    format_func=lambda idx: labels[idx],
                    key="obs_trace_picker",
                )
                selected = items[chosen_idx]
                st.markdown(f"**Query / Task:** {selected.get('question') or '—'}")
                if selected.get("answer_preview"):
                    st.caption(f"Answer preview: {selected['answer_preview']}")

                render_trace_inspector(
                    selected.get("trace_metadata") or {},
                    key_prefix=f"obs_inspect_{chosen_idx}",
                )

                st.markdown('<div class="nx-spacer"></div>', unsafe_allow_html=True)
                with st.expander(f"All recent pipeline runs ({len(items)})"):
                    st.dataframe(
                        [
                            {
                                "Trace ID": row.get("trace_id", ""),
                                "Operation": row.get("operation", ""),
                                "Query": (row.get("question") or "")[:70],
                                "Chunks": ((row.get("trace_metadata") or {}).get("retrieval") or {}).get("chunks_retrieved", 0),
                                "Tokens": ((row.get("trace_metadata") or {}).get("tokenization") or {}).get("total_tokens", 0),
                                "Cost": ((row.get("trace_metadata") or {}).get("cost") or {}).get("formatted", "$0.00"),
                                "Latency": ms(((row.get("trace_metadata") or {}).get("latency") or {}).get("total_ms", 0)),
                                "When": timestamp(row.get("timestamp")),
                            }
                            for row in items
                        ],
                        width="stretch",
                        hide_index=True,
                    )

    # ------------------------------------------------- Tab 2: Usage, Latency & Cost
    with tab_metrics:
        kpi_row([
            {"label": "Average latency", "value": ms(metrics.get("average_latency_ms")),
             "icon": "clock", "tone": "green", "note": "per model call"},
            {"label": "Error rate", "value": percent(metrics.get("error_rate"), 1),
             "icon": "alert", "tone": "rose" if metrics.get("errors") else "green",
             "note": f"{metrics.get('errors', 0)} failures"},
            {"label": "Estimated token rows", "value": human_int(metrics.get("estimated_token_rows")),
             "icon": "info", "tone": "violet", "note": "provider omitted usage"},
            {"label": "Agent engine", "value": metrics.get("agent_engine", "—"),
             "icon": "bot", "tone": "indigo", "note": "execution runtime"},
        ])

        if not metrics.get("has_data"):
            alert(metrics.get("note", "No model calls recorded in this window."), "info")

        timeline = metrics.get("timeline", [])
        with panel("Requests & Latency (ms)", key="obshero",
                   subtitle=f"Daily volume overlaid with mean response latency · last {days} days",
                   icon_name="activity"):
            dual_axis_chart(
                timeline, "date",
                "requests", "Requests",
                "average_latency_ms", "Latency (ms)",
                height=265,
            )

        st.markdown('<div class="nx-spacer"></div>', unsafe_allow_html=True)
        left, right = st.columns(2, gap="medium")
        with left:
            with panel("Tokens per Day", key="obstokens", subtitle="Input vs output tokens",
                       icon_name="layers"):
                grouped_bars(timeline, "date", ["input_tokens", "output_tokens"], height=220)
        with right:
            with panel("Cost per Day (USD)", key="obscost", subtitle="Estimated from published provider prices",
                       icon_name="gauge"):
                line_chart(timeline, "date", "cost_usd", height=220, colour="#7c3aed")

    # ------------------------------------------------- Tab 3: Providers, Failures & Spans
    with tab_providers:
        with panel("Provider Usage Breakdown", key="obsproviders", subtitle="Measured across every model call",
                   icon_name="database"):
            providers = metrics.get("providers", [])
            if not providers:
                empty("No provider usage recorded", "Make a request through AI Assistant or AI Agents first.")
            else:
                st.dataframe(
                    [{"Provider": row["provider"], "Model": row["model"], "Requests": row["requests"],
                      "Input": row["input_tokens"], "Output": row["output_tokens"],
                      "Cost": money_usd(row["cost_usd"]),
                      "Avg latency": ms(row["average_latency_ms"])}
                     for row in providers],
                    width="stretch", hide_index=True,
                )
            st.caption(metrics.get("note", ""))

        st.markdown('<div class="nx-spacer"></div>', unsafe_allow_html=True)
        left2, right2 = st.columns([1, 1], gap="medium")
        with left2:
            with panel("Recent Failures", key="obsfail", subtitle="Provider error codes and timings",
                       icon_name="alert"):
                try:
                    failures = health_service.failures(client, limit=15).get("failures", [])
                except Exception as error:
                    show_error(error, context="Failures")
                    failures = []
                if not failures:
                    alert("No failed model calls recorded.", "ok")
                else:
                    st.dataframe(
                        [{"Provider": row["provider"], "Model": row["model"],
                          "Operation": row["operation"], "Error": row["error_code"],
                          "Latency": ms(row["latency_ms"]), "When": timestamp(row["created_at"])}
                         for row in failures],
                        width="stretch", hide_index=True,
                    )
        with right2:
            with panel("Execution Traces", key="obstraces", subtitle="Span latency summary",
                       icon_name="history"):
                try:
                    traces = health_service.traces(client, limit=200)
                except Exception as error:
                    show_error(error, context="Traces")
                    return
                spans = traces.get("span_latency_ms", {})
                if not spans:
                    empty("No spans recorded", "Traces are written automatically as requests are served.")
                else:
                    stat_line([("Traces", str(traces.get("traces", 0))),
                               ("Spans", str(traces.get("spans", 0)))])
                    st.dataframe(
                        [{"Span": name, "Count": values["count"], "Mean latency": ms(values["mean"])}
                         for name, values in spans.items()],
                        width="stretch", hide_index=True,
                    )
                    with st.expander("Recent trace events"):
                        st.dataframe(traces.get("recent", [])[:40], width="stretch", hide_index=True)


render()
