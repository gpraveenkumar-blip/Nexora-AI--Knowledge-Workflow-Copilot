# Testing

```bash
pytest -q                                   # the whole suite
pytest tests/test_llm_providers.py -q       # one module
pytest -q -k "workflow and approval"        # by name
ruff check app frontend tests scripts       # lint
```

205 tests, ~2.5 minutes, **no network and no paid keys**. Provider calls are mocked at the HTTP
layer with `httpx.MockTransport`; the database is a temporary SQLite file.

## What each module covers

| Module | Tests | Focus |
|---|---|---|
| `test_llm_providers.py` | 19 | headers per vendor, payload shape, Gemini native format, tool serialisation, 401/429/404/5xx/timeout/empty mapping, retries, SSE streaming, tool-call fragment assembly, cost estimation |
| `test_ingestion.py` | 18 | extension/magic-byte/size validation, filename sanitising, per-page extraction, scanned-page detection, OCR absence, text cleaning, chunking invariants (page preservation, sequential indices, overlap, no cross-page chunks) |
| `test_retrieval.py` | 24 | embedding determinism and normalisation, dimension validation, cache hits, FAISS **and** NumPy backends, persistence, stale-fingerprint rejection, BM25 ranking and filters, RRF ordering, hybrid component scores, relevance floor, lexical guard, reranking, context/citation construction |
| `test_rag.py` | 15 | citation parsing and invalid-marker detection, owner scoping, grounded answer with citations, prompt contents (numbered evidence + refusal rule), model refusal passthrough, invalid citation reporting, extractive fallback labelling, configuration error when no provider and no fallback, streaming frame order |
| `test_agents.py` | 35 | calculator safety (injection, `eval`, division by zero, exponent bound), schema validation, permission denial, approval gate, unknown tool handling, real task/workflow creation, tool-then-answer loop, iteration limit, model error capture, execution persistence |
| `test_workflows.py` | 13 | state machine, draft creation without side effects, approve→execute→tasks, rejection requiring a reason, double approval, revision creating v2 and voiding approval, **stale approved version blocked**, cross-user denial, resume, checkpoints, heuristic draft labelling |
| `test_api.py` | 32 | health without secrets, OpenAPI completeness, registration/login/refresh, weak password, duplicate email, 401s, protected endpoints, upload validation, duplicate upload, document roundtrip, cross-user isolation, chat with citations, refusal, conversation CRUD, search explorer, agent 503, tool registry, workflow approval over HTTP, provider key masking, RAG validation, evaluation report, observability, activity feed, overview arithmetic |
| `test_evaluation.py` | 22 | every metric's definition, gate failures, dataset validation, runner with injected answers, error recording, report shape, agent metrics |
| `test_security_observability.py` | 22 | bcrypt roundtrip, long-password handling, token types, tampering, masking, Fernet roundtrip, log redaction, usage aggregation, timeline buckets, trace/span writing, error recording |
| `test_frontend.py` | 14 | every Streamlit page executed headlessly against a real backend through a routed HTTP client — no page raises, key content renders |

## Deliberate choices

**Mocks at the HTTP boundary, not at the adapter.** Patching `httpx` means the adapter's own
request building, header logic, streaming parser and error mapping are all exercised. Patching
`provider.chat` would test nothing.

**No paid API in the suite.** A test that needs a key is a test that fails on someone else's
machine. Live checks live in `scripts/doctor.py --test` and the Settings page.

**Assertions on behaviour, not snapshots.** Tests check that an unanswerable question produces no
model call, that approval is void after revision, that another user gets 404 — the invariants that
matter, not string equality.

**The frontend is tested against the real backend.** `AppTest` runs the actual page code while the
HTTP client is routed into a FastAPI `TestClient`. That catches renamed fields and broken pages,
which is exactly what a demo breaks on.

## Not covered (and why)

| Area | Reason | How to verify |
|---|---|---|
| Real provider calls | needs a key and spends money | `python scripts/doctor.py --test` |
| sentence-transformers path | torch exceeds this build environment | install it; `/health` shows `sentence-transformers`; `test_retrieval.py` covers the interface with fakes |
| OCR path | needs the Tesseract binary | install `pymupdf pytesseract pillow` and upload a scan |
| PostgreSQL | the suite uses SQLite | run `alembic upgrade head` against Postgres and re-run the API tests with `DATABASE_URL` set |
| Docker images | needs a Docker daemon | CI builds both images on every push |
| Load / soak | out of scope for this build | k6 or locust against `/chat/ask` |
