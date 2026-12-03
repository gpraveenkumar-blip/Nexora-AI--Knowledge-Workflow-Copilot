# Implementation report — NEXORA AI

Build date: 2026-11-25 · Python 3.12 · Linux sandbox (no Docker daemon, no GPU)

---

## Patch 1.3.4 — the dev override file could break a normal start

`compose.override.yaml` was merged automatically by Compose. Run from a directory that does not hold
`app/` and `frontend/` — an easy mistake after unzipping, since the archive has an outer folder —
Docker creates those directories empty, mounts them over the image, and both containers die:

```
ImportError: Can't find Python file alembic/env.py
Error: Invalid value: File does not exist: frontend/app.py
```

Nothing was wrong with the code or the image. Renamed to `compose.dev.yaml`, which Compose never
merges on its own, so `docker compose up` can no longer mount anything. `make dev` passes both files
explicitly, and each service now checks its mount first and prints *"SOURCE NOT MOUNTED: run this
from the project root"* instead of a traceback.

---

## Patch 1.3.3 — "ConnectError" now says which URL and why

A custom OpenAI-compatible provider failed with *"Could not reach Custom (OpenAI-compatible):
ConnectError. Check the base URL and outbound network access."* — which does not say **which** URL,
or whether the name failed to resolve, the port was closed, or TLS broke.

The message now names the base URL and translates the transport error into one actionable sentence
(hostname does not resolve / port closed / connection timed out / TLS failed). Covered by a test that
raises `httpx.ConnectError` for a typo'd host and asserts both the URL and the reason appear.

---

## Patch 1.3.2 — "Test connection" blamed the key for a reasoning model

A user saved a Sarvam key, pressed **Test connection** and got *"Sarvam AI returned an empty
response. Try another model, or raise MAX_OUTPUT_TOKENS."* The key was fine.

The probe sent `max_tokens=16` and asked for one word. `sarvam-105b` is a reasoning model: it spends
the whole budget thinking and returns empty content, so a healthy key looked broken. Any reasoning
model does this — o-series, R1, Gemini thinking.

`test_connection` now sends `PROBE_MAX_TOKENS` (256), and an empty reply that ended on
`finish_reason=length` raises `LLMReasoningBudgetError` with a message that says the key works and
names the real cause. Both adapters pass their finish reason (`openai_compatible`, `gemini`).
Covered by two tests: the probe asks for at least 128 tokens, and a truncated empty reply reports
`llm_reasoning_budget` instead of `llm_empty_response`.

---

## Patch 1.3.1 — a database that is not there yet is not a crash loop

