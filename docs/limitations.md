# Known limitations

Written down on purpose. Anything here is a gap between "what this project claims" and "what it
does", and it is stated rather than hidden behind a green checkmark.

## Environment-bound (verified as blocked here, code path present)

**1. `sentence-transformers` embeddings are not verified in this build.**
Installing torch exceeds the build environment's limits (two attempts timed out). The adapter,
batching, cache and dimension validation are implemented and unit-tested with a fake encoder, and
`EMBEDDING_PROVIDER=sentence_transformers` selects it — but no transformer embedding has been
produced in this environment. Until it is installed, retrieval runs on the deterministic hashing
embedder, which is reported in `/health` and in the UI as `hashing-fallback`, and which needs the
extra lexical guard in `select_evidence` to refuse reliably.

*To verify:* `pip install sentence-transformers`, set `EMBEDDING_PROVIDER=sentence_transformers`,
restart, check `/health` → `components.embeddings.provider`, then re-index.

**2. No live provider call was made by the test suite.**
All nine adapters are tested against `httpx.MockTransport` with the real request-building and
response-parsing code. What is *not* proven here is that a given vendor accepts today's payload.
`python scripts/doctor.py --test` or Settings → Test connection proves it in one call with your key.

## Heuristic where a model would be better

**3. Faithfulness and answer relevance are lexical proxies.**
`faithfulness_overlap` and `answer_relevance_overlap` measure token overlap between the answer and
the cited evidence / expected answer. They are cheap, deterministic and honest — and named so they
cannot be mistaken for an LLM judgement. The optional LLM judge (`use_llm_judge=true`) is wired into
the request model but its async pass is not enabled; treat judge-based scoring as future work.

**4. The fallback reranker is lexical.**
When `sentence-transformers` is absent, `rerank()` uses overlap plus a length-density term and
reports itself as `lexical-overlap-fallback`. With a cross-encoder installed it uses
`cross-encoder/ms-marco-MiniLM-L-6-v2`.

**5. Citation correctness is measured against labelled pages.**
A citation is "correct" when its `(filename, page)` appears in the case's `relevant_pages`. That is
a fair test of citation targeting, but it cannot detect a citation that points at a relevant page
for the wrong sentence.

## Product scope

**6. No external side effects at all.**
There is no email sending, no Slack message, no payment, no third-party write. Tools classified
`high` risk are gated behind `ApprovalGate` and none are shipped. The approval machinery is real and
tested, but it currently executes internal, reversible writes (tasks, workflow records). Adding an
external action means adding a tool with `risk_level="high"` and `requires_approval=True`.

**7. Indexing is synchronous.**
Upload returns after extraction, chunking and embedding complete. That is honest and simple at this
corpus size; at thousands of documents it should move to a queue with a job status endpoint.

**8. One organization by default.**
`organization_id` exists on every relevant table and admins are scoped to their organization, but
there is no UI for creating organizations or inviting users. Registration joins the default
organization.

**9. No password reset or 2FA.**
No mail service is configured, so a reset flow would be theatre. An admin can create accounts.

**10. Conversation history sent to the model is truncated to the last 6 turns.**
A deliberate token-cost trade-off; it is a constant in `rag/generator.py`, not a hidden behaviour.

**16. Default model ids are checked against the vendor's deprecation page, not by a call.**
On 2026-11-27 every provider default was replaced because the previous id was retired or had an
announced shutdown date (groq `llama-3.3-70b-versatile`, gemini `gemini-2.0-flash`, openai
`gpt-4o-mini`, sarvam `sarvam-m`, together `Llama-3.3-70B-Instruct-Turbo`, cerebras
`llama3.1-8b`). Vendors retire models without notice periods this project controls, so a default
can go stale again; `python scripts/doctor.py --test` proves the active one with your key, and the
model id is editable in Settings → LLM configuration without a redeploy.

**17. Voice input depends on the browser, and the microphone was not exercised here.**
The voice bar is a real component (`components/voice_component/`) using `SpeechRecognition`, which
Chrome, Edge and Safari provide and Firefox does not (Firefox gets the `Audio clip` →
`/voice/transcribe` fallback). A sandbox has no microphone and no speech service, so what is
verified here is the full round trip with a synthetic transcript
(`window.__nxVoiceEmit`): transcript → question → grounded answer in text → answer handed to
`speechSynthesis`. Recognition accuracy, permission prompts and the spoken voice itself must be
checked in a real browser.

**18. Visual verification is done with computed styles, not screenshots of your machine.**
Headless Chromium in this sandbox renders the real app against a real backend, so layout and
colour are checked by measuring computed styles and WCAG contrast on every visible text node and
every input/textarea value (0 low-contrast elements in light and dark). Fonts, OS scaling and
browser extensions on your machine can still differ.

## Operational

**11. The rate limiter is per-process.**
Correct for one instance; with several replicas, enforce the same policy at the ingress.

**12. The vector index is per-process and rebuilt from the database on startup.**
Correct and cheap at this scale. A shared index (pgvector, Qdrant) is the next step; the
`VectorStore` interface is five methods.

**13. Encryption at rest is only as strong as `JWT_SECRET_KEY`.**
Provider keys are Fernet-encrypted with a key derived from it via HKDF. Rotating it makes stored
keys unreadable (they must be re-entered) — the intended, logged behaviour. A production deployment
should back this with a KMS.

**14. PostgreSQL is supported but the suite runs on SQLite.**
The models use a portable `GUID` type and Alembic renders a PostgreSQL-safe migration, but the
API tests execute against SQLite. Running `alembic upgrade head` on Postgres and re-running the
suite with `DATABASE_URL` set is the verification step.

**15. Docker images are built by CI but were not built in this environment.**
No Docker daemon is available here. The Dockerfiles and compose file are complete and CI builds
both images on every push.

## What is *not* a limitation

* No Ollama, no local generative model, no `eval` on model output, no hardcoded keys, no fabricated
  metrics, no placeholder pages. Where a component is degraded, `/health` and the UI say so.
