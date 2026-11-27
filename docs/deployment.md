# Deployment

## 1. Docker Compose (recommended)

```bash
cp .env.example .env
# set JWT_SECRET_KEY and a provider key
docker compose up --build
```

Services: `db` (PostgreSQL 16), `backend` (FastAPI + Alembic on start), `frontend` (Streamlit).
The backend waits for the database health check; the frontend waits for the backend's health check.

| Service | URL | Health |
|---|---|---|
| backend | http://localhost:8000/docs | `/api/v1/ready` |
| frontend | http://localhost:8501 | `/_stcore/health` |
| database | localhost:5432 | `pg_isready` |

Data survives restarts in the `postgres_data` and `nexora_storage` volumes.
`docker compose down -v` removes them.

## 2. Environment reference

| Variable | Default | Notes |
|---|---|---|
| `ENVIRONMENT` | `development` | `production` enforces the startup checks |
| `DATABASE_URL` | `sqlite:///./nexora.db` | `postgresql+psycopg2://user:pass@host:5432/db` for PostgreSQL |
| `JWT_SECRET_KEY` | — | **required in production**, ≥ 32 chars |
| `AUTH_ENABLED` | `true` | must stay true in production |
| `CORS_ORIGINS` | `http://localhost:8501,…` | comma separated, no `*` in production |
| `RATE_LIMIT_PER_MINUTE` | `120` | per identity |
| `LLM_PROVIDER` | `groq` | one of the nine |
| `LLM_API_KEY` | — | or configure in the UI |
| `LLM_MODEL` | provider default | |
| `LLM_BASE_URL` | — | required for `custom` |
| `MAX_OUTPUT_TOKENS` | `1500` | |
| `REQUEST_TIMEOUT` | `60` | seconds |
| `LLM_MAX_RETRIES` | `3` | |
| `ALLOW_EXTRACTIVE_FALLBACK` | `true` | **set `false` in production** to refuse instead |
| `EMBEDDING_PROVIDER` | `auto` | `sentence_transformers` / `openai` / `hashing` |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | `220` / `40` | words |
| `RETRIEVAL_TOP_K` / `FINAL_TOP_K` | `20` / `4` | |
| `ENABLE_RERANKER` | `false` | |
| `MIN_SCORE` | `0.25` | relevance floor |
| `AGENT_MAX_ITERATIONS` | `6` | |
| `USE_LANGGRAPH` | `true` | |
| `MAX_UPLOAD_MB` | `20` | |
| `STORAGE_DIR` | `storage` | must be writable and persistent |
| `BOOTSTRAP_ADMIN_EMAIL` / `_PASSWORD` | — | creates the first admin |
| `APP_API_KEY` | — | optional `X-API-Key` for automation |
| `ENABLE_OPENTELEMETRY` | `false` | |

## 3. Production checklist

- [ ] `ENVIRONMENT=production`
- [ ] `JWT_SECRET_KEY` set to a random 48+ character value, stored in a secret manager
- [ ] `ALLOW_EXTRACTIVE_FALLBACK=false` (refuse rather than answer extractively)
- [ ] `CORS_ORIGINS` lists only your real frontend origin
- [ ] PostgreSQL with a managed backup, and `alembic upgrade head` in the release step
- [ ] `storage/` on a persistent volume with a backup policy
- [ ] TLS terminated at a reverse proxy; HSTS is sent automatically
- [ ] Rate limiting also enforced at the ingress
- [ ] `BOOTSTRAP_ADMIN_PASSWORD` removed after the first login
- [ ] Logs shipped somewhere durable (they are JSON lines on stdout)
- [ ] `GET /api/v1/ready` wired to your load balancer's health check

## 4. Standalone backend behind nginx

```nginx
server {
    listen 443 ssl http2;
    server_name api.example.com;

    client_max_body_size 25M;          # must exceed MAX_UPLOAD_MB

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    location /api/v1/chat/stream {
        proxy_pass http://127.0.0.1:8000;
        proxy_buffering off;            # required for server-sent events
        proxy_read_timeout 300s;
    }
}
```

Run the backend under a supervisor that restarts it:

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 2
```

`--workers 2` is safe: all shared state is in the database. Note that each worker keeps its own
in-process index cache and rate limiter.

## 5. Streamlit Community Cloud

1. Push the repository to GitHub.
2. Create an app pointing at `frontend/app.py`.
3. In **Settings → Secrets**, add:

```toml
API_URL = "https://your-backend.example.com/api/v1"
```

4. Deploy the backend separately (Render, Railway, Fly.io, a VPS). Streamlit Cloud cannot host the
   API, the database or persistent uploads.

## 6. PostgreSQL setup

```bash
psql -U postgres -c "CREATE DATABASE nexora;"
psql -U postgres -c "CREATE USER nexora WITH PASSWORD 'change-me';"
psql -U postgres -c "GRANT ALL PRIVILEGES ON DATABASE nexora TO nexora;"
```

```ini
DATABASE_URL=postgresql+psycopg2://nexora:change-me@localhost:5432/nexora
```

```bash
alembic upgrade head
```

Verify with `GET /api/v1/health` → `components.database.dialect == "postgresql"`.
`init_db()` also exists for local convenience, but migrations are the supported path on PostgreSQL.

## 7. Persistent storage

| Path | Contents | Backup |
|---|---|---|
| `storage/uploads/` | uploaded PDFs (UUID names) | yes |
| `storage/index/` | FAISS index + metadata | no — rebuildable |
| `storage/cache/embeddings/` | embedding cache | no — rebuildable |
| `storage/traces/` | JSONL traces | optional |

Losing the index is harmless: it is rebuilt from the database on startup. Losing `uploads/` means
documents cannot be re-indexed (their text lives in `document_pages`, so answers still work, but
re-indexing requires re-upload).

## 8. Scaling notes

* Multiple API replicas: fine. Each builds its own index from the database.
* Large corpora: swap `VectorStore` for pgvector or Qdrant — the interface is `build`, `search`,
  `save`, `load`, `__len__`.
* Long workflows: `workflow_checkpoints` records enough to resume; move execution to a worker queue
  if a request should not wait for it.
* Cost control: set `MAX_OUTPUT_TOKENS`, prefer cheaper models, watch the Observability page.
