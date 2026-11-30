# Architecture

## 1. Shape of the system

```
┌──────────────────────────────────────────────────────────────────────────┐
│ Streamlit (frontend/)                                                    │
│   7 pages · components · services/api_client.py (JWT bearer + SSE)       │
└───────────────────────────────┬──────────────────────────────────────────┘
                                │ HTTPS / JSON / SSE
┌───────────────────────────────▼──────────────────────────────────────────┐
│ FastAPI (app/)                                                           │
│                                                                          │
│  api/routes/*        thin HTTP layer: validate → call service → serialise │
│  api/deps.py         JWT → User, role checks, pagination                 │
│  api/middleware.py   request id, timing, rate limit, security headers    │
│                                                                          │
│  services/           documents · conversations · llm_gateway ·           │
│                      provider_settings · usage · activity · auth         │
│                                                                          │
│  rag/                embeddings · vector_store · chunking · retrieval ·  │
│                      prompts · citations · generator                     │
│  agents/             policy · registry · tools/ · graph · runner         │
│  workflows/          state · orchestrator                                │
│  evaluation/         metrics · dataset · runner                          │
│  observability/      tracing                                             │
│  llm/                base · registry · factory · schemas · providers/    │
└──────────────┬───────────────────────────────┬───────────────────────────┘
               │                               │
        ┌──────▼───────┐                ┌──────▼──────────────┐
        │ Database     │                │ External LLM APIs   │
        │ SQLite/PG    │                │ Groq, Gemini, ...   │
        └──────────────┘                └─────────────────────┘
               │
        ┌──────▼───────────────┐
        │ FAISS index + cache  │  (storage/, rebuildable from the database)
        └──────────────────────┘
```

## 2. Request flow: a question

1. `POST /api/v1/chat/ask` → `routes/chat.py`
2. `get_current_user` resolves the JWT to a `User`; the rate limiter has already run.
3. `rag/generator.answer_question` retrieves evidence:
   * `services/knowledge_index.evidence()` → `rag/retrieval.hybrid_retrieve()`
   * access control is applied *inside* retrieval via `allowed_positions(owner_id, …)`
4. No evidence above the floor → **deterministic refusal**, no model call, no cost.
5. Otherwise `services/llm_gateway.complete()` calls the adapter, records `llm_usage`.
6. `rag/citations.check_citations()` validates every `[n]` against the sources actually sent.
7. The turn is persisted (`messages`), audited (`audit_logs`) and returned with usage and latency.

## 3. Design decisions worth defending

**Rank fusion, not score addition.** BM25 scores are unbounded; cosine is bounded. Adding them lets
whichever scale is larger decide the ranking. RRF uses position only.

**Chunks never cross pages.** A chunk that spans pages 3 and 4 cannot honestly be cited as page 3.

**One embedder for queries and documents.** A query embedded with a different model silently
destroys recall; the fingerprint check makes that a loud failure instead.

**The database is the source of truth.** The FAISS index is a derived artefact: it carries a
fingerprint and a chunk-id list, and is rebuilt when either disagrees with the database.

**Approval bound to a version.** `approved_version == current_version` is the single check that
makes "approve, then change the plan, then execute" impossible.

**Provider isolation.** Nothing above `llm/` knows which vendor answered. Gemini has a genuinely
different wire format (native `generateContent`) and lives in its own adapter rather than being
forced through an OpenAI shim.

**Honest fallbacks.** Every degraded component (hashing embeddings, NumPy index, lexical reranker,
built-in agent loop, extractive answers) is reported in `/health` and labelled in the UI.

## 4. Database schema

20 tables. UUID primary keys (`GUID` type: native `uuid` on PostgreSQL, `CHAR(36)` on SQLite).

| Group | Tables |
|---|---|
| Tenancy | `organizations`, `users` |
| Documents | `documents`, `document_pages`, `document_chunks` |
| Conversation | `conversations`, `messages` |
| Providers | `llm_providers`, `llm_usage` |
| Agents | `agent_executions`, `tool_executions`, `tool_registry` |
| Workflows | `workflows`, `workflow_drafts`, `workflow_checkpoints`, `approvals`, `workflow_runs`, `tasks` |
| Quality | `evaluation_runs` |
| Audit | `audit_logs` |

Key relationships: `users → documents → pages/chunks` (cascade delete), `workflows → drafts/
approvals/checkpoints/runs`, `agent_executions → tool_executions`.

Indexes exist on every column the application filters by: `documents(owner_id, content_hash)`,
`document_chunks(document_id, chunk_index)`, `messages(conversation_id, created_at)`,
`llm_usage(created_at, provider)`, `approvals(decision)`, `audit_logs(user_id, created_at)`.

Migrations: `alembic/versions/0001_initial_schema.py` (generated from the models, then reviewed).

## 5. Retrieval internals

| Stage | Implementation | Config |
|---|---|---|
| Chunking | word-based, sentence-boundary preferred, page-scoped, overlap | `CHUNK_SIZE`, `CHUNK_OVERLAP` |
| Dense | FAISS `IndexFlatIP` over L2-normalised vectors (= cosine) | `RETRIEVAL_TOP_K` |
| Sparse | `rank_bm25.BM25Okapi`; term-frequency fallback on tiny corpora | `RETRIEVAL_TOP_K` |
| Fusion | reciprocal rank fusion | `RRF_K` |
| Rerank | cross-encoder when installed, labelled lexical scorer otherwise | `ENABLE_RERANKER` |
| Floor | cosine threshold, plus a lexical guard when the embedder is weak | `MIN_SCORE` |
| Final | passages handed to the model | `FINAL_TOP_K` |

## 6. Agent internals

```
        ┌──────────────┐  tool calls?  ┌───────────────┐
  ──▶   │    agent     │ ────────────▶ │     tools     │ ──┐
        └──────┬───────┘               └───────────────┘   │
               │ no tool calls                             │
               ▼                                           │
          final answer  ◀───────────────────────────────────┘
```

* State: `AgentState` TypedDict (`messages`, `iterations`, `trace`, `tools_used`, …).
* `LangGraph StateGraph` when installed; an identical async loop otherwise.
* Tools: 7 registered, each with name, description, input/output schema, permissions, risk level.
* Policy: `ToolPolicy.for_user(role)` → allowed permissions and a maximum risk. `high` risk needs
  an approved workflow (`ApprovalGate`).
* Limits: `AGENT_MAX_ITERATIONS` and per-tool retries are enforced inside the loop.
* Trace: every model call and tool call is recorded with latency and outcome.

## 7. Observability

* Structured JSON logs (production) or readable lines (development), always redacted, always
  carrying `request_id` and `trace_id`.
* `storage/traces/traces.jsonl`: one trace per request, one span per stage.
* `llm_usage`: one row per model call — the only source for token, cost, latency and error metrics.
* Estimated values (when a provider omits usage) are flagged `tokens_estimated` and labelled in
  the UI.

## 8. Scaling notes

Single-process by design for clarity. To scale out:

1. PostgreSQL (already supported) — the database is the only shared mutable state.
2. Move the FAISS index to a shared service or swap `VectorStore` for pgvector/Qdrant; the
   interface is five methods.
3. Move the rate limiter to the ingress (Redis or the load balancer); the in-process limiter is a
   per-instance backstop.
4. Run generation in a queue for long workflows; `workflow_checkpoints` already records enough to
   resume.
