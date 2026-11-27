"""Page 13 — Help & Documentation: interactive capabilities showcase + live architecture docs."""
from __future__ import annotations

import streamlit as st

from frontend.components import art
from frontend.components.header import top_bar
from frontend.components.layout import panel
from frontend.components.states import alert, page_header
from frontend.config import API_BASE_URL
from frontend.utils.context import api, user

CAPABILITIES = [
    ("AI Assistant", "Grounded chat with page-level citations", "brain", "pages/assistant.py"),
    ("Knowledge Base", "PDF ingestion, chunking & FAISS indexing", "book", "pages/knowledge_base.py"),
    ("AI Agents", "Tool-calling agents with permission traces", "zap", "pages/agents.py"),
    ("Workflows", "Human-approved multi-step automation", "workflow", "pages/workflows.py"),
    ("Secure & Private", "JWT auth, ownership & encrypted keys", "lock", "pages/settings.py"),
    ("Evaluations", "Measured Recall@K, MRR & refusal gates", "chart", "pages/evaluations.py"),
    ("Observability", "Live token, latency & cost telemetry", "eye", "pages/observability.py"),
    ("Settings", "9 external LLM providers & RAG tuning", "settings", "pages/settings.py"),
]

OVERVIEW = """
**NEXORA AI** is a knowledge and workflow copilot. You upload PDFs, ask questions, and get
answers grounded in those documents with page-level citations. Agents can use tools; multi-step
plans pause for human approval before anything executes.

It is built as three layers:

* **Backend** — FastAPI, SQLAlchemy, a provider-agnostic LLM layer, hybrid retrieval over FAISS
  and BM25, a tool registry with a permission policy, and a versioned approval workflow.
* **Frontend** — this Streamlit app. It is a pure client: it holds a JWT and never sees a
  provider key.
* **Data** — SQLite for local work, PostgreSQL for a deployment, plus a FAISS index and an
  embedding cache on disk.
"""

GETTING_STARTED = """
1. Start the backend: `uvicorn app.main:app --reload --port 8000`
2. Start this UI: `streamlit run frontend/app.py`
3. Create an account on the sign-in screen (the first account becomes the admin).
4. Open **Settings → LLM configuration**, paste a provider key and press **Test connection**.
5. Generate the sample PDFs: `python scripts/make_sample_pdf.py`, then upload them in
   **Knowledge Base**.
6. Ask a question in **AI Assistant**. The answer cites the file and page it came from.
7. Try **Workflows**: draft a plan, then approve it in **Approvals**.
8. Run **Evaluations** to measure retrieval and citation quality on the labelled dataset.
"""

RAG_EXPLAINED = """
The pipeline is deliberately auditable:

1. **Extract** — each PDF page is read separately, so a chunk always knows its page.
2. **Clean** — unicode normalised, hyphenation repaired, whitespace collapsed.
3. **Chunk** — ~220 words with 40 words of overlap. A chunk never crosses a page boundary.
4. **Embed** — one encoder for documents *and* queries (a mismatch silently ruins recall).
5. **Index** — FAISS `IndexFlatIP` over normalised vectors, so inner product equals cosine.
6. **Retrieve** — BM25 and dense search run independently.
7. **Fuse** — reciprocal rank fusion, which uses position rather than raw score.
8. **Rerank** — optional cross-encoder, or a labelled lexical fallback when it is not installed.
9. **Answer** — the model sees numbered evidence blocks and is told to cite them by number.
10. **Verify** — every `[n]` marker is checked against the evidence that was actually sent.
"""

AGENTS_EXPLAINED = """
An agent is a bounded state machine:

```
agent ──(tool calls?)──▶ tools ──▶ agent ──(no tool calls)──▶ answer
```

* The model chooses tools from a registry. It cannot call anything that is not registered.
* Arguments are validated against a JSON schema before the function runs.
* Each tool declares permissions and a risk level. `high` risk tools require an approved
  workflow; `low` and `medium` tools run with the caller's own permissions.
* Arithmetic goes through an AST walker — `eval` is never called on model output.
* Iteration and retry limits are enforced in the loop, so a model that keeps calling tools
  cannot spin forever.
* Every step is recorded, and the trace is what the AI Agents page shows you.
"""

