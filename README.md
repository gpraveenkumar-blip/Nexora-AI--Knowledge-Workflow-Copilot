# NEXORA AI

**Intelligent Knowledge & Workflow Copilot** — document RAG with page-level citations, tool-using
agents, human-approved workflows, evaluation and observability.

FastAPI · SQLAlchemy · FAISS + BM25 · LangGraph · Streamlit · 9 external LLM providers

---

## What it does

Upload PDFs and ask questions. Answers are generated **only** from your documents, cite the file
and page they came from, and are refused when the evidence is not there.

Beyond chat, three things make it a product rather than a demo:

| Capability | What is actually implemented |
|---|---|
| **Grounded answers** | Page-aware chunking → hybrid retrieval (dense + BM25 + RRF) → versioned prompt → citation validation. An out-of-range citation is reported, not displayed as if true. |
| **Agents with tools** | A LangGraph state machine over a permission-checked tool registry. Arguments are schema-validated; arithmetic goes through an AST walker; `eval` is never used on model output. |
| **Approval workflows** | An agent drafts a plan, the workflow parks at `awaiting_approval`, and execution requires `approved_version == current_version`. Revise the draft and the approval is void. |
| **Measurement** | Every model call is recorded (tokens, cost, latency, outcome). Evaluation runs the real pipeline over a labelled dataset and reports Precision@K, Recall@K, MRR, citation correctness, faithfulness and refusal accuracy. |
| **Voice in, voice out** | Speak a question and it is asked for you — no typing, no second click — and the answer is read back. A bidirectional Streamlit component drives the browser's Web Speech API (`SpeechRecognition` + `speechSynthesis`) in 13 Indian and English locales, with a hands-free loop and a recorded-clip fallback through `POST /voice/transcribe`. |

**No Ollama. No local generative models. No fabricated metrics.** If no provider key is
configured, the app says so and refuses to generate — or answers with a clearly labelled
extractive fallback that is marked `extractive_fallback` in every response and every stored
message.

---

## Quick start — Docker (one command, nothing to configure)

```bash
docker compose up --build
```

Then open <http://localhost:8501> and sign in with the demo admin created on first start:

```
owner@nexora.local  /  AdminPassword123
```

* API docs: <http://localhost:8000/docs>
* No `.env` needed — every value has a working default.
* Embeddings run on the hashing fallback and answers come from the extractive path until you add
  a provider key in **Settings**. Add one and answers switch to the LLM automatically.

For a real deployment use the production stack instead (Postgres, sentence-transformers
embeddings, no default secrets):

```bash
cp .env.example .env      # set JWT_SECRET_KEY, POSTGRES_PASSWORD, LLM_API_KEY
docker compose -f compose.prod.yaml up -d --build
```

### Editing the code with hot reload

```bash
docker compose -f compose.yaml -f compose.dev.yaml up     # or: make dev
```

Mounts the source into the containers and runs both servers in reload mode, so a saved file is live
in a second. It is opt-in: run it from the project root (the folder holding `app/` and `frontend/`),
or the mounts land on empty directories and the containers refuse to start with a message saying so.

## Quick start — without Docker (5 minutes)

```bash
# 1. install
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -r frontend/requirements.txt

# 2. configure
cp .env.example .env               # Windows: Copy-Item .env.example .env
python -c "import secrets;print(secrets.token_urlsafe(48))"   # paste into JWT_SECRET_KEY
# then set LLM_API_KEY for your provider (or add it later in the UI)

# 3. run
uvicorn app.main:app --reload --port 8000     # terminal 1
streamlit run frontend/app.py                 # terminal 2
```

Open <http://localhost:8501>, create the first account (it becomes the admin), then
**Settings → LLM configuration** → paste a key → **Test connection**.

Sample documents and the evaluation dataset:

```bash
python scripts/make_sample_pdf.py    # writes samples/*.pdf
```

Then upload them in **Knowledge Base** and try *“How many days of annual leave do employees get?”*.
A full walkthrough is in [INSTALL.md](INSTALL.md).

---

## Supported providers

One key, nine providers, no code change. Keys come from the environment or the encrypted
provider row in the database — never from source.

