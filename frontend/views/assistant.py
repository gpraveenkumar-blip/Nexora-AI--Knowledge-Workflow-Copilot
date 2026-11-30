"""Page 2 — AI Assistant.

Clean User View first: quick PDF upload, prominent grounded answers, citations,
and clickable Recommended Next Questions grounded in the uploaded document.
All technical RAG & LLM internals (tokenization, chunking, vector IDs, relevance
scores, latency stages, and $0.00-safe cost estimation) are cleanly isolated
inside a collapsible ``View RAG & LLM Trace`` expander beneath each answer.
"""
from __future__ import annotations

import streamlit as st

from frontend.components import art
from frontend.components.approval_gate import inline_response_approval, needs_human_approval
from frontend.components.chat_message import copy_block, render_message
from frontend.components.header import top_bar
from frontend.components.layout import panel
from frontend.components.states import alert, page_header, section
from frontend.components.trace_panel import render_recommended_questions, render_trace_expander
from frontend.components.voice_ui import render_voice_assistant
from frontend.services import chat_service, document_service
from frontend.utils.context import api, user
from frontend.utils.error_handler import show_error
from frontend.utils.formatters import ms
from frontend.utils.session import ensure_session

SUGGESTIONS = [
    ("Summarise this document", "Summarise the attached documents in five bullet points."),
    ("Find policy details", "What does the handbook say about annual leave?"),
    ("Create an action list", "List the obligations in the vendor agreement as action items."),
]


def _sidebar_controls(client):
    with st.sidebar:
        st.markdown('<div class="nx-nav-label">Quick PDF Upload</div>', unsafe_allow_html=True)
        uploaded = st.file_uploader(
            "Upload PDF",
            type=["pdf"],
            accept_multiple_files=False,
            key="assistant_quick_upload",
            label_visibility="collapsed",
            help="Upload a PDF directly from chat and start asking questions immediately.",
        )
        if uploaded is not None:
            if st.button("Index PDF", key="assistant_quick_index", type="primary", width="stretch"):
                with st.spinner(f"Indexing {uploaded.name}…"):
                    try:
                        document_service.upload(client, [(uploaded.name, uploaded.getvalue())])
                        st.success(f"Indexed {uploaded.name}")
                        st.rerun()
                    except Exception as error:
                        show_error(error, context="Quick PDF upload")

        st.markdown('<div class="nx-nav-label">Conversation</div>', unsafe_allow_html=True)
        conversations = []
        try:
            conversations = chat_service.conversations(client).get("conversations", [])
        except Exception as error:
            show_error(error, context="Conversations")

        options = {f"{item['title'][:34]} · {item.get('message_count', 0)}": item["id"]
                   for item in conversations}
        labels = ["+ New conversation"] + list(options)
        current = st.selectbox("History", labels, key="conversation_picker",
                               label_visibility="collapsed")
        selected_id = options.get(current)

        if st.button("Start new", width="stretch", key="new_conversation"):
            st.session_state.conversation_id = None
            st.session_state.chat_messages = []
            st.rerun()

        if selected_id and st.session_state.get("conversation_id") != selected_id:
            st.session_state.conversation_id = selected_id
            st.session_state.chat_messages = []

        if selected_id:
            base_title = current.split(" · ")[0]
            if st.session_state.get("_last_rename_conv_id") != selected_id:
                st.session_state["_last_rename_conv_id"] = selected_id
                st.session_state["rename_title"] = base_title
            new_title = st.text_input("Rename", key="rename_title")
            col_a, col_b = st.columns(2)
            with col_a:
                if st.button("Rename", width="stretch", key="do_rename"):
                    try:
                        chat_service.rename(client, selected_id, new_title)
                        st.rerun()
                    except Exception as error:
                        show_error(error, context="Rename")
            with col_b:
                if st.button("Delete", width="stretch", key="do_delete"):
                    try:
                        chat_service.delete(client, selected_id)
                        st.session_state.conversation_id = None
                        st.session_state.chat_messages = []
                        st.rerun()
                    except Exception as error:
                        show_error(error, context="Delete")

        st.markdown('<div class="nx-nav-label">Scope</div>', unsafe_allow_html=True)
        try:
            documents = document_service.list_documents(client, status="indexed").get("documents", [])
        except Exception:
            documents = []
        labels_by_id = {doc["id"]: doc["filename"] for doc in documents}
        chosen = st.multiselect("Restrict to documents", options=list(labels_by_id),
                                format_func=lambda doc_id: labels_by_id[doc_id],
                                help="Leave empty to search the whole knowledge base.")
        top_k = st.slider("Passages to retrieve", 2, 12, 4)
        active = selected_id or st.session_state.get("conversation_id")
        return chosen, active, top_k


def _load_history(client, conversation_id: str | None) -> None:
    if not conversation_id or st.session_state.chat_messages:
        return
    try:
        payload = chat_service.conversation(client, conversation_id)
        st.session_state.chat_messages = payload.get("messages", [])
    except Exception as error:
        show_error(error, context="Conversation history")