WORKFLOWS_EXPLAINED = """
The workflow is the human-in-the-loop approval mechanism:

1. An agent proposes a draft: a summary, a rationale and a list of actions.
2. The draft is **stored** and the workflow parks at `awaiting_approval`.
3. A human approves, rejects, or asks for changes.
4. Execution requires `approved_version == current_version`. If the draft is revised after
   approval, that equality breaks and a new approval is required.
5. Each executed action writes a checkpoint before it runs, so a failure is recoverable.
6. Every approval records who decided, when, and why.
"""

TROUBLESHOOTING = [
    ("“No API key is configured”",
     "Add a key in Settings → LLM configuration, or set LLM_API_KEY in .env and restart the "
     "backend. Nothing is generated until then — the app refuses rather than inventing an answer."),
    ("“The provided documents do not contain enough information”",
     "No retrieved passage passed the relevance floor. Either the answer is not in your documents, "
     "or the question is too far from the wording used in them. Inspect retrieval in Search "
     "Explorer."),
    ("Upload fails with “no extractable text”",
     "The PDF is a scan. Install the OCR extra (pymupdf, pytesseract, pillow) or upload a text PDF."),
    ("Answers cite the wrong page",
     "Re-index the document: chunking settings may have changed since it was indexed. Knowledge "
     "Base flags documents that need it."),
    ("Provider returns 401",
     "The key is wrong or revoked. Use Test connection in Settings to see the provider's own "
     "message."),
    ("Provider returns 429",
     "Rate limit. Wait, switch model, or use another provider — the registry has nine."),
    ("Embeddings look weak",
     "You are on the deterministic hashing fallback. Install sentence-transformers (plus torch) "
     "and set EMBEDDING_PROVIDER=sentence_transformers, then re-index."),
]


def _capabilities_showcase(*, is_admin: bool = True) -> None:
    """Reference-matched dark neon brand showcase for NEXORA AI capabilities."""
    if is_admin:
        visible = list(CAPABILITIES)
    else:
        visible = [
            ("AI Assistant", "Grounded chat with page-level citations", "brain", "pages/assistant.py"),
            ("Knowledge Base", "PDF upload, indexing & document previews", "book", "pages/knowledge_base.py"),
            ("AI Agents", "Specialized document & planning agents", "zap", "pages/agents.py"),
            ("Workflows", "Human-approved multi-step automation", "workflow", "pages/workflows.py"),
            ("Approvals", "Review and approve plans before execution", "shield", "pages/approvals.py"),
            ("Account & Profile", "Display name, password & light/dark theme", "users", "pages/settings.py"),
        ]
    cols_count = 4 if len(visible) >= 8 else 3
    tiles_html = []
    for title, sub, icon_name, _ in visible:
        tiles_html.append(
            f"""<div class="nx-feature-tile">
                  <div class="nx-feature-tile-icon">{art.icon(icon_name, 20, 1.9)}</div>
                  <div class="nx-feature-tile-title">{title}</div>
                  <div class="nx-feature-tile-sub">{sub}</div>
                </div>"""
        )
    grid_rows = (
        f'<div style="display:grid;grid-template-columns:repeat({cols_count},minmax(0,1fr));gap:.75rem;margin-top:1rem">'
        + "".join(tiles_html)
        + "</div>"
    )
    st.markdown(
        f"""<div class="nx-feature-grid-dark">
              <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:.8rem">
                <div style="display:flex;align-items:center;gap:.75rem">
                  <div class="nx-brand-mark" style="width:46px;height:46px;flex:0 0 46px">{art.logo(46)}</div>
                  <div>
                    <div class="nx-brand-name" style="font-size:1.3rem">NEXORA <em>AI</em></div>
                    <div style="color:rgba(210,222,255,.72);font-size:.82rem">Smarter. Faster. Together.</div>
                  </div>
                </div>
                <span class="nx-badge nx-badge--cyan">13 Live Modules · FastAPI + RAG + LangGraph</span>
              </div>
              {grid_rows}
            </div>""",
        unsafe_allow_html=True,
    )


