"""Structured RAG & LLM Trace Inspector + Guided Learning Follow-up Chips.

Keeps non-technical answers clean by isolating tokenization, chunking parameters,
embedding metadata, vector DB chunk IDs/scores, latency stages, and $0.00-safe
cost estimation into a collapsible expander or the dedicated Observability tab.
"""
from __future__ import annotations

import html
from typing import Any

import streamlit as st

from frontend.utils.formatters import ms


def _escape(value: Any) -> str:
    return html.escape(str(value if value is not None else ""))


def _render_trace_body(trace_metadata: dict[str, Any], *, key_prefix: str = "trace") -> None:
    if not trace_metadata:
        st.caption("No pipeline trace metadata recorded for this turn.")
        return

    trace_id = trace_metadata.get("trace_id") or "—"
    provider = trace_metadata.get("provider") or "local"
    model = trace_metadata.get("model") or trace_metadata.get("generation_mode") or "—"
    gen_mode = trace_metadata.get("generation_mode") or "—"
    prompt_ver = trace_metadata.get("prompt_version") or "—"

    latency = trace_metadata.get("latency") or {}
    total_ms = latency.get("total_ms", 0.0)
    retrieval_ms = latency.get("retrieval_ms", 0.0)
    generation_ms = latency.get("generation_ms", 0.0)

    cost = trace_metadata.get("cost") or {}
    cost_fmt = cost.get("formatted") or "$0.00"
    cost_tier = "Free / Local" if cost.get("is_free_or_local", True) else "Metered Est."
    cost_note = cost.get("note") or ""

    tok = trace_metadata.get("tokenization") or {}
    in_tok = int(tok.get("input_tokens", 0) or 0)
    out_tok = int(tok.get("output_tokens", 0) or 0)
    tot_tok = int(tok.get("total_tokens", in_tok + out_tok) or 0)

    chunking = trace_metadata.get("chunking") or {}
    emb = trace_metadata.get("embeddings") or {}
    retrieval = trace_metadata.get("retrieval") or {}
    chunks = retrieval.get("chunks") or []
    agent_steps = trace_metadata.get("agent_steps") or []

    # Compact summary pill strip
    pills = [
        ("Trace ID", trace_id),
        ("Total Latency", f"{ms(total_ms)} (Ret: {ms(retrieval_ms)} · Gen: {ms(generation_ms)})"),
        ("Estimated Cost", f"{cost_fmt} ({cost_tier})"),
        ("Provider / Model", f"{provider} · {model[:28]}"),
        ("Tokens", f"{in_tok} in / {out_tok} out ({tot_tok} total)"),
    ]
    pill_html = "".join(
        f'<span class="nx-trace-pill"><strong>{_escape(label)}:</strong> {_escape(val)}</span>'
        for label, val in pills
    )
    st.markdown(f'<div class="nx-trace-strip">{pill_html}</div>', unsafe_allow_html=True)

    tab_labels = ["Tokenization & Cost", "Chunking & Embeddings", f"Vector IDs & Chunks ({len(chunks)})"]
    if agent_steps:
        tab_labels.append(f"Agent Steps ({len(agent_steps)})")
    tabs = st.tabs(tab_labels)

    # --- Tab 1: Tokenization & Cost
    with tabs[0]:
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Input Tokens", f"{in_tok:,}")
        c2.metric("Output Tokens", f"{out_tok:,}")
        c3.metric("Total Tokens", f"{tot_tok:,}")
        c4.metric("Est. Cost", cost_fmt)

        tokens = tok.get("query_tokens") or []
        if tokens:
            st.markdown("**Query Token Breakdown**")
            chips = "".join(
                f'<span class="nx-token-chip">{_escape(t.get("text", ""))}'
                f'<span class="nx-token-id">[{_escape(t.get("id", 0))}]</span></span>'
                for t in tokens
            )
            st.markdown(f'<div class="nx-token-wrap">{chips}</div>', unsafe_allow_html=True)
            extra = " (showing first 48 pieces)" if tok.get("truncated") else ""
            st.caption(
                f"Query: {tok.get('word_count', 0)} word(s), {tok.get('token_count', 0)} segment(s), "
                f"{tok.get('char_count', 0)} char(s){extra} · "
                f"Usage source: {tok.get('tokenizer_mode', 'unknown')} · "
                f"Mode: {gen_mode} · Prompt: {prompt_ver}"
            )
        if cost_note:
            st.caption(f"Cost details: {cost_note}")

    # --- Tab 2: Chunking & Embeddings
    with tabs[1]:
        left, right = st.columns(2, gap="medium")
        with left:
            st.markdown("**Chunking & Retrieval Parameters**")
            st.dataframe(
                [
                    {"Parameter": "Chunk Size (words)", "Value": str(chunking.get("chunk_size", "—"))},
                    {"Parameter": "Chunk Overlap (words)", "Value": str(chunking.get("chunk_overlap", "—"))},
                    {"Parameter": "Retrieval Top-K", "Value": str(chunking.get("retrieval_top_k", "—"))},
                    {"Parameter": "Final Top-K", "Value": str(chunking.get("final_top_k", "—"))},
                    {"Parameter": "RRF Constant (k)", "Value": str(chunking.get("rrf_k", "—"))},
                    {"Parameter": "Min Cosine Floor", "Value": str(chunking.get("min_score", "—"))},
                    {"Parameter": "Reranker", "Value": str(chunking.get("reranker", "disabled"))},
                ],
                width="stretch",
                hide_index=True,
            )
        with right:
            st.markdown("**Embedding Model & Vector Space**")
            st.dataframe(
                [
                    {"Property": "Embedding Provider", "Value": str(emb.get("provider") or "—")},
                    {"Property": "Embedding Model", "Value": str(emb.get("model") or "—")},
                    {"Property": "Vector Dimension", "Value": f"{emb.get('dimension', 0)}-dim"},
                    {"Property": "Local Transformer", "Value": "Yes (Free / Local)" if emb.get("local_transformer") else "Fallback / Remote"},
                    {"Property": "Embedding Cost", "Value": str(emb.get("cost_formatted") or "$0.00")},
                    {"Property": "Index Fingerprint", "Value": str(emb.get("fingerprint") or "—")},
                ],
                width="stretch",
                hide_index=True,
            )

    # --- Tab 3: Vector IDs & Retrieved Context Chunks
    with tabs[2]:
        if not chunks:
            st.caption("No chunks passed the retrieval threshold for this turn.")
        else:
            st.dataframe(
                [
                    {
                        "Rank": c.get("rank"),
                        "Vector / Chunk ID": c.get("vector_id", c.get("chunk_id", "")),
                        "Document": c.get("filename", ""),
                        "Page": c.get("page", 0),
                        "Dense": c.get("dense_score", 0.0),
                        "BM25": c.get("sparse_score", 0.0),
                        "RRF": c.get("fused_score", 0.0),
                        "Rerank": c.get("rerank_score") if c.get("rerank_score") is not None else "—",
                    }
                    for c in chunks
                ],
                width="stretch",
                hide_index=True,
            )
            st.markdown("**Retrieved Context Passages**")
            for c in chunks:
                st.markdown(
                    f"**#{c.get('rank')} · `{c.get('vector_id', '')}`** — "
                    f"{c.get('filename', 'document')} (Page {c.get('page', 0)}, Chunk {c.get('chunk_index', 0)})"
                )
                st.caption(c.get("preview") or "—")

    # --- Optional Tab 4: Agent Steps
    if agent_steps and len(tabs) > 3:
        with tabs[3]:
            st.dataframe(
                [
                    {
                        "Step": s.get("step", ""),
                        "Type": s.get("type", ""),
                        "Tool / Action": s.get("tool") or ", ".join(s.get("tool_calls") or []) or "final",
                        "Latency": ms(s.get("latency_ms", 0)),
                        "Tokens": (
                            f"{s.get('input_tokens', 0)} in / {s.get('output_tokens', 0)} out"
                            if s.get("type") == "llm_call"
                            else "—"
                        ),
                        "Status": "ok" if s.get("ok", True) and s.get("type") != "llm_error" else "error",
                    }
                    for s in agent_steps
                ],
                width="stretch",
                hide_index=True,
            )