def _welcome(*, is_admin: bool = False) -> None:
    """Centered futuristic AI mascot welcome matching the visual reference."""
    tail = (
        "and keeps technical RAG trace details neatly tucked away until you want them."
        if is_admin
        else "so you can explore your knowledge base with confidence."
    )
    st.markdown(
        f"""<div class="nx-chat-welcome">
              <div class="nx-chat-mascot">{art.assistant_avatar()}</div>
              <div class="nx-chat-greeting">Hello! How can I help you today?</div>
              <div class="nx-empty-body">Upload a PDF and ask anything. Every answer cites the
                exact file and page, recommends your next learning questions, {tail}</div>
            </div>""",
        unsafe_allow_html=True,
    )
    _, mid, _ = st.columns([0.4, 3.6, 0.4])
    with mid:
        columns = st.columns(len(SUGGESTIONS), gap="small")
        for column, (label, prompt) in zip(columns, SUGGESTIONS, strict=False):
            with column:
                if st.button(f"✦ {label}", key=f"suggest_{label}", width="stretch"):
                    st.session_state["pending_question"] = prompt
                    st.rerun()


def _stream_answer(client, question: str, conversation_id, document_ids, top_k) -> None:
    st.session_state.chat_messages.append({"role": "user", "content": question})
    render_message({"role": "user", "content": question})

    placeholder = st.empty()
    collected = ""
    final: dict = {}
    sources: list[dict] = []

    try:
        stream = chat_service.stream(
            client, question, conversation_id,
            document_ids[0] if len(document_ids) == 1 else None,
            top_k=top_k,
        )
        for event, payload in stream:
            if event == "sources":
                sources = payload.get("sources", [])
            elif event == "token":
                collected += payload.get("text", "")
                placeholder.markdown(collected + "▌")
            elif event == "refusal":
                final = payload
                collected = payload.get("answer", collected)
                placeholder.markdown(collected)
            elif event == "done":
                final = {**final, **payload}
            elif event == "error":
                placeholder.empty()
                alert(payload.get("message", "The stream failed."), "err")
                return
            elif event == "saved":
                st.session_state.conversation_id = payload.get("conversation_id")
        placeholder.markdown(final.get("answer") or collected or "_No answer text was returned._")
    except Exception as error:
        placeholder.empty()
        show_error(error, context="Streaming failed")
        return

    st.session_state.chat_messages.append({
        "role": "assistant",
        "content": final.get("answer", collected),
        "citations": final.get("citations", []),
        "sources": sources,
        "provider": final.get("provider", ""),
        "model": final.get("model", ""),
        "input_tokens": (final.get("usage") or {}).get("input_tokens", 0),
        "output_tokens": (final.get("usage") or {}).get("output_tokens", 0),
        "cost_usd": (final.get("usage") or {}).get("cost_usd", 0),
        "latency_ms": final.get("latency_ms", 0),
        "chunk_count": final.get("chunks_retrieved", 0),
        "generation_mode": final.get("generation_mode", ""),
        "refused": bool(final.get("refused", False)),
        "recommended_questions": final.get("recommended_questions", []),
        "trace_metadata": final.get("trace_metadata", {}),
    })
    st.rerun()