| Provider | Default model | Notes |
|---|---|---|
| `groq` | `openai/gpt-oss-120b` | fast OpenAI-compatible inference |
| `gemini` | `gemini-3.8-flash` | **native** `generateContent` adapter (contents/parts, not the OpenAI shim) |
| `openai` | `gpt-6-luna` | reference implementation |
| `sarvam` | `sarvam-105b` | Indian-language focus; sends both Bearer and `api-subscription-key` |
| `openrouter` | `meta-llama/llama-3.3-70b-instruct` | namespaced model ids, attribution headers |
| `together` | `meta-models/Muse-Glimmer-30B` | hosted open-weight models |
| `cerebras` | `gpt-oss-120b` | very high throughput |
| `mistral` | `mistral-small-latest` | JSON object mode, no `json_schema` |
| `custom` | — | any OpenAI-compatible endpoint (vLLM, LM Studio, Azure, internal gateway) |

Switch without touching code:

```bash
python scripts/switch_provider.py list
python scripts/switch_provider.py gemini --model gemini-3.8-flash
python scripts/doctor.py --test
```

Each adapter handles its own request format, streaming, tool calling, usage parsing, retries with
backoff and error translation (`401 → "provider rejected the key"`, `429 → rate limit`,
`404 → unknown model`, timeouts, empty completions). Details: [docs/providers.md](docs/providers.md).

---

## Architecture

```
Streamlit (7 pages)  ──HTTP/JWT──▶  FastAPI
                                      │
        ┌─────────────────────────────┼─────────────────────────────┐
        │                             │                             │
     services                      rag / agents                  workflows
   documents, chat,            retrieval · prompts ·          drafts · approvals
   usage, activity,            generator · citations          · execution
   provider settings                 │                             │
        └─────────────────────────────┼─────────────────────────────┘
                                      │
                     llm/ (contract + registry + 9 adapters)
                                      │
                              external LLM APIs
```

* **Database** — SQLAlchemy 2.0, UUID primary keys, 20 tables, Alembic migrations. SQLite locally,
  PostgreSQL in a deployment. `/health` reports which one is live.
* **Retrieval** — FAISS `IndexFlatIP` over normalised vectors (NumPy fallback), BM25 via
  `rank-bm25`, fused with reciprocal rank fusion, optional cross-encoder rerank.
* **Security** — bcrypt password hashing, HS256 JWT, role-based access (admin/user), per-user
  document ownership enforced inside retrieval, rate limiting, CORS, provider keys encrypted at
  rest with Fernet.
* **Observability** — structured JSON logs with request and trace ids, a JSONL trace file, and an
  `llm_usage` table that every metric is computed from.

Full detail: [docs/architecture.md](docs/architecture.md).

---

## The 7 pages

Dashboard · AI Assistant · Knowledge Base · AI Agents · Workflows · Settings · Help & Documentation.

The UI is deliberately plain: white surfaces, grey hairlines, one blue accent, no gradients. The
product is the API — 62 operations behind those seven screens, with evaluation, observability,
tool registry and audit endpoints callable directly (see `/docs`).

**Talking to it.** The AI Assistant and AI Agents pages carry a voice bar: press
**Speak to ask**, talk, and the transcript is sent as the question the moment the browser finishes
recognising it. Turn on **Speak answers** to hear each reply, and **Hands-free** to re-arm the mic
after every answer. Languages: English (IN/US/UK), Hindi, Bengali, Tamil, Telugu, Marathi, Gujarati,
Kannada, Malayalam, Punjabi, Urdu. Speech runs in the browser, so it costs nothing and works without
a key; Firefox has no Web Speech API, so it falls back to **Audio clip** → server-side Whisper.

Each page calls real endpoints and has loading, empty and error states. The Search Explorer is the
honest one: it shows the dense ranking, the BM25 ranking, the fused ranking and the reranked
ordering side by side with every component score, so you can see *why* a passage surfaced.

---

## Tests

```bash
pytest -q                    # 205 tests, no network, no paid keys
ruff check app frontend tests scripts
```

What the suite covers:

* provider adapters against `httpx.MockTransport` — headers, payload shape, streaming, tool-call
  assembly, error mapping, retries
* PDF validation, extraction, scanned-page detection, chunking invariants (page preservation,
  overlap)
* embeddings, FAISS persistence and stale-fingerprint detection, BM25, RRF, hybrid retrieval,
  reranking
* grounded generation: citations reach the prompt, invalid citations are flagged, unanswerable
  questions are refused *without* a model call
* tool schema validation, permission denial, approval gate, agent iteration limits and traces
* workflow lifecycle including the "approved version is stale" invariant
* authentication, authorization, cross-user isolation, and every required API endpoint
* all 13 Streamlit pages executed headlessly against the real backend