def render_trace_expander(
    trace_metadata: dict[str, Any] | None,
    *,
    expanded: bool = False,
    key_prefix: str = "trace",
) -> None:
    """Collapsible per-turn RAG & LLM trace panel beneath an assistant/agent response."""
    if not trace_metadata:
        return
    with st.expander("View RAG & LLM Trace", expanded=expanded):
        _render_trace_body(trace_metadata, key_prefix=key_prefix)


def render_trace_inspector(trace_metadata: dict[str, Any], *, key_prefix: str = "inspect") -> None:
    """Full expanded trace panel for the dedicated Pipeline Trace & Observability page."""
    _render_trace_body(trace_metadata, key_prefix=key_prefix)


def render_recommended_questions(
    questions: list[str] | None,
    *,
    key_prefix: str = "rec",
    state_key: str = "pending_question",
    heading: str = "Recommended Next Questions",
) -> None:
    """Render context-grounded follow-up learning questions as clickable buttons."""
    clean = [q.strip() for q in (questions or []) if isinstance(q, str) and q.strip()][:4]
    if not clean:
        return

    st.markdown(
        f'<div class="nx-rec-head">✦ {_escape(heading)}</div>'
        '<div class="nx-rec-sub">Grounded in your uploaded document — click any question to keep learning step-by-step.</div>',
        unsafe_allow_html=True,
    )
    cols_per_row = 2 if len(clean) >= 2 else 1
    for row_start in range(0, len(clean), cols_per_row):
        row_items = clean[row_start : row_start + cols_per_row]
        cols = st.columns(len(row_items), gap="small")
        for offset, (col, question_text) in enumerate(zip(cols, row_items, strict=False)):
            btn_idx = row_start + offset
            with col:
                if st.button(
                    f"→ {question_text}",
                    key=f"{key_prefix}_q_{btn_idx}",
                    width="stretch",
                ):
                    st.session_state[state_key] = question_text
                    st.rerun()