A user's first `docker compose up` produced a wall of `psycopg2.OperationalError: could not
translate host name "db"` and an endless `exited with code 1 (restarting)`.

Two things were wrong. The container race is real: the API and PostgreSQL start together, so the
first connection attempt can land before the server exists. And the failure was unreadable — a
driver traceback never names the host or what to check.

`app/db/database.py:wait_for_database()` now retries for `DB_WAIT_SECONDS` (default 60) and then
raises one line: `database unreachable at db:5432 after 60s`, with a log message naming the host,
the port and the command to run. SQLite returns immediately, so development and tests are
unaffected. Verified against an unreachable host: one ERROR line and a clean RuntimeError instead
of a traceback storm.

---

## Release 1.3.0 — classic UI, seven pages, one-command Docker

The brief: 80% backend / 20% frontend, a plain classic interface, and a Docker run that works on a
first clone.

**Frontend reduced to seven pages.** Dashboard, AI Assistant, Knowledge Base, AI Agents, Workflows,
Settings, Help. Approvals, Search Explorer, Tool Registry, Evaluations, Observability and Activity
History were removed as screens; their endpoints are unchanged and documented in `/docs`, which is
where a backend-first product should expose them. Approvals now happen inline on Workflows.

**Design system rewritten, not re-tinted.** The widget skin was already token-driven, so the change
is mostly the token block plus three sections: the dark navy sidebar became a white rail with grey
hairlines and one blue active item; the luminous gradient hero became a plain bordered header; and
the cosmic sign-in backdrop became a white card. Every gradient was flattened — 28 in `theme.css`,
13 SVG gradients in `art.py`, and the dark-theme palette replaced with neutral greys.

**Two real bugs found while doing it.** (1) Streamlit kept auto-detecting `frontend/pages/` as a
multipage app, so its file-name navigation appeared alongside `st.navigation` and a direct URL hit
ran a page module with no session — that page then raised `AttributeError` on `session_state`.
Renaming the folder to `frontend/views/` removed the fallback entirely, and every page now calls
`ensure_session()` so a signed-out visitor gets "Please sign in" instead of a stack trace.
(2) The top-bar provider pill overflowed into the search box; the column ratios and the label were
rebalanced.

**Docker is now one command.** `compose.yaml` needs no `.env` (defaults for every value, hashing
embeddings, demo admin bootstrapped, extractive fallback on) and `compose.prod.yaml` is the strict
production stack. The backend image takes `INSTALL_EMBEDDER=false`, which skips the ~2.5 GB PyTorch
install for the demo — a ~400 MB image instead of ~3 GB. `make up`, `make prod`, `make down`.

Verified: `pytest` (345 tests, incl. every page rendered headlessly), a real browser run of all seven
pages with a WCAG contrast audit returning zero issues, and both compose files parsing.

---

## Patch 1.2.1 — CI was red on a clean runner

Both failing jobs came from the repository, not from GitHub:

| Job | Cause | Fix |
|---|---|---|
| **Lint and tests** | `pymupdf` was imported by `tests/test_api.py` and `tests/test_ingestion.py` (and by `scripts/make_sample_pdf.py`) but was never in `requirements.txt`. It only worked on a machine that happened to have it preinstalled; on a clean runner pytest died at **collection** with `ModuleNotFoundError: No module named 'pymupdf'`, which is why the job stopped after ~2 minutes. | `pymupdf>=1.24,<2.0` added to `requirements.txt` (it also powers the optional OCR path; ingestion itself still only needs pypdf). |
| **Security checks** | The "no committed secrets" step greps for `sk-` followed by 20+ alphanumerics. A redaction *test fixture* (a fake key of 21 characters after `sk-`) matched it. A false positive, but the check is right to be strict. | The fixture is now `sk-test-not-a-real-credential`: still ≥ 12 characters so `app.core.logging.redact()` redacts it, but the early hyphen keeps it out of the scanner's pattern. The test now also asserts the redaction marker. |

Verified with the CI's own environment (`ENVIRONMENT=test`, `DATABASE_URL=sqlite:///./ci.db`,
`EMBEDDING_PROVIDER=hashing`, `LLM_API_KEY=ci-dummy-key`) against the archive: `ruff check app
frontend tests scripts` clean, `pytest -q --maxfail=5` → **345 passed**, `alembic upgrade head` and
`downgrade base` on a fresh file, the smoke step (`/ready` 200, `/health` 200, register 201), and the
secret scan now returns nothing. Reproduced the failure first by blocking the import: collection
died with `ImportError: No module named 'pymupdf'`.

---

## Release 1.2.0 — visibility fixes and a real voice assistant

Two reported problems: buttons that turned into blank white blocks, white text inside white input
boxes, and a voice bar that never actually asked the question.

**Root cause of the visibility bugs.** The widget skin was written against Streamlit's old BaseWeb
DOM (`[data-baseweb="input"]`, `[data-baseweb="tab-list"]`, …). Streamlit 1.67 renders React Aria
instead and emits no `data-baseweb` attributes at all, so almost every input rule was dead while the
text-colour rules still applied — white ink on Streamlit's default white field. Two further
regressions on top of that:

| # | Defect | Fix |
|---|---|---|
| 1 | Every input, select, chat input, tab and alert rule targeted `data-baseweb`, which no longer exists | `frontend/styles/components.css` rewritten against the 1.67 testids (`stTextInputRootElement`, `stTextInputField`, `stChatInputTextArea`, `stTab`, `stSelectbox`, `stBaseButton-*`), each rule setting background **and** colour together |
| 2 | A primary button turned into a white block on hover: `.stFormSubmitButton > button:hover` (specificity 0,3,1) beat `[data-testid="stBaseButton-primary"]` (0,1,0), painting the pale `--nx-grad-soft` under a white label | Hover is now scoped to non-primary buttons; primary hover keeps the gradient with a brightness filter |
| 3 | The chat input painted Streamlit's white inner wrapper over the dark surface in dark mode | Inner wrappers are transparent; only the shell is coloured |
| 4 | The sign-in error alert was pale-on-pale (`#ffe4e6` on Streamlit's `#fff1f2`) | Alerts get solid fills on the auth card and their inner painted container is cleared |
| 5 | Saved dark theme never applied after sign-in: `_sync_theme_after_login` called `settings_service.get_appearance()`, which does not exist — the `AttributeError` was swallowed | Calls `settings_service.appearance()`; a test now checks that every `service.function()` the frontend calls exists |
| 6 | Sidebar "View more", the system-card labels and muted body text sat at 1.0–3.4:1 contrast | Sidebar text scoped to light ink (badges no longer repainted), muted token darkened, body copy moved to `--nx-text-soft` |
| 7 | No browser-side way to ask by voice that actually submitted the question: the old dock copied the transcript to the clipboard | Replaced by a bidirectional component (below) |

**Voice assistant (new).** `frontend/components/voice_component/` is a declared Streamlit component
with its own protocol client: `SpeechRecognition` transcribes, `streamlit:setComponentValue` posts
the transcript back, Python asks the question immediately, and the answer is handed to
`speechSynthesis` so it is spoken when "Speak answers" is on. 13 locales, hands-free re-arming, a
timestamp-deduplicated value (Streamlit re-delivers it every rerun), and an `Audio clip` →
`POST /voice/transcribe` fallback for browsers without Web Speech. `voice_assistant.py` (the old
clipboard dock) is deleted; the Assistant and Agents pages both use the new bar.

**Verified**

* `pytest -q` → **345 passed** (333 + 12 new: service wiring, theme sync, 1.67 selectors, no dead
  BaseWeb rules, no pale primary hover, solid auth alerts, component files, transcript-once
  de-duplication, toggle persistence, pages migrated).
* `ruff check .` → clean.
* Headless Chromium against the real app + real backend, light **and** dark:
  * WCAG contrast audit of every visible text node plus every input/textarea value →
    **0 low-contrast elements** on login (including the error state), dashboard and assistant;
  * hover pass over 18 buttons → **0 white-on-white** states;
  * chat input while typing: `#0b1533` on `#ffffff` (light) and light ink on the dark shell.
* Voice round trip, end to end in the browser: component iframe served, mic UI with 13 languages,
  synthetic transcript → question asked automatically → grounded answer with citations in text →
  answer handed to `speechSynthesis` (`ANSWER SPOKEN: yes`).

**Not verified.** A real microphone and real recognition (no mic, no speech service in a sandbox —
see `docs/limitations.md` #17); the spoken voice itself; Firefox's fallback path with a live Whisper
key. Everything else above ran in this environment.

---

## Patch 1.1.1 — audit pass: correctness, live model defaults, deploy readiness

Audited frontend, backend, APIs, voice, text/RAG, LLM adapters, tests, lint, migrations and
deploy files. Eight real defects were found and fixed; nothing was changed to make a check pass
that the product does not actually do.

| # | Defect | Where | Fix |
|---|---|---|---|
| 1 | A regular user never received `generation_mode` / `generation_note`, so the "extractive fallback" badge in `components/chat_message.py` could never appear for them — the one label that says an answer is not model-generated | `app/api/routes/chat.py` | Provenance is returned to every caller (ask, stream `done` frame, conversation detail). Cost, tokens, provider, model and traces stay admin-only. |
| 2 | `citation_correctness` reported **0.0 on every evaluation run**: the runner passed `{"file.pdf#p3"}` strings to a metric that compares `(filename, page)` tuples, so no citation could ever match | `app/evaluation/runner.py` | New `_relevant_pairs()` builds the tuple form; the same live run now reports 0.5938 instead of 0.0. Regression assertion added to `test_runner_scores_injected_answers`. |
| 3 | An admin bootstrapped on an internal domain (`admin@nexora.local`) could not sign in: `LoginRequest.email` was `pydantic.EmailStr`, which rejects special-use domains and returned a raw 422 | `app/schemas/api.py` | Shared `_normalise_email()` validator (local part + `@` + dotted domain, ≤254 chars) used by register and login. `admin@nexora.local` now signs in; `bad` and `x@y` are still rejected on register. |
| 4 | Every shipped provider default pointed at a retired or soon-retired model (checked against each vendor's deprecation page on 2026-11-27) | `app/llm/registry.py`, README, `docs/providers.md`, `docs/api.md` | groq `llama-3.3-70b-versatile` (shut down 2026-08-16) → `openai/gpt-oss-120b`; gemini `gemini-2.0-flash` (2026-06-01) → `gemini-3.8-flash`; openai `gpt-4o-mini` (shutdown 2027-01-14) → `gpt-6-luna`; sarvam `sarvam-m` (removed from the API) → `sarvam-105b`; together `Llama-3.3-70B-Instruct-Turbo` (left serverless 2026-10-22) → `meta-models/Muse-Glimmer-30B`; cerebras `llama3.1-8b` (deprecated 2026-05-27) → `gpt-oss-120b`. Prices updated where the vendor publishes them (groq, together) and reported as unknown where not. |
| 5 | 14 tests failed against the shipped two-portal design: admin-only endpoints were called with a plain user token, and the frontend tests rendered the admin console as a user | `tests/conftest.py`, `tests/test_api.py`, `tests/test_frontend.py` | `admin_headers` fixture (registers, then promotes the row — the role is read from the database on every request), frontend fixture promotes its session user, plus a new `test_admin_surfaces_are_closed_to_regular_users` that proves the 403s and that the user workspace stays open. |
| 6 | Four `ruff` findings | `alembic/env.py`, `frontend/components/approval_gate.py`, `frontend/components/charts.py`, `frontend/utils/navigation.py` | Import order fixed; the redundant dict comprehension became `dict(PAGE_REGISTRY.values())`. |
| 7 | The frontend image never received `.streamlit/config.toml`, so the theme and server settings were silently ignored inside Docker | `frontend/Dockerfile` | `COPY .streamlit ./.streamlit` |
| 8 | No visible build stamp to tell a fixed build from the one being reported as broken | `app/core/config.py` | `app_version` → 1.1.1 (shown in the Overview footer and `/health`) |

**Verified in this environment**

* `pytest -q` → **333 passed** (was 318 passed / 14 failed).
* `ruff check .` → clean.
* `alembic upgrade head` then `downgrade base` on a fresh SQLite file.
* Live server, real HTTP: 38 end-to-end checks (auth, upload, grounded answer with citations,
  extractive label visible to a user, SSE stream, refusal, provider-failure 502, search, agents,
  workflow create → approve, voice status/transcribe, tools, evaluation, observability, settings,
  RBAC, OpenAPI).
* Second live pass over the endpoints the first did not touch: 41 checks (refresh, profile,
  password change, reindex, non-PDF rejection, revise/approve/resume, traces, failures,
  appearance, RAG get/update, evaluation run over the labelled dataset, clear-data).
* 21 page renders through Streamlit `AppTest` against the live backend (13 admin pages, 8 user
  pages): no exceptions, no error elements.
* The Assistant page driven as a user: question typed → grounded answer, citation and the
  extractive badge rendered.
* Rate limiter returns 429 with `retry_after` after the configured budget; CORS preflight answers
  for `http://localhost:8501`.

**Not verified — and why.** No live provider call was made (no vendor key in this environment), so
the new default model ids are verified against each vendor's published deprecation page, not by a
request; run `python scripts/doctor.py --test` with a key to prove one. `sentence-transformers`,
Docker builds (no daemon here), Postgres and the browser-side microphone/speech synthesis remain
outside this sandbox, as recorded in `docs/limitations.md`.

---

## Release 1.1.0 — UI redesign (reference-matched)

**Scope.** All 13 pages re-skinned to the supplied reference: dark navy sidebar with glowing
indigo→violet accents, light workspace, gradient hero, pastel-icon KPI cards, panel-based layout,
custom logo and illustrations. Backend, APIs, RAG and agent behaviour untouched.

**What was rebuilt**

| Area | Change |
|---|---|
| Design tokens | `styles/theme.css` rewritten (1,200 lines): surfaces, ink, 7 brand colours, 4 gradients, 3 radii, 3 shadow levels, light + dark blocks |
| Widget skin | `styles/components.css` rewritten: buttons, inputs, selects, sliders, tabs, expanders, dataframes, uploader, chat input, progress, alerts, tooltips |
| Sidebar | Dark navy gradient, glow at the top, gradient active pill with a glowing left accent, material icons, live red badge on Approvals (count from `/workflows/pending`), glass system card, user card with initials avatar |
| Top bar | Global search (functional), live provider status dot, notification bell with count, settings shortcut, theme toggle, gradient CTA |
| Hero | New component: gradient card with ambient glows, dot grid, gradient headline, two real buttons, AI-core illustration |
| KPI cards | New component: pastel icon tile per metric, large value, label, trend chip or factual note |
| Panels | New context-manager component: titled card with optional action link, any widget inside |
| Charts | Restyled: spline lines, cyan/violet series, unified hover, whisper grid, transparent background, gauge + score-bar variants |
| Assets | `components/art.py`: gradient logo mark, 40-icon stroke set, hero illustration, empty-state illustration, auth backdrop — all inline SVG, no external files |
| Auth screen | Branded backdrop with gradient orbs and dot grid, logo card, gradient submit |
| Pages | Dashboard rebuilt (hero + KPIs + analytics + activity + quick actions + health + status); Assistant with illustrated welcome and suggestion chips; Knowledge Base, Search Explorer, Agents, Workflows, Approvals, Tool Registry, Activity, Evaluations, Observability, Settings (provider tile grid), Help all moved onto panels and the shared header |
| Style guide | `frontend/design/preview.html` — static page linking the same CSS, so the design can be reviewed without the backend |

**Verified**

* `pytest -q` → **323 passed** (was 216): the 14 existing frontend integration tests still pass, plus
  107 new design-system tests.
* `tests/test_design_system.py` asserts: every token exists, both themes are defined, the required
  CSS rules are present (sidebar gradient, active nav pill, hero/panel/quick-action keyed
  containers, KPI, feed, badges, hidden Streamlit header), all 40 icons render, components emit the
  classes the CSS targets, all 13 pages use the shared shell with an icon, and no page hardcodes a
  colour or injects its own CSS.
* `ruff check` → clean.
* Headless run of the dashboard with seeded data: no exceptions, no Streamlit errors; hero, KPI,
  panel, feed, quick-action, system-card and user-card markup all present.

**Not verified — and why.** Pixel screenshots could not be produced: headless Chromium crashes in
this sandbox (SIGTRAP on launch, with and without `--no-sandbox`/`--no-zygote`), so visual
verification was done structurally instead, plus the static style guide. Layout at very narrow
widths (< 640px) is handled by media queries but was not visually confirmed on a phone.

**Honest substitutions for reference elements**

* "Upgrade to Pro" → **"Ask NEXORA AI"** (routes to the assistant). There is no billing tier in this
  product, so the visual slot carries a real action instead of a fake upgrade.
* "System Uptime 99.8%" → **"Pending approvals"**. Uptime is not measured, so the fourth KPI shows a
  number the backend actually knows.
* "+20% / +32% / +45%" → real 7-day-vs-previous-7-day deltas computed from the API's own daily
  series; where no comparison exists the card shows a factual note instead of a percentage.
* "Remember me / Forgot password" on the sign-in card → omitted. There is no password-reset flow, and
  a dead link is worse than no link.

---

## Patch 1.0.1 — Python 3.10 startup fix

**Reported error**

```
File "...\app\workflows\state.py", line 9, in <module>
    from enum import StrEnum
ImportError: cannot import name 'StrEnum' from 'enum'
```

**Cause.** `enum.StrEnum` was added in **Python 3.11**. The build environment here is
Python 3.12, where the import works, so the test suite never saw it. On a 3.10 interpreter
(the user's venv) the import fails while uvicorn is loading the app, before any request is
served. It was my bug: `requirements.txt` and the README claim 3.10+ support.

**Fix.** One shim, one import changed, plus a regression test:

| File | Change |
|---|---|
| `app/core/compat.py` | **new.** `StrEnum` resolved by `try: from enum import StrEnum / except ImportError:` → a `str`-mixin `Enum` with `__str__` and `__format__` redirected at the value, so `str(member)`, f-strings and database binding all yield `"awaiting_approval"` rather than `"WorkflowStatus.AWAITING_APPROVAL"`. |
| `app/workflows/state.py` | `from enum import StrEnum` → `from app.core.compat import StrEnum` |
| `app/core/errors.py` | the deprecated `status.HTTP_422_UNPROCESSABLE_ENTITY` constant (the other warning in the startup log) resolved once through `getattr`, so startup is silent |
| `tests/test_compat.py` | **new.** 11 tests: both implementations compared for `str()`, f-strings, format specs, equality, hashing, enum lookup and SQLite binding; an AST check that `StrEnum` is never imported at module scope; and a subprocess that pins the 3.10 implementation, imports `app.main`, boots the API, registers a user and verifies a workflow written through the legacy enum lands in the column as `awaiting_approval` |

**Verification.** `pytest -q` → **216 passed** (205 + 11 new). `ruff check` → clean. Importing
`app.main` the way uvicorn does now prints no deprecation warnings and `/api/v1/health`
returns 200 on the legacy enum path.

**Note on the simulation.** Simply deleting `enum.StrEnum` is not a valid 3.10 test: Python
3.12's own `http.client` imports it, so the standard library breaks first. The test instead
pins `app.core.compat.StrEnum` to the legacy class before the application is imported, which
is exactly what a 3.10 interpreter resolves to.

---

## 1. What was audited first (Phase 1)

The uploaded `AI_Knowledge_Copilot_Project_4.zip` (111 files, ~6,000 lines) was extracted and read
in full before anything was changed. It was a working MVP with honest labelling, and its good ideas
were kept. Findings:

| Area | State found | Action taken |
|---|---|---|
| Startup / config | worked; env-driven settings | **kept**, extended with ~50 new settings and a production validator |
| Providers | 8 presets behind one generic OpenAI-compatible client | **rewritten** into a contract + registry + factory + 9 real adapters (Gemini native) |
| Embeddings | hashing fallback only, no abstraction | **replaced** with an `EmbeddingProvider` interface, 3 implementations, disk cache, dimension validation, fingerprint-based staleness |
| Vector index | in-memory NumPy, no persistence | **replaced** with `VectorStore` (FAISS + NumPy) with save/load and stale-fingerprint rejection |
| Chunking | word chunks | **kept the idea**, rewritten to be page-scoped and sentence-aware |
| Retrieval | BM25 + dense + RRF, single corpus | **kept the algorithm**, moved behind an index service with per-owner filtering |
| Generation | grounded prompt + refusal | **kept**, added citation validation, streaming, prompt versioning, extractive labelling |
| Agents | 2 tools (calculator, clock), custom loop | **rebuilt**: 7 tools, JSON-schema validation, permission policy, risk levels, LangGraph, traces |
| Workflows | JSON checkpoints in memory | **rebuilt**: 6 tables, versioned drafts, version-bound approvals, checkpoints, runs |
| Persistence | `models.py` existed but **nothing used it** (in-process dict store) | **fixed**: every entity is now a real table; UUID keys; Alembic migration |
| Auth | one shared `X-API-Key`, optional | **replaced** with JWT + bcrypt + roles + per-user ownership (API key kept for automation) |
| Evaluation | retrieval metrics only | **extended** to the full metric set + gates + persisted runs |
| Observability | JSONL traces only | **extended** with an `llm_usage` table that every number is computed from |
| Frontend | 13 Streamlit pages, default look | **rebuilt** with a design-token system, 11 components, 11 service modules; all 13 pages wired to real endpoints |
| Tests | ~10 modules, thin coverage | **replaced/expanded** to 12 modules, 205 tests |
| Docs | 6 files | **rewritten and expanded** to 8 docs + README + INSTALL |
| Security issues | no auth on data, no ownership checks, no rate limit, no CORS policy, no secret redaction | all addressed (see §6) |

Bugs found in the original that are now fixed or made impossible: no user model despite
`owner_id` columns; workflow state only in memory; provider errors surfacing as generic 502s; no
duplicate-upload protection; scanned PDFs silently "indexed" empty.

---

## 2. Features completed

### LLM provider architecture (Phase 3)
* `app/llm/base.py` — HTTP, bounded retries with jitter and `Retry-After`, error translation, usage,
  cost, health check, SSE helpers.
* `app/llm/registry.py` — 9 `ProviderSpec` entries: endpoint, default model, model list, pricing,
  capability flags, env var, docs URL, notes.
* `app/llm/factory.py` — name → adapter; `LLMConfig` resolution; no key, no invention.
* `app/llm/providers/` — `openai_compatible.py` (shared), `gemini.py` (native `generateContent`),
  plus `groq`, `openai`, `sarvam`, `openrouter`, `together`, `cerebras`, `mistral`, `custom`.
* Per-vendor behaviour: `max_tokens` vs `max_completion_tokens`, `stream_options` support,
  `json_schema` vs `json_object`, extra headers (Sarvam subscription key, OpenRouter attribution),
  Gemini schema cleaning.
* Streaming with incremental tool-call assembly; structured outputs; tool calling.
* Keys from environment **or** the encrypted database row; never returned, never logged.

### RAG pipeline (Phase 4)
PDF validation → per-page extraction → cleaning → page-scoped chunking → embeddings (cached,
fingerprinted) → FAISS + BM25 indexes → hybrid retrieval → RRF → optional rerank → relevance floor
(+ lexical guard on weak embedders) → versioned prompt → provider → citation validation → answer
with sources. Refusal is deterministic when no evidence passes the floor, and **no model call is
made in that case**.

### Agentic AI (Phase 5)
`ToolPolicy` (permissions + max risk), `ApprovalGate` (high risk), registry with 7 tools, JSON-schema
argument validation, `LangGraph StateGraph` with an identical async fallback, iteration/retry limits,
full trace persisted in `agent_executions` + `tool_executions`.

### Workflows and approval
Draft generation (LLM or labelled heuristic), immutable versioned drafts, pending approvals,
approve → execute → tasks, reject with reason, revise (new version, approval voided), resume,
per-action checkpoints, run records. **Execution requires `approved_version == current_version`.**

### Database and security (Phase 6)
20 tables, UUID keys, foreign keys, indexes, Alembic migration, SQLite + PostgreSQL, pooling.
JWT + bcrypt + roles + ownership + rate limiting + CORS + security headers + redacted structured
logging + Fernet-encrypted provider keys.

### Frontend (Phase 7)
13 pages, design-token CSS with light/dark, 11 components, 11 service modules, streaming chat,
citation cards, trace timeline, gauges, real empty/error/loading states.

### Evaluation and observability (Phase 8)
16-case labelled dataset; Precision@K, Recall@K, MRR, hit rate, citation correctness, faithfulness,
answer relevance, context relevance, refusal accuracy, abstention; agent metrics; quality gates;
persisted runs. Usage/cost/latency/error metrics, provider breakdown, daily timeline, traces,
failures.

---

## 3. Files created

```
app/core/            config.py logging.py errors.py ids.py text.py security.py crypto.py rate_limit.py
app/db/              models.py database.py
app/schemas/         api.py
app/api/             deps.py middleware.py router.py routes/{health,auth,documents,chat,search,
                     agents,workflows,tools,evaluation,observability,settings_routes,activity}.py
app/services/        ingest.py documents.py knowledge_index.py conversations.py auth.py
                     llm_gateway.py provider_settings.py usage.py activity.py
app/llm/             base.py registry.py factory.py schemas.py providers/{openai_compatible,gemini,
                     groq,openai,sarvam,openrouter,together,cerebras,mistral,custom}.py
app/rag/             embeddings.py vector_store.py chunking.py retrieval.py prompts.py citations.py
                     generator.py
app/agents/          policy.py registry.py state.py graph.py runner.py
                     tools/{calculator,clock,search,summarizer,task_tools,workflow_tool}.py
app/workflows/       state.py orchestrator.py
app/evaluation/      metrics.py dataset.py runner.py
app/observability/   tracing.py
app/main.py
frontend/            app.py config.py requirements.txt
                     styles/{theme,components}.css
                     components/{styles,sidebar,header,states,metric_cards,status_badges,citations,
                                 chat_message,document_table,charts}.py
                     services/{api_client,auth,document,chat,search,agent,workflow,tool,eval,
                               health,settings}_service.py
                     pages/{overview,assistant,knowledge_base,search_explorer,agents,workflows,
                            approvals,tool_registry,activity,evaluations,observability,settings,
                            help_page}.py
                     utils/{formatters,session,error_handler,context}.py
tests/               conftest.py test_llm_providers.py test_ingestion.py test_retrieval.py test_rag.py
                     test_agents.py test_workflows.py test_api.py test_evaluation.py
                     test_security_observability.py test_frontend.py
alembic/             env.py script.py.mako versions/0001_initial_schema.py
scripts/             make_sample_pdf.py doctor.py switch_provider.py smoke.py
datasets/            eval_cases.jsonl (16 cases)
docs/                architecture.md api.md providers.md security.md deployment.md testing.md
                     limitations.md frontend.md
root                 README.md INSTALL.md requirements.txt .env.example .gitignore .dockerignore
                     Dockerfile frontend/Dockerfile compose.yaml Makefile pyproject.toml alembic.ini
                     .github/workflows/ci.yml
```

## 4. Files modified from the original project

`app/core/config.py` (extended), `app/core/security.py` (rewritten: JWT + bcrypt),
`app/db/models.py` (rewritten: 20 tables, UUIDs), `app/db/database.py` (rewritten: pooling, health),
`app/main.py` (rewritten: lifespan, middleware, OpenAPI security schemes), `app/rag/*` (replaced),
`app/agents/*` (replaced), `app/workflows/*` (replaced), `app/evaluation/*` (extended),
`app/observability/*` (replaced), `frontend/**` (rebuilt), `tests/**` (replaced), `README.md`,
`INSTALL.md`, `requirements.txt`, `.env.example`, `Dockerfile`, `compose.yaml`, `Makefile`,
`docs/*`. Everything else is new.

## 5. Dependencies

**Added:** `pydantic-settings`, `email-validator`, `alembic`, `psycopg2-binary`, `faiss-cpu`,
`PyJWT`, `bcrypt`, `cryptography`, `langgraph`, `pytest-asyncio`, `ruff`, `plotly`, `pandas`.
**Removed:** nothing — the original had no Ollama dependency, and none was introduced. The optional
`sentence-transformers` extra stays commented because torch is a 2 GB download.

## 6. Security work

bcrypt(12) with SHA-256 pre-hashing · HS256 JWT with type checking · roles (admin/user) ·
ownership enforced in services *and* inside retrieval · 404-not-403 for foreign resources ·
rate limiting with per-endpoint cost · CORS allowlist · security headers · structured logs with
credential redaction · Fernet-encrypted provider keys · upload validation (extension, magic bytes,
size, sanitised filename, duplicate hash) · AST-based arithmetic (no `eval`) · JSON-schema tool
argument validation · risk/approval gating · version-bound approvals · CI secret scan.

## 7. Verification performed (what was actually executed)

| Check | Command | Result |
|---|---|---|
| Lint | `ruff check app frontend tests scripts` | **All checks passed** |
| Full test suite | `pytest -q` | **205 passed** in 109 s |
| Provider adapters (mocked HTTP) | `pytest tests/test_llm_providers.py` | 19 passed |
| Ingestion + chunking | `pytest tests/test_ingestion.py` | 18 passed |
| Retrieval + vector store | `pytest tests/test_retrieval.py` | 24 passed |
| Grounded generation | `pytest tests/test_rag.py` | 15 passed |
| Agents + tools | `pytest tests/test_agents.py` | 35 passed |
| Workflows + approvals | `pytest tests/test_workflows.py` | 13 passed |
| API contract | `pytest tests/test_api.py` | 32 passed |
| Evaluation | `pytest tests/test_evaluation.py` | 22 passed |
| Security + observability | `pytest tests/test_security_observability.py` | 22 passed |
| Frontend against real backend | `pytest tests/test_frontend.py` | 14 passed (13 pages) |
| Migration | `alembic upgrade head` on an empty SQLite DB | 20 tables + `alembic_version` |
| Real ASGI server | `uvicorn` on a socket + `scripts/smoke.py` | 10/10 steps PASS |
| Doctor | `python scripts/doctor.py` | correct diagnosis of the 2 missing items |
| Provider switcher | `python scripts/switch_provider.py list` | 9 providers listed |

End-to-end flow executed over real HTTP with a scripted provider:

```
CHAT      mode=llm  citations=[('employee_handbook_2026.pdf', 1)]  usage=800/40 tokens
WORKFLOW  awaiting_approval → 0 tasks → approve → completed → 2 tasks, approved_version=1
EVAL      8 cases, recall@k=0.75, mrr=0.75, refusal_accuracy=0.75
GATES     failed: refusal_accuracy 0.750 < 0.800   ← the gate works and reports honestly
OBS       8 requests, 6,720 tokens, $0.004
ACTIVITY  user.registered, document.uploaded, document.indexed, chat.answered,
          workflow.created, workflow.approved, workflow.executed, evaluation.completed
```

## 8. LLM providers — verification status

| Provider | Adapter | Mocked-HTTP tests | Live call with a real key |
|---|---|---|---|
| Groq | ✅ | ✅ headers, model, `max_completion_tokens`, streaming, tools, errors | ⚠️ **not run — no key in this environment** |
| Gemini | ✅ native format | ✅ `generateContent`, `x-goog-api-key`, contents/parts, `usageMetadata` | ⚠️ not run |
| OpenAI | ✅ | ✅ tool serialisation, error mapping | ⚠️ not run |
| Sarvam | ✅ | ✅ both credential headers | ⚠️ not run |
| OpenRouter | ✅ | ✅ attribution headers | ⚠️ not run |
| Together | ✅ | ⚠️ not individually mocked (same base class) | ⚠️ not run |
| Cerebras | ✅ | ⚠️ same | ⚠️ not run |
| Mistral | ✅ | ⚠️ same | ⚠️ not run |
| Custom | ✅ | ✅ base-URL requirement enforced | ⚠️ not run |

**No provider was exercised against a live endpoint in this build.** All nine are verified at the
request-construction and response-parsing level with `httpx.MockTransport`. One command proves the
rest on your machine: `python scripts/doctor.py --test`, or Settings → Test connection.

## 9. Known limitations

See [docs/limitations.md](docs/limitations.md). The four that matter:

1. `sentence-transformers` could not be installed here (torch exceeded the build limits) — the
   hashing embedder is in use, labelled everywhere.
2. No live provider call was made by this build.
3. Faithfulness/relevance metrics are lexical proxies, named `*_overlap` for that reason.
4. Docker images were not built here (no daemon); CI builds them on every push.

## 10. Deployment readiness

| Item | State |
|---|---|
| Backend starts and serves | ✅ verified over a real socket |
| Frontend renders all 13 pages | ✅ verified headlessly against the live backend |
| Migrations | ✅ verified forward on an empty database |
| Dockerfiles + compose (Postgres, health checks, volumes, non-root) | ✅ written, built by CI |
| CI (lint, tests, migrations, live smoke, security scan, Docker build) | ✅ configured |
| `.env.example` complete, no secrets | ✅ |
| README / INSTALL / 8 docs | ✅ |
| Production guards (refuse to start without JWT secret, CORS, auth) | ✅ |

**Verdict:** ready to run and demo locally today; ready to deploy once you add a provider key, a
real `JWT_SECRET_KEY`, PostgreSQL, and TLS. The remaining gaps are environmental (torch, a live key,
a Docker daemon), not missing code — and each one is stated in the app itself.