Real provider integration tests are opt-in and only run when a key is present:
`pytest -m live` (skipped otherwise).

---

## Layout

```
nexora-ai/
├── app/
│   ├── api/          routes, deps, middleware
│   ├── core/         config, logging, errors, security, crypto, rate limit
│   ├── db/           models, engine, sessions
│   ├── schemas/      request/response models
│   ├── services/     documents, chat, agents, workflows glue, usage, activity
│   ├── llm/          base, registry, factory, schemas, providers/ (9 adapters)
│   ├── rag/          embeddings, vector_store, chunking, retrieval, prompts, citations, generator
│   ├── agents/       policy, registry, tools/, graph (LangGraph), runner
│   ├── workflows/    state machine, orchestrator
│   ├── evaluation/   metrics, dataset, runner
│   ├── observability/tracing
│   └── main.py
├── frontend/         app.py, pages/ (13), components/, services/, styles/, utils/
├── tests/            12 test modules
├── alembic/          migrations
├── datasets/         eval_cases.jsonl
├── scripts/          make_sample_pdf, doctor, switch_provider, smoke
├── docs/             architecture, api, providers, security, deployment, testing, limitations
├── Dockerfile, frontend/Dockerfile, compose.yaml
└── .github/workflows/ci.yml
```

---

## When Docker itself is confused

These are daemon problems, not project problems. Your data lives in named volumes and is not touched
by any command below.

**`network <id> not found` / `failed to set up container networking`**

Docker Desktop was closed or restarted while the stack was running, so the project network vanished
but the containers still point at it.

```bash
docker compose down --remove-orphans
docker ps -aq --filter "label=com.docker.compose.project=nexora" | xargs -r docker rm -f
docker network ls --filter "name=nexora" -q | xargs -r docker network rm
docker compose up --build -d
```

PowerShell: replace `xargs -r docker rm -f` with `ForEach-Object { docker rm -f $_ }`.

If `docker network rm` says *"has active endpoints"*, list them with
`docker network inspect nexora_default` and remove those containers first. Still failing? Restart the
engine: Docker Desktop → **Troubleshoot → Restart**.

**`port is already allocated`**

Something holds 8000 or 8501. Either stop it (`netstat -ano | findstr :8501`) or publish other host
ports in `compose.yaml`: `"8080:8000"`, `"8502:8501"`.

**A container from an older version keeps restarting**

Old releases used `container_name: nexora-backend`, so they survive `docker compose down` from the
new project. `docker rm -f nexora-backend nexora-db nexora-frontend`.

**To avoid all of it:** stop the stack before closing Docker Desktop — `docker compose stop` — rather
than shutting the app down with containers running.

## Documentation

| Document | Contents |
|---|---|
| [INSTALL.md](INSTALL.md) | Windows 11 PowerShell and macOS/Linux setup, step by step |
| [docs/architecture.md](docs/architecture.md) | components, data flow, database schema, design decisions |
| [docs/api.md](docs/api.md) | every endpoint with request/response examples |
| [docs/providers.md](docs/providers.md) | per-provider configuration and behaviour |
| [docs/security.md](docs/security.md) | auth model, ownership rules, secret handling, threat notes |
| [docs/deployment.md](docs/deployment.md) | Docker, PostgreSQL, Streamlit Cloud, environment reference |
| [docs/testing.md](docs/testing.md) | what is tested, how to run it, what needs a real key |
| [docs/limitations.md](docs/limitations.md) | **what is not implemented, honestly** |

---

## Known limitations (short version)

* `sentence-transformers` is **not** verified in this build environment: the torch wheel exceeds
  the sandbox limits. The code path exists and is unit-tested with a fake encoder, and `/health`
  reports which embedder is live. Without it, retrieval uses a deterministic hashing embedder —
  weaker, and labelled as such everywhere.
* The optional LLM judge for faithfulness is heuristic by default (`*_overlap` metrics are lexical
  proxies, named so on purpose).
* LangGraph and the built-in async loop are both present; `/health` says which is running.
* Live provider calls are not exercised by the test suite — that requires your key.
* No email delivery, no external side effects: `high`-risk tools are gated and none are shipped.

Full list with rationale: [docs/limitations.md](docs/limitations.md).

---

## Licence and data

Synthetic sample documents only (`scripts/make_sample_pdf.py`) — no third-party content ships with
this repository. Never commit `.env`; CI fails if a credential-shaped string is found.