def render() -> None:
    ensure_session()
    client, account = api(), user()
    top_bar(client, account)
    is_admin = account.get("role") == "admin"
    page_header(
        "AI Assistant",
        (
            "Ask your documents. Grounded answers, guided next questions, and on-demand RAG traces."
            if is_admin
            else "Ask your documents. Grounded answers with page-level citations and guided next questions."
        ),
        icon_name="chat",
    )

    document_ids, conversation_id, top_k = _sidebar_controls(client)
    _load_history(client, conversation_id)
    dev_mode = is_admin and bool(st.session_state.get("developer_mode", False))

    if not document_ids:
        alert("Searching the entire knowledge base. Pick specific documents in the sidebar to narrow scope.",
              "info")
    else:
        alert(f"Scoped to {len(document_ids)} selected document(s) · retrieving top {top_k} passages.", "ok")

    last_assistant_idx = next(
        (idx for idx in range(len(st.session_state.chat_messages) - 1, -1, -1)
         if st.session_state.chat_messages[idx].get("role") == "assistant"),
        None,
    )

    if not st.session_state.chat_messages:
        with panel("New conversation", key="chatwelcome", subtitle="Grounded, cited answers",
                   icon_name="sparkles"):
            _welcome(is_admin=is_admin)
    else:
        with panel("Conversation", key="chatbody",
                   subtitle=f"{len(st.session_state.chat_messages)} message(s) · "
                            f"{'Developer Trace View' if dev_mode else 'Clean User View'}",
                   icon_name="chat"):
            for idx, message in enumerate(st.session_state.chat_messages):
                render_message(message, show_technical_meta=dev_mode)
                if message.get("role") == "assistant":
                    # Guided learning: clickable recommended next questions below the latest answer
                    if idx == last_assistant_idx and message.get("recommended_questions"):
                        render_recommended_questions(
                            message.get("recommended_questions"),
                            key_prefix=f"chat_rec_{idx}",
                            state_key="pending_question",
                        )
                    # Technical trace cleanly isolated in collapsible expander
                    if is_admin and message.get("trace_metadata"):
                        render_trace_expander(
                            message.get("trace_metadata"),
                            expanded=dev_mode and (idx == last_assistant_idx),
                            key_prefix=f"chat_trace_{idx}",
                        )

    latest_reply = ""
    latest_reply_id = ""
    for m in reversed(st.session_state.get("chat_messages") or []):
        if m.get("role") == "assistant" and m.get("content"):
            latest_reply = m["content"]
            latest_reply_id = str(m.get("id") or len(latest_reply))
            break

    # Speak a question and the answer comes back in text and voice: the component
    # returns a transcript the moment the browser finishes recognising it, so the
    # question is asked automatically — no second click.
    voiced_question = render_voice_assistant(
        client,
        key="assistant_voice",
        last_response_text=latest_reply,
        speak_id=latest_reply_id,
    )
    question = st.chat_input("Ask anything about your documents…")
    pending = st.session_state.pop("pending_question", None)
    question = question or voiced_question or pending

    if question:
        _stream_answer(client, question, conversation_id, document_ids, top_k)

    if st.session_state.chat_messages:
        last_assistant = (
            st.session_state.chat_messages[last_assistant_idx]
            if last_assistant_idx is not None else None
        )
        last_user = next(
            (m for m in reversed(st.session_state.chat_messages) if m.get("role") == "user"),
            None,
        )
        if last_assistant:
            turn_key = f"chat_{conversation_id or 'unsaved'}_{last_assistant.get('id') or last_assistant_idx}"
            force_open = st.session_state.get("_nx_force_chat_approval") == turn_key
            inline_response_approval(
                client,
                source_key=turn_key,
                prompt_text=(last_user or {}).get("content", ""),
                response_text=last_assistant.get("content", ""),
                document_ids=document_ids or None,
                title_hint=((last_user or {}).get("content") or "Assistant action plan")[:70],
                refused=bool(last_assistant.get("refused")),
                always_show_trigger=force_open,
            )

            section("Answer tools")
            req_auto, _ = needs_human_approval(
                (last_user or {}).get("content", ""),
                last_assistant.get("content", ""),
                refused=bool(last_assistant.get("refused")),
            )
            already_linked = turn_key in (st.session_state.get("_nx_inline_approvals") or {})
            show_escalate = (not req_auto) and (not already_linked) and (not force_open) and (not last_assistant.get("refused"))
            col_a, col_b, col_c = st.columns([1, 1, 1.1] if show_escalate else [1, 1, 0.01])
            with col_a:
                copy_block(last_assistant.get("content", ""), key="copy_answer")
            with col_c:
                if show_escalate and st.button("Request Human Approval", key="chat_req_approval", width="stretch"):
                    st.session_state["_nx_force_chat_approval"] = turn_key
                    st.rerun()
            with col_b:
                if st.button("Regenerate", key="regenerate"):
                    last_user = next(
                        (m for m in reversed(st.session_state.chat_messages)
                         if m.get("role") == "user"), None)
                    if last_user:
                        with st.spinner("Regenerating…"):
                            try:
                                fresh = chat_service.ask(
                                    client, last_user["content"], conversation_id,
                                    document_ids or None, top_k=top_k)
                            except Exception as error:
                                show_error(error, context="Regenerate")
                                return
                        last_assistant.update({
                            "content": fresh.get("answer", ""),
                            "citations": fresh.get("citations", []),
                            "sources": fresh.get("sources", []),
                            "provider": fresh.get("provider", ""),
                            "model": fresh.get("model", ""),
                            "input_tokens": (fresh.get("usage") or {}).get("input_tokens", 0),
                            "output_tokens": (fresh.get("usage") or {}).get("output_tokens", 0),
                            "cost_usd": (fresh.get("usage") or {}).get("cost_usd", 0),
                            "latency_ms": fresh.get("latency_ms", 0),
                            "chunk_count": fresh.get("chunks_retrieved", 0),
                            "generation_mode": fresh.get("generation_mode", ""),
                            "refused": bool(fresh.get("refused", False)),
                            "recommended_questions": fresh.get("recommended_questions", []),
                            "trace_metadata": fresh.get("trace_metadata", {}),
                        })
                        st.rerun()
                if dev_mode:
                    st.caption(f"Last answer: {ms(last_assistant.get('latency_ms'))} · "
                               f"{last_assistant.get('chunk_count', 0)} chunk(s)")


render()
