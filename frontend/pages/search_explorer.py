"""Page 4 — Search Explorer: inspect semantic, BM25, hybrid and reranked retrieval."""
from __future__ import annotations

import streamlit as st

from frontend.components import art
from frontend.components.header import top_bar
from frontend.components.layout import panel, stat_line
from frontend.components.states import alert, empty, kv_table, page_header
from frontend.services import document_service, search_service
from frontend.utils.context import api, user
from frontend.utils.error_handler import show_error


def _sort_results(results: list[dict], sort_by: str) -> list[dict]:
    if sort_by == "By Page":
        return sorted(results, key=lambda x: (x.get("filename", ""), int(x.get("page") or 0)))
    if sort_by == "By Document":
        return sorted(results, key=lambda x: x.get("filename", ""))
    return results


def _result_list(results: list[dict], *, show_scores: bool = True, sort_by: str = "Most Relevant") -> None:
    ordered = _sort_results(results, sort_by)
    if not ordered:
        empty("No matching passages",
              "Either nothing matched your query, or the relevance floor filtered it out.",
              art_html=art.not_found_art())
        return
    st.markdown(f'<div class="nx-hint" style="margin-bottom:.55rem"><strong>{len(ordered)}</strong> result(s)</div>',
                unsafe_allow_html=True)
    for index, item in enumerate(ordered, start=1):
        badges: list[str] = []
        if show_scores:
            if item.get("dense_score") is not None:
                badges.append(f'<span class="nx-badge nx-badge--info">dense {item["dense_score"]:.3f}</span>')
            if item.get("sparse_score") is not None:
                badges.append(f'<span class="nx-badge nx-badge--cyan">bm25 {item["sparse_score"]:.3f}</span>')
            if item.get("fused_score") is not None:
                badges.append(f'<span class="nx-badge nx-badge--ok">fused {item["fused_score"]:.4f}</span>')
            if item.get("rerank_score") is not None:
                badges.append(f'<span class="nx-badge nx-badge--warn">rerank {item["rerank_score"]:.3f}</span>')
        elif item.get("score") is not None:
            badges.append(f'<span class="nx-badge nx-badge--info">{item.get("score_kind", "score")} {item["score"]:.3f}</span>')

        st.markdown(
            f"""<div class="nx-card nx-card--flat" style="margin-bottom:.55rem">
                  <div style="display:flex;justify-content:space-between;gap:.75rem;align-items:flex-start">
                    <div style="display:flex;gap:.65rem;align-items:flex-start;min-width:0">
                      <div class="nx-kpi-icon nx-kpi-icon--indigo" style="width:34px;height:34px;flex:0 0 34px">
                        {art.icon('file', 16, 1.9)}
                      </div>
                      <div style="min-width:0">
                        <div class="nx-entity-title">{index}. {item.get('filename', 'document')}</div>
                        <div class="nx-hint">Page {item.get('page', '?')} · chunk {item.get('chunk_index', '?')} · PDF</div>
                      </div>
                    </div>
                    <div class="nx-chip-row" style="justify-content:flex-end;margin:0">{''.join(badges)}</div>
                  </div>
                  <div style="font-size:.84rem;color:var(--nx-text-soft);margin-top:.55rem;line-height:1.58">
                    {(item.get('text') or item.get('preview') or '')[:460]}
                  </div>
                </div>""",
            unsafe_allow_html=True,
        )


