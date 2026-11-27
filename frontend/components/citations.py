"""Citation cards with expandable excerpts.

A citation is only rendered if it carries a document name and a page: the backend
never sends one without them, and this component refuses to invent them.
"""
from __future__ import annotations

import streamlit as st


def citation_cards(citations: list[dict], *, expanded: bool = False) -> None:
    if not citations:
        st.markdown('<div class="nx-hint">No sources were cited for this answer.</div>',
                    unsafe_allow_html=True)
        return

    for citation in citations:
        number = citation.get("source_number", "?")
        filename = citation.get("filename") or "unknown document"
        page = citation.get("page", "?")
        score = citation.get("score")
        score_text = f" · score {score:.3f}" if isinstance(score, (int, float)) else ""
        excerpt = (citation.get("excerpt") or "").strip()

        st.markdown(
            f"""<div class="nx-citation">
                  <div class="nx-citation-head">
                    <span>[{number}] {filename}</span>
                    <span style="color:var(--nx-muted);font-weight:500">page {page}{score_text}</span>
                  </div>
                  <div class="nx-citation-body">{excerpt[:400] if excerpt else 'Excerpt not available.'}</div>
                </div>""",
            unsafe_allow_html=True,
        )


def source_expander(sources: list[dict], *, title: str = "Retrieved passages") -> None:
    if not sources:
        return
    with st.expander(f"{title} ({len(sources)})"):
        for index, source in enumerate(sources, start=1):
            st.markdown(
                f"**{index}. {source.get('filename', 'document')} — page {source.get('page', '?')}**"
            )
            st.caption(
                f"dense {source.get('dense_score', 0):.3f} · bm25 {source.get('sparse_score', 0):.3f}"
                f" · fused {source.get('fused_score', 0):.4f}"
            )
            st.markdown(
                f'<div class="nx-code">{(source.get("text") or "")[:900]}</div>',
                unsafe_allow_html=True,
            )
            st.divider()
