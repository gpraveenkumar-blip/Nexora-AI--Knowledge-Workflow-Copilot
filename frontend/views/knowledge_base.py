"""Page 3 — Knowledge Base: filter, upload, live document preview, re-index, delete."""
from __future__ import annotations

import streamlit as st

from frontend.components.document_table import render_document_table, render_status_list
from frontend.components.header import top_bar
from frontend.components.layout import kpi_row, panel
from frontend.components.states import alert, empty, kv_table, page_header
from frontend.components.status_badges import status_badge
from frontend.services import document_service
from frontend.utils.context import api, user
from frontend.utils.error_handler import show_error
from frontend.utils.formatters import bytes_human, human_int, timestamp
from frontend.utils.session import ensure_session


def _upload_panel(client) -> None:
    with panel("Add Document", key="kbupload", subtitle="Upload PDFs · indexed automatically",
               icon_name="upload"):
        files = st.file_uploader(
            "Drop one or more PDF files",
            type=["pdf"], accept_multiple_files=True,
            help="Text PDFs are indexed immediately. Scanned PDFs require OCR on the server.",
            label_visibility="collapsed",
        )
        if files and st.button(f"Upload & Index {len(files)} file(s)", type="primary",
                               key="do_upload", width="stretch"):
            payload = [(item.name, item.getvalue(), "application/pdf") for item in files]
            progress = st.progress(0.0, text="Uploading and indexing…")
            try:
                result = client.upload("/documents/upload", payload)
            except Exception as error:
                progress.empty()
                show_error(error, context="Upload failed")
                return
            progress.progress(1.0, text="Done")
            created = result.get("documents", [])
            failed = result.get("failed", [])
            if created:
                st.success(f"Indexed {len(created)} document(s).")
            for failure in failed:
                st.error(f"{failure['filename']}: {failure['error']}")
            st.rerun()


def _document_preview_and_actions(client, documents: list[dict]) -> None:
    if not documents:
        return
    with panel("Document Preview & Actions", key="kbactions",
               subtitle="Live metadata, page breakdown, re-index or delete",
               icon_name="file"):
        labels = {f"{doc['filename']} · {doc['status']}": doc for doc in documents}
        chosen_label = st.selectbox("Select a document", list(labels), key="kb_select",
                                    label_visibility="collapsed")
        document = labels[chosen_label]
        st.session_state["_kb_selected_id"] = document["id"]

        try:
            detail = document_service.detail(client, document["id"])
        except Exception as error:
            show_error(error, context="Document detail")
            detail = document

        st.markdown(
            f'<div style="display:flex;justify-content:space-between;align-items:center;'
            f'margin:0.25rem 0 0.55rem 0">'
            f'<strong style="color:var(--nx-text);font-size:0.92rem">{detail.get("filename", "—")}</strong>'
            f'{status_badge(detail.get("status", ""))}</div>',
            unsafe_allow_html=True,
        )
        kv_table([
            ("Pages", str(detail.get("page_count", 0))),
            ("Indexed chunks", str(detail.get("chunk_count", 0))),
            ("File size", bytes_human(detail.get("size_bytes", 0))),
            ("Uploaded", timestamp(detail.get("created_at"))),
            ("Scanned pages", ", ".join(map(str, detail.get("scanned_pages", []))) or "none"),
            ("Embedding", (detail.get("embedding_fingerprint") or "—")[:32]),
        ])

        if detail.get("error"):
            alert(f"Processing error: {detail['error']}", "err")

        pages = detail.get("pages") or []
        if pages:
            with st.expander(f"Page breakdown ({len(pages)} pages)"):
                st.dataframe(pages, width="stretch", hide_index=True)

        st.markdown('<div class="nx-spacer"></div>', unsafe_allow_html=True)
        col_a, col_b = st.columns(2, gap="small")
        with col_a:
            if st.button("Re-index", width="stretch", key="kb_reindex"):
                with st.spinner("Re-extracting, re-chunking and re-embedding…"):
                    try:
                        document_service.reindex(client, document["id"])
                        st.success("Re-indexed.")
                        st.rerun()
                    except Exception as error:
                        show_error(error, context="Re-index failed")
        with col_b:
            if st.button("Delete", key="kb_delete", width="stretch"):
                try:
                    document_service.delete(client, document["id"])
                    st.success("Deleted.")
                    st.rerun()
                except Exception as error:
                    show_error(error, context="Delete failed")


