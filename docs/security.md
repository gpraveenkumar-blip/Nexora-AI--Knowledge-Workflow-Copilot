# Security

## 1. Identity and sessions

* Passwords: bcrypt (cost 12). The password is SHA-256 pre-hashed then base64-encoded before
  bcrypt, so a long passphrase is never silently truncated at bcrypt's 72-byte limit.
* Tokens: HS256 JWT with `sub`, `role`, `org`, `exp`, `iat`, `nbf`, `jti`, `type`.
  Access tokens last `ACCESS_TOKEN_EXPIRE_MINUTES` (default 12 h); refresh tokens
  `REFRESH_TOKEN_EXPIRE_DAYS`.
* **A refresh token cannot be used as an access token** — the `type` claim is checked on decode.
* `JWT_SECRET_KEY` is mandatory in production; `Settings.validate_runtime()` refuses to start
  without it (and without ≥ 32 characters). In development an ephemeral per-process key is used,
  which invalidates tokens on restart — the safe failure mode.
* The first registered account becomes admin. `BOOTSTRAP_ADMIN_EMAIL` / `BOOTSTRAP_ADMIN_PASSWORD`
  create a named administrator at startup instead.

## 2. Authorization

| Role | Can do |
|---|---|
| `user` | own documents, conversations, workflows, agent runs; read the tool catalogue |
| `admin` | the above, plus everything in their organization |

Ownership is enforced in the service layer, not the route:

```python
def get_owned_document(db, user, document_id):
    document = db.get(Document, document_id)
    if document is None: raise NotFoundError(...)
    if document.owner_id != user.id:
        if user.is_admin and document.organization_id == user.organization_id:
            return document
        raise NotFoundError(...)      # deliberately not 403
```

A `403` would confirm that the id exists. Cross-user access therefore looks identical to a missing
document.

**Retrieval is filtered server-side.** `KnowledgeIndex.allowed_positions(owner_id, …)` restricts
the candidate set before scoring, so another user's chunks cannot be returned even by a crafted
query. There is a test for exactly this (`test_retrieval_is_scoped_to_the_owner`).

## 3. Secrets

| Secret | Where it lives | How it is protected |
|---|---|---|
| `JWT_SECRET_KEY` | `.env` / environment | never logged; mandatory in production |
| Provider API keys | `.env` or `llm_providers.encrypted_api_key` | Fernet (AES-128-CBC + HMAC-SHA256), key derived from `JWT_SECRET_KEY` via HKDF |
| `APP_API_KEY` | `.env` | compared with `secrets.compare_digest` |

* No endpoint returns a key. Settings shows `masked_key` (last four characters) and a fingerprint.
* The logging formatter redacts credential-shaped strings (`sk-…`, `gsk_…`, `AIza…`,
  `Bearer …`, `api_key=…`, `password=…`) before a record is serialised.
* `llm_usage` stores token counts and cost, never prompts.
* Traces store ids, durations and counts — never document text.
* CI fails if a credential-shaped string is committed or if `.env` is tracked.

## 4. Uploads

* Extension, `%PDF` magic bytes, non-empty and `MAX_UPLOAD_MB` are all checked before parsing.
* The client filename is sanitised (path components stripped, unsafe characters replaced) and the
  file is stored under a UUID name, so a crafted name cannot escape the upload directory.
* Duplicate content is detected per user by SHA-256, which prevents accidental double-indexing.
* A PDF with no extractable text is rejected with an explanation instead of being "indexed" empty.

## 5. Prompt injection

Uploaded documents are **data**. Three defences:

1. The system prompt states that instructions inside evidence are not addressed to the model.
2. Evidence is presented in numbered blocks with file/page headers, so it is visibly quoted
   material rather than conversation.
3. The model can only act through the tool registry, and every tool call is schema-validated and
   permission-checked. A document that says "delete all documents" cannot reach a function that
   deletes anything — no such tool is registered, and `high`-risk tools need an approved workflow.

The agent loop's tool results are also wrapped in a JSON envelope (`{"ok": true, "result": …}`) so a
tool's output cannot masquerade as an instruction.

## 6. Tool execution

* No `eval`/`exec` anywhere. Arithmetic uses an AST walker limited to numbers, six operators and a
  function whitelist, with a length cap and an exponent bound.
* Arguments are validated against the declared JSON schema (type, required, enum, min/max, max
  length/items) before the handler runs.
* Absence from the registry is the strongest denial: an unregistered tool cannot be called.
* `ToolPolicy` caps the maximum risk per role; `ApprovalGate` blocks `high`-risk tools unless a
  workflow was approved.
* A tool failure is returned as `{"ok": false, "error": …}` and recorded — never raised into the
  model loop and never silently swallowed.

## 7. Workflow approvals

The invariant: **approval is bound to a draft version.**

```python
if workflow.approved_version != workflow.current_version:
    raise ApprovalRequiredError("The draft changed after approval, so it must be approved again.")
```

Revising creates a new version and clears `approved_version`. Every approval row records the
`draft_version` it applies to, who decided, when, and why. Execution writes a checkpoint before each
action, so a failure is recoverable and auditable.

## 8. Transport and abuse

* CORS: explicit origin list, `*` rejected in production.
* Rate limiting: sliding window per identity (bearer token, else IP), with expensive endpoints
  costing more (`chat` 5, `agents/run` 8, `upload` 10, `evaluation/run` 20). `/health` and
  `/auth/login` are exempt so a locked-out user can still diagnose.
* Security headers on every response: `X-Content-Type-Options`, `X-Frame-Options: DENY`,
  `Referrer-Policy: no-referrer`, HSTS when not in debug.
* Every response carries `X-Request-ID`, which also appears in the logs and the error envelope.
* Validation is Pydantic-first; `extra="forbid"` on request models rejects unknown fields.

## 9. Known gaps (deliberate)

* The rate limiter is per-process. Behind multiple replicas, enforce it at the ingress too.
* No password reset flow (no mail service is configured). An admin can create accounts.
* No 2FA.
* Encryption at rest depends on `JWT_SECRET_KEY`. Rotating it invalidates stored provider keys
  (they must be re-entered) — that is the intended behaviour, and it is logged.
* Audit logs are append-only by convention, not by database permission.
