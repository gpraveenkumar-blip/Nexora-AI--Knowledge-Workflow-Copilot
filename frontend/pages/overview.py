"""Page 1 — Dashboard.

Every figure comes from `/overview`, `/observability/metrics` and `/documents`.
Trends are computed from the API's own daily series; where a real comparison is
not available the card shows a factual note instead of an invented percentage.
"""
from __future__ import annotations

from datetime import datetime, timezone

import streamlit as st

from frontend.components.charts import dual_line_chart
from frontend.components.header import top_bar
from frontend.components.layout import activity_feed, hero, kpi_row, panel, quick_actions, stat_line
from frontend.components.states import alert, empty, kv_table
from frontend.services import document_service, health_service
from frontend.utils.context import api, user
from frontend.utils.error_handler import show_error
from frontend.utils.formatters import human_int, money_usd, ms, percent, timestamp


def _trend(current: float, previous: float) -> tuple[str, str]:
    """Percentage change with an honest label, or ('', '') when not comparable."""
    if previous <= 0:
        return "", ""
    change = (current - previous) / previous
    if abs(change) < 0.005:
        return "0%", "vs previous 7 days"
    sign = "+" if change > 0 else ""
    return f"{sign}{change * 100:.0f}%", "vs previous 7 days"


def _weekly_split(rows: list[dict], field: str) -> tuple[float, float]:
    """Sum of the last 7 buckets and the 7 before them."""
    values = [float(row.get(field, 0) or 0) for row in rows]
    return sum(values[-7:]), sum(values[-14:-7])


def _documents_added(documents: list[dict]) -> tuple[float, float]:
    now = datetime.now(timezone.utc)

    def count_between(start_days: int, end_days: int) -> float:
        total = 0
        for document in documents:
            raw = document.get("created_at")
            if not raw:
                continue
            try:
                created = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            except ValueError:
                continue
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
            age = (now - created).days
            if start_days <= age < end_days:
                total += 1
        return float(total)

    return count_between(0, 7), count_between(7, 14)