def render() -> None:
    ensure_session()
    client, account = api(), user()
    top_bar(client, account)
    page_header("Knowledge Base", "Manage your PDFs, inspect indexing status and preview pages.",
                icon_name="book")

    try:
        listing = document_service.list_documents(client, limit=200)
    except Exception as error:
        show_error(error, context="Could not load documents")
        return

    documents = listing.get("documents", [])
    indexed = [doc for doc in documents if doc.get("status") == "indexed"]
    failed = [doc for doc in documents if doc.get("status") == "failed"]
    chunks = sum(doc.get("chunk_count", 0) for doc in documents)

    kpi_row([
        {"label": "Documents", "value": human_int(len(documents)), "icon": "database",
         "tone": "indigo", "note": "in workspace"},
        {"label": "Indexed", "value": human_int(len(indexed)), "icon": "check-circle",
         "tone": "green", "note": "ready for RAG"},
        {"label": "Indexed chunks", "value": human_int(chunks), "icon": "layers",
         "tone": "violet", "note": "searchable passages"},
        {"label": "Failed", "value": human_int(len(failed)), "icon": "alert",
         "tone": "rose" if failed else "cyan",
         "note": "review below" if failed else "all healthy"},
    ])

    try:
        stale = document_service.needs_reindex(client).get("documents", [])
    except Exception:
        stale = []
    if stale:
        alert(f"{len(stale)} document(s) were embedded with a different model and should be "
              "re-indexed before you rely on their citations.", "warn")

    left, right = st.columns([1.65, 1.05], gap="medium")

    with left:
        with panel("Documents", key="kbtable",
                   subtitle=f"{len(documents)} file(s) · newest first",
                   icon_name="file"):
            if not documents:
                empty("No documents yet",
                      "Upload a PDF on the right. Text is extracted per page, chunked, "
                      "embedded and indexed — then it becomes searchable.")
            else:
                pending_q = st.session_state.pop("_nx_pending_search", None)
                st.session_state.pop("_nx_autorun_search", None)
                if pending_q:
                    st.session_state["kb_filter_text"] = pending_q
                f_col1, f_col2, f_col3 = st.columns([2.2, 1.1, 1.0], gap="small")
                with f_col1:
                    search_term = st.text_input(
                        "Search documents", placeholder="Filter by filename…",
                        key="kb_filter_text", label_visibility="collapsed",
                    )
                with f_col2:
                    status_filter = st.selectbox(
                        "Status", ["All statuses", "indexed", "processing", "failed", "needs_reindex"],
                        key="kb_filter_status", label_visibility="collapsed",
                    )
                with f_col3:
                    view_mode = st.selectbox(
                        "View", ["Cards", "Table"], key="kb_view_mode",
                        label_visibility="collapsed",
                    )

                filtered = documents
                if search_term.strip():
                    q = search_term.strip().lower()
                    filtered = [d for d in filtered if q in (d.get("filename") or "").lower()]
                if status_filter != "All statuses":
                    filtered = [d for d in filtered if d.get("status") == status_filter]

                if not filtered:
                    empty("No matching documents", "Try clearing your filename or status filter.")
                elif view_mode == "Table":
                    render_document_table(filtered)
                else:
                    render_status_list(filtered, selected_id=st.session_state.get("_kb_selected_id"))

        if failed:
            st.markdown('<div class="nx-spacer"></div>', unsafe_allow_html=True)
            with panel("Processing Failures", key="kbfail",
                       subtitle="Exact errors reported by the ingestion service",
                       icon_name="alert"):
                for document in failed:
                    st.markdown(
                        f"""<div class="nx-card nx-card--flat"
                              style="border-left:3px solid var(--nx-rose);margin-bottom:.45rem">
                              <div style="display:flex;justify-content:space-between;gap:.6rem">
                                <strong style="color:var(--nx-text)">{document['filename']}</strong>
                                {status_badge('failed')}
                              </div>
                              <div class="nx-hint">{document.get('error') or 'No error recorded.'}</div>
                              <div class="nx-hint">Uploaded {timestamp(document.get('created_at'))}</div>
                            </div>""",
                        unsafe_allow_html=True,
                    )

    with right:
        _upload_panel(client)
        st.markdown('<div class="nx-spacer"></div>', unsafe_allow_html=True)
        _document_preview_and_actions(client, documents)


render()