def render() -> None:
    client, account = api(), user()
    top_bar(client, account)
    page_header("Search Explorer",
                "Compare Semantic, BM25 Keyword, Hybrid RRF and Reranked retrieval side by side.",
                icon_name="search")

    try:
        documents = document_service.list_documents(client, status="indexed").get("documents", [])
    except Exception as error:
        show_error(error, context="Documents")
        return

    if not documents:
        empty("No indexed documents",
              "Upload a PDF in Knowledge Base, then return here to inspect every retrieval stage.",
              art_html=art.not_found_art())
        return

    labels = {doc["id"]: doc["filename"] for doc in documents}

    pending = st.session_state.pop("_nx_pending_search", None)
    if pending:
        st.session_state["search_query"] = pending

    with panel("Search Query", key="searchform", subtitle="Runs the exact 4-stage pipeline used by AI Assistant",
               icon_name="search"):
        col_a, col_b, col_c, col_d = st.columns([2.4, 1.3, 0.75, 0.95], gap="small")
        def _trigger_search_enter() -> None:
            if (st.session_state.get("search_query") or "").strip():
                st.session_state["_nx_autorun_search"] = True

        with col_a:
            query = st.text_input("Query", placeholder="Search for anything in your documents…",
                                  key="search_query", label_visibility="collapsed",
                                  on_change=_trigger_search_enter)
        with col_b:
            scope = st.multiselect("Restrict to", list(labels), format_func=lambda i: labels[i],
                                   key="search_scope", label_visibility="collapsed",
                                   placeholder="All documents")
        with col_c:
            top_k = st.number_input("Top K", min_value=1, max_value=50, value=10, step=1,
                                    label_visibility="collapsed")
        with col_d:
            sort_by = st.selectbox("Sort", ["Most Relevant", "By Page", "By Document"],
                                   key="search_sort", label_visibility="collapsed")

        autorun = st.session_state.pop("_nx_autorun_search", False)
        run = st.button("Run retrieval", type="primary", key="run_search") or autorun

    if not run:
        alert("Dense vector search (FAISS cosine), sparse BM25 keyword matching, reciprocal rank "
              "fusion (RRF), and optional cross-encoder reranking. Run a query to inspect scores.", "info")
        return
    if not query.strip():
        alert("Enter a query first.", "warn")
        return

    with st.spinner("Retrieving passages…"):
        try:
            result = search_service.search(client, query, scope or None, int(top_k))
        except Exception as error:
            show_error(error, context="Search failed")
            return

    st.markdown('<div class="nx-spacer"></div>', unsafe_allow_html=True)
    with panel("Pipeline Configuration", key="searchconfig",
               subtitle="Live parameters returned by the backend retriever", icon_name="settings"):
        config = result.get("config", {})
        stat_line([
            ("Chunks in scope", f"{result.get('chunks_in_scope', 0):,}"),
            ("Fusion", f"{result.get('fusion', {}).get('method', '—')} (k={result.get('fusion', {}).get('k')})"),
            ("Retrieval top-K", str(config.get("retrieval_top_k", "—"))),
            ("Final top-K", str(config.get("final_top_k", "—"))),
            ("Reranker", "on" if config.get("reranker_enabled") else "off"),
        ])
        kv_table([("Embedding model", str(config.get("embedding", "—")))])

    st.markdown('<div class="nx-spacer"></div>', unsafe_allow_html=True)
    with panel("Retrieval Results", key="searchresults", subtitle=f"Results for “{query}”", icon_name="layers"):
        tabs = st.tabs(["Hybrid Search (RRF)", "Semantic Search", "Keyword (BM25)", "Reranked"])
        with tabs[0]:
            _result_list(result.get("hybrid", []), sort_by=sort_by)
        with tabs[1]:
            st.caption("Dense retrieval: cosine similarity over normalised embeddings.")
            _result_list(result.get("semantic", []), show_scores=False, sort_by=sort_by)
        with tabs[2]:
            st.caption("Sparse retrieval: BM25 lexical scoring over the same chunks.")
            _result_list(result.get("keyword", []), show_scores=False, sort_by=sort_by)
        with tabs[3]:
            if not result.get("reranked"):
                alert("The reranker is disabled. Enable ENABLE_RERANKER in Settings → RAG to inspect "
                      "reranked passages.", "info")
            else:
                _result_list(result.get("reranked", []), sort_by=sort_by)


render()