def render() -> None:
    client, account = api(), user()
    top_bar(client, account)
    page_header("Help & Documentation", "Explore NEXORA AI capabilities, architecture and API reference.",
                icon_name="book")

    _capabilities_showcase(is_admin=((account or {}).get("role") == "admin"))

    tabs = st.tabs(["Overview", "Getting started", "Architecture", "RAG", "Agents",
                    "Workflows", "API", "Troubleshooting"])

    with tabs[0]:
        with panel("Project overview", key="helpoverview", icon_name="book"):
            st.markdown(OVERVIEW)
    with tabs[1]:
        with panel("Getting started", key="helpstart", icon_name="play"):
            st.markdown(GETTING_STARTED)
    with tabs[2]:
        st.markdown("""
```
nexora-ai/
├── app/                 FastAPI backend
│   ├── api/             routes, dependencies, middleware
│   ├── core/            config, logging, errors, security, crypto
│   ├── db/              models (UUID keys), engine, sessions
│   ├── llm/             provider contract, registry, factory, 9 adapters
│   ├── rag/             embeddings, vector store, chunking, retrieval, prompts, generator
│   ├── agents/          policy, registry, tools, LangGraph loop, runner
│   ├── workflows/       states, orchestrator (drafts, approvals, execution)
│   ├── evaluation/      metrics, dataset, runner
│   └── observability/   tracing
├── frontend/            Streamlit client (13 pages, components, services)
├── tests/               unit + API tests, no paid keys required
├── alembic/             migrations for PostgreSQL
├── datasets/            evaluation cases
├── scripts/             sample PDFs, provider switcher, smoke checks
└── docs/                architecture, api, providers, security, deployment
```
""")
        st.markdown("Request flow: **UI → FastAPI route → service → (RAG | agent | workflow) → "
                    "LLM provider**, with usage, audit and trace rows written on the way through.")
    with tabs[3]:
        with panel("The RAG pipeline", key="helptag", icon_name="layers"):
            st.markdown(RAG_EXPLAINED)
    with tabs[4]:
        with panel("How agents work", key="helpagents", icon_name="bot"):
            st.markdown(AGENTS_EXPLAINED)
    with tabs[5]:
        with panel("How approvals work", key="helpworkflows", icon_name="workflow"):
            st.markdown(WORKFLOWS_EXPLAINED)
    with tabs[6]:
        st.markdown(f"Interactive schema: [{API_BASE_URL.replace('/api/v1', '')}/docs]"
                    f"({API_BASE_URL.replace('/api/v1', '')}/docs)")
        st.markdown("""
| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/health` | capability report (no secrets) |
| GET | `/api/v1/ready` | readiness probe |
| POST | `/api/v1/auth/register` | create an account, returns tokens |
| POST | `/api/v1/auth/login` | exchange credentials for tokens |
| POST | `/api/v1/documents/upload` | upload and index PDFs |
| GET | `/api/v1/documents` | list your documents |
| GET | `/api/v1/documents/{id}` | metadata and page detail |
| DELETE | `/api/v1/documents/{id}` | delete document and chunks |
| POST | `/api/v1/documents/{id}/reindex` | re-extract and re-embed |
| POST | `/api/v1/chat/ask` | grounded answer with citations |
| GET | `/api/v1/chat/stream` | same answer, streamed as SSE |
| GET | `/api/v1/chat/history` | conversations |
| POST | `/api/v1/agents/run` | run an agent |
| GET | `/api/v1/agents/{id}` | execution trace |
| POST | `/api/v1/workflows` | draft a workflow |
| GET | `/api/v1/workflows` | list workflows |
| GET | `/api/v1/workflows/{id}` | draft, approvals, checkpoints |
| POST | `/api/v1/workflows/{id}/approve` | approve and execute |
| POST | `/api/v1/workflows/{id}/reject` | reject with a reason |
| POST | `/api/v1/workflows/{id}/revise` | request changes (new version) |
| GET | `/api/v1/tools` | registry with schemas and risk |
| GET | `/api/v1/evaluation/report` | latest evaluation |
| POST | `/api/v1/evaluation/run` | run the dataset |
| GET | `/api/v1/observability/metrics` | tokens, cost, latency |
| GET | `/api/v1/settings/providers` | provider catalogue (keys masked) |
| POST | `/api/v1/settings/providers/test` | real connection test |
| POST | `/api/v1/settings/clear-data` | clear files, index & history (admin) |
""")
    with tabs[7]:
        for problem, answer in TROUBLESHOOTING:
            with st.expander(problem):
                st.markdown(answer)
        alert("Every failure you see in this UI carries the backend's own message. If a page shows "
              "an error you cannot act on, check the backend log: it is structured JSON with a "
              "request id you can match against the response header.", "info")


render()
