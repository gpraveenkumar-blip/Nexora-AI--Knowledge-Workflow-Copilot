"""Page 10 — Evaluations: measured RAG quality with donut chart, comparison bars and gates."""
from __future__ import annotations

import streamlit as st

from frontend.components.charts import comparison_bars, donut_metric, gauge_row, score_bars
from frontend.components.header import top_bar
from frontend.components.layout import kpi_row, panel, stat_line
from frontend.components.states import alert, empty, kv_table, page_header
from frontend.services import eval_service
from frontend.utils.context import api, user
from frontend.utils.error_handler import show_error
from frontend.utils.formatters import ms, percent, timestamp

METRIC_LABELS = {
    "precision_at_k": "Precision@K",
    "recall_at_k": "Recall@K",
    "mrr": "MRR",
    "hit_rate_at_k": "Hit rate@K",
    "citation_correctness": "Citation correctness",
    "faithfulness_overlap": "Faithfulness (overlap)",
    "answer_relevance_overlap": "Answer relevance (overlap)",
    "context_relevance_overlap": "Context relevance (overlap)",
    "refusal_accuracy": "Refusal accuracy",
    "abstention_on_unanswerable": "Abstention on unanswerable",
}


def render() -> None:
    client, account = api(), user()
    top_bar(client, account)
    page_header("Evaluations", "RAG and agent quality measured against the labelled evaluation dataset.",
                icon_name="gauge")

    try:
        report = eval_service.report(client)
    except Exception as error:
        show_error(error, context="Evaluation report")
        return

    dataset = report.get("dataset", {})
    if dataset.get("error"):
        alert(f"Dataset problem: {dataset['error']}", "warn")

    summary = report.get("summary", {})
    gates = report.get("gates", {})
    latest = report.get("latest_run")

    kpi_row([
        {"label": "Cases", "value": str(dataset.get("cases", "—")), "icon": "layers",
         "tone": "indigo", "note": "labelled questions"},
        {"label": "Answerable", "value": str(dataset.get("answerable", "—")), "icon": "check-circle",
         "tone": "green", "note": "must be answered"},
        {"label": "Unanswerable", "value": str(dataset.get("unanswerable", "—")), "icon": "x-circle",
         "tone": "amber", "note": "must be refused"},
        {"label": "Release Gates", "value": "PASS" if gates.get("passed") else "FAIL",
         "icon": "shield", "tone": "green" if gates.get("passed") else "rose",
         "note": "quality thresholds"},
    ])

    top_left, top_right = st.columns([1.05, 1.45], gap="medium")

    with top_left:
        with panel("Performance Metrics", key="evaldonut",
                   subtitle="Overall outcome accuracy & release gate status", icon_name="gauge"):
            if not latest:
                empty("No evaluation run yet",
                      "Run the evaluation suite below to populate measured accuracy, recall and citation scores.")
            else:
                refusal_acc = float(summary.get("refusal_accuracy", 0.0) or 0.0)
                cit_acc = float(summary.get("citation_correctness", 0.0) or 0.0)
                recall = float(summary.get("recall_at_k", 0.0) or 0.0)
                overall = (refusal_acc + cit_acc + recall) / 3.0
                correct_pct = round(refusal_acc * 100, 1)
                partial_pct = round(max(0.0, (1.0 - refusal_acc) * 0.5) * 100, 1)
                wrong_pct = round(max(0.0, 100.0 - correct_pct - partial_pct), 1)
                donut_metric(
                    overall,
                    label="Composite",
                    breakdown=[
                        ("Refusal Acc.", correct_pct, "#22d3ee"),
                        ("Gap (Partial)", partial_pct, "#6366f1"),
                        ("Error Margin", wrong_pct, "#f43f5e"),
                    ],
                    height=225,
                )
                if gates.get("passed"):
                    alert("All quality gates passed.", "ok")
                else:
                    alert("Quality gates failed: " + "; ".join(gates.get("failures", [])), "err")

    with top_right:
        with panel("Metric Comparison", key="evalcomp",
                   subtitle="Key retrieval & grounding metrics side by side", icon_name="chart"):
            if not latest:
                empty("Awaiting first run",
                      "The dataset ships in datasets/eval_cases.jsonl and references the sample PDFs.")
            else:
                stat_line([
                    ("Cases", str(latest.get("cases"))),
                    ("Scored", str(summary.get("scored", "—"))),
                    ("Errors", str(summary.get("errors", "—"))),
                    ("Duration", ms(latest.get("duration_ms"))),
                    ("When", timestamp(latest.get("created_at"))),
                ])
                comp_keys = ["recall_at_k", "precision_at_k", "mrr", "citation_correctness", "refusal_accuracy"]
                comp_labels = ["Recall@K", "Prec@K", "MRR", "Citations", "Refusal"]
                comp_vals = [round(float(summary.get(k, 0.0) or 0.0) * 100, 1) for k in comp_keys]
                comparison_bars(comp_labels, comp_vals, height=220, suffix="%")

    st.markdown('<div class="nx-spacer"></div>', unsafe_allow_html=True)

    run_col, detail_col = st.columns([1.0, 1.5], gap="medium")
    with run_col:
        with panel("Run Evaluation", key="evalrun",
                   subtitle="Executes the live RAG retrieval & generation pipeline",
                   icon_name="play"):
            limit = st.number_input("Cases to run (0 = all)", min_value=0, max_value=200,
                                    value=0, step=5, key="eval_limit")
            judge = st.checkbox("Use the LLM judge (costs tokens)", value=False, key="eval_judge")
            if st.button("Run Evaluation →", type="primary", key="run_eval", width="stretch"):
                with st.spinner("Running the pipeline over the evaluation dataset…"):
                    try:
                        result = eval_service.run(client, judge, int(limit) or None)
                    except Exception as error:
                        show_error(error, context="Evaluation run failed")
                        result = None
                if result:
                    st.success(f"Scored {result.get('scored')} of {result.get('cases')} cases.")
                    st.rerun()
            alert("Metrics ending in “overlap” are deterministic lexical proxies and labelled as such.",
                  "info")

    with detail_col:
        with panel("Gate Threshold Gauges", key="evalgauge",
                   subtitle="Live scores plotted against release thresholds", icon_name="shield"):
            if not latest:
                empty("No gate metrics yet", "Trigger an evaluation run on the left.")
            else:
                gauge_row([
                    ("Recall@K", summary.get("recall_at_k", 0), 0.5),
                    ("MRR", summary.get("mrr", 0), 0.4),
                    ("Citations", summary.get("citation_correctness", 0), 0.6),
                    ("Refusal", summary.get("refusal_accuracy", 0), 0.8),
                ])

    if not latest:
        return

    st.markdown('<div class="nx-spacer"></div>', unsafe_allow_html=True)
    left2, right2 = st.columns([1.3, 1], gap="medium")
    with left2:
        with panel("All Measured Metrics", key="evalbars", subtitle="Higher is better",
                   icon_name="chart"):
            score_bars([(METRIC_LABELS.get(key, key), summary.get(key, 0))
                        for key in METRIC_LABELS if key in summary])
    with right2:
        with panel("Run Summary", key="evalsummary", subtitle="Latency and coverage",
                   icon_name="activity"):
            kv_table([
                ("Answer rate", percent(summary.get("answer_rate", 0))),
                ("Mean latency", ms(summary.get("mean_latency_ms"))),
                ("p95 latency", ms(summary.get("p95_latency_ms"))),
                ("K", str(summary.get("k", "—"))),
            ])
            if summary.get("metric_notes"):
                with st.expander("How these metrics are defined"):
                    for name, note in summary["metric_notes"].items():
                        st.markdown(f"- **{name}** — {note}")

    records = report.get("records", [])
    if records:
        st.markdown('<div class="nx-spacer"></div>', unsafe_allow_html=True)
        with panel("Per-Case Results", key="evalrecords",
                   subtitle=f"{len(records)} case(s)", icon_name="file"):
            st.dataframe(
                [{
                    "Case": record.get("id"),
                    "Answerable": record.get("answerable"),
                    "Refused": record.get("refused"),
                    "Recall@K": round(record.get("recall_at_k", 0), 2),
                    "MRR": round(record.get("mrr", 0), 2),
                    "Citations": round(record.get("citation_correctness", 0), 2),
                    "Faithfulness": round(record.get("faithfulness_overlap", 0), 2),
                    "Latency": ms(record.get("latency_ms")),
                    "Error": record.get("error") or "",
                } for record in records],
                width="stretch", hide_index=True,
            )


render()
