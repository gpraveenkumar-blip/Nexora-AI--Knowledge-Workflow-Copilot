"""The document table and visual file cards: real columns, real statuses."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from frontend.components import art
from frontend.components.status_badges import status_badge
from frontend.utils.formatters import bytes_human, timestamp


def documents_frame(documents: list[dict]) -> pd.DataFrame:
    return pd.DataFrame([
        {
            "Document": document.get("filename", "—"),
            "Status": document.get("status", "—"),
            "Pages": document.get("page_count", 0),
            "Chunks": document.get("chunk_count", 0),
            "Size": bytes_human(document.get("size_bytes", 0)),
            "Uploaded": timestamp(document.get("created_at")),
            "ID": document.get("id", ""),
        }
        for document in documents
    ])


def render_document_table(documents: list[dict]) -> None:
    if not documents:
        return
    frame = documents_frame(documents)
    st.dataframe(
        frame.drop(columns=["ID"]),
        width="stretch",
        hide_index=True,
        column_config={
            "Pages": st.column_config.NumberColumn(width="small"),
            "Chunks": st.column_config.NumberColumn(width="small"),
        },
    )


def render_status_list(documents: list[dict], *, selected_id: str | None = None) -> None:
    """Reference-style visual file cards with PDF icon badge, metadata, and status pill."""
    for document in documents:
        status = (document.get("status") or "").lower()
        tone = "rose" if status == "failed" else ("amber" if status == "needs_reindex" else "indigo")
        selected_cls = " nx-entity-card--selected" if selected_id and document.get("id") == selected_id else ""
        st.markdown(
            f"""<div class="nx-entity-card{selected_cls}">
                  <div class="nx-entity-left">
                    <div class="nx-kpi-icon nx-kpi-icon--{tone}">{art.icon('file', 19, 1.9)}</div>
                    <div style="min-width:0">
                      <div class="nx-entity-title">{document.get('filename', '—')}</div>
                      <div class="nx-entity-sub">
                        {document.get('page_count', 0)} pages · {document.get('chunk_count', 0)} chunks ·
                        {bytes_human(document.get('size_bytes', 0))} · Updated {timestamp(document.get('created_at'))}
                      </div>
                    </div>
                  </div>
                  <div>{status_badge(document.get('status', ''))}</div>
                </div>""",
            unsafe_allow_html=True,
        )