def render() -> None:
    client, account = api(), user()
    is_admin = (account or {}).get("role") == "admin"
    top_bar(client, account)

    try:
        data = health_service.overview(client)
    except Exception as error:
        show_error(error, context="Could not load the dashboard")
        return

    usage = data.get("usage", {})
    system = data.get("system", {})

    metrics: dict = {}
    if is_admin:
        try:
            metrics = health_service.metrics(client, days=14)
        except Exception:
            metrics = {}
    timeline = metrics.get("timeline", [])

    try:
        documents = document_service.list_documents(client, limit=200).get("documents", [])
    except Exception:
        documents = []

    # ---------------------------------------------------------------- hero
    hero(
        eyebrow="Admin Console ready" if is_admin else "Workspace ready",
        title="Welcome to",
        highlight="NEXORA AI",
        subtitle="Your Intelligent Knowledge & Workflow Copilot",
        text="Search, analyse, automate and collaborate across your documents — with "
             "page-level citations, tool-using agents and human-approved workflows.",
        primary_label="Start AI Assistant →",
        primary_page="pages/assistant.py",
        secondary_label="Explore Features",
        secondary_page="pages/help_page.py",
    )

    # ----------------------------------------------------------------- KPIs
    requests_now, requests_prev = _weekly_split(timeline, "requests")
    docs_now, docs_prev = _documents_added(documents)
    request_trend, request_note = _trend(requests_now, requests_prev)
    doc_trend, doc_note = _trend(docs_now, docs_prev)

    indexed = sum(1 for document in documents if document.get("status") == "indexed")
    failed = sum(1 for document in documents if document.get("status") == "failed")
    pending_count = data.get("pending_approvals") or 0

    kpi_row([
        {
            "label": "Knowledge sources",
            "value": human_int(data.get("documents")),
            "icon": "database", "tone": "indigo",
            "trend": doc_trend, "note": doc_note or f"{indexed} indexed · {failed} failed",
        },
        {
            "label": "Model requests (30d)",
            "value": human_int(usage.get("requests")),
            "icon": "chat", "tone": "violet",
            "trend": request_trend, "note": request_note or "last 30 days",
        },
        {
            "label": "Agent executions",
            "value": human_int(data.get("agent_executions")),
            "icon": "bot", "tone": "amber",
            "note": f"{human_int(data.get('tasks'))} tasks created",
        },
        {
            "label": "Pending approvals",
            "value": human_int(pending_count),
            "icon": "shield", "tone": "green" if not pending_count else "rose",
            "note": "queue clear" if not pending_count else "needs human review",
        },
    ])

    # ------------------------------------------------------------- panels
    left, middle, right = st.columns([1.6, 1.15, 1.0], gap="medium")

    with left:
        with panel(
            "Analytics Overview",
            key="analytics",
            subtitle="Model requests and token volume, last 14 days",
            action_label="Observability →" if is_admin else "",
            action_page="pages/observability.py" if is_admin else "",
            icon_name="chart",
        ):
            if not timeline:
                empty("No model activity yet",
                      "Ask a question in the AI Assistant and this chart will populate from live backend metrics.")
            else:
                peak = max((row.get("requests", 0) for row in timeline), default=0)
                stat_line([
                    ("Peak requests/day", human_int(peak)),
                    ("Total tokens", human_int(metrics.get("total_tokens"))),
                    ("Avg latency", ms(metrics.get("average_latency_ms"))),
                ])
                chart_rows = [
                    {
                        "date": row.get("date"),
                        "Requests": row.get("requests", 0),
                        "Tokens (k)": round((row.get("input_tokens", 0)
                                             + row.get("output_tokens", 0)) / 1000, 1),
                    }
                    for row in timeline
                ]
                dual_line_chart(
                    chart_rows, "date",
                    [("Requests", "Requests", "#3b82f6"),
                     ("Tokens (k)", "Tokens (k)", "#7c3aed")],
                    height=245,
                    highlight_peak=True,
                )

    with middle:
        with panel(
            "Recent Activity",
            key="activity",
            subtitle="Live audit trail",
            action_label="View all →" if is_admin else "",
            action_page="pages/activity.py" if is_admin else "",
            icon_name="activity",
        ):
            events = data.get("recent_activity", [])
            activity_feed(events[:5], empty_text="No events yet — upload a document to start.")

    with right:
        with panel("Quick Actions", key="quick", subtitle="Jump straight in",
                   icon_name="zap"):
            if is_admin:
                quick_actions([
                    ("Upload Document", "upload", "pages/knowledge_base.py"),
                    ("Create Workflow", "workflow", "pages/workflows.py"),
                    ("Search Knowledge", "search", "pages/search_explorer.py"),
                    ("Manage Agents", "bot", "pages/agents.py"),
                ])
            else:
                quick_actions([
                    ("Upload Document", "upload", "pages/knowledge_base.py"),
                    ("Create Workflow", "workflow", "pages/workflows.py"),
                    ("Ask AI Assistant", "chat", "pages/assistant.py"),
                    ("Manage Agents", "bot", "pages/agents.py"),
                ])

    st.markdown('<div class="nx-spacer"></div>', unsafe_allow_html=True)

    # ------------------------------------------------- second row of panels
    left2, right2 = st.columns([1.55, 1.15], gap="medium")

    with left2:
        with panel("Knowledge Base Health", key="kbhealth",
                   subtitle="Indexing state and embedding configuration",
                   action_label="Open Knowledge Base →",
                   action_page="pages/knowledge_base.py",
                   icon_name="database"):
            embedding = system.get("embedding", {}) or {}
            index = system.get("index", {}) or {}
            col_a, col_b = st.columns(2, gap="medium")
            with col_a:
                kv_table([
                    ("Documents", human_int(data.get("documents"))),
                    ("Indexed chunks", human_int(data.get("chunks"))),
                    ("Failed documents", human_int(data.get("failed_documents"))),
                ])
            with col_b:
                kv_table([
                    ("Embedding", embedding.get("provider", "—")),
                    ("Vector backend", system.get("vector_backend", "—")),
                    ("Index loaded", "yes" if index.get("loaded") else "no"),
                ])
            if system.get("notes"):
                for note in system["notes"]:
                    alert(note, "warn")

    with right2:
        with panel("System Status", key="sysstatus",
                   subtitle="Measured, not assumed",
                   action_label="Settings →" if is_admin else "",
                   action_page="pages/settings.py" if is_admin else "",
                   icon_name="settings"):
            provider = data.get("provider", {})
            kv_table([
                ("Health", system.get("status", "unknown")),
                ("Provider", provider.get("label", provider.get("provider", "—"))),
                ("Model", (provider.get("model") or "not set")[:30]),
                ("Error rate (30d)", percent(usage.get("error_rate"), 1)),
                ("Estimated cost (30d)", money_usd(usage.get("estimated_cost_usd"))),
                ("Environment", system.get("environment", "—")),
            ])
            if not provider.get("configured"):
                if is_admin:
                    alert("No provider key yet. Answers stay labelled as extractive until one is "
                          "added in Settings → LLM configuration.", "warn")
                else:
                    alert("No AI provider key is configured yet. Ask your workspace administrator "
                          "to enable an LLM provider.", "info")

    st.markdown(
        f'<div class="nx-hint" style="margin-top:1.15rem;text-align:center">'
        f"NEXORA AI v{system.get('version', '—')} · live backend data · "
        f"{timestamp(datetime.now(timezone.utc).isoformat())}</div>",
        unsafe_allow_html=True,
    )


render()
