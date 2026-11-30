# NEXORA AI — backend image.
# Multi-stage so the runtime layer carries no build tooling.
FROM python:3.12-slim AS base

ARG PIP_DEFAULT_TIMEOUT=300
ARG PIP_RETRIES=10
# Set to false for a ~400 MB image that runs on the hashing embedder (demo).
# true installs CPU PyTorch for sentence-transformers embeddings (production).
ARG INSTALL_EMBEDDER=true

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DEFAULT_TIMEOUT=${PIP_DEFAULT_TIMEOUT} \
    PIP_RETRIES=${PIP_RETRIES}

WORKDIR /app

# libpq for PostgreSQL, curl for the health check
RUN apt-get update \
 && apt-get install -y --no-install-recommends libpq5 curl \
 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .

# Install CPU-only PyTorch first to avoid multi-GB CUDA wheels timing out,
# then install backend dependencies with higher timeout and retry limits.
RUN python -m pip install --upgrade pip --timeout ${PIP_DEFAULT_TIMEOUT} --retries ${PIP_RETRIES} \
 && if [ "$INSTALL_EMBEDDER" = "true" ]; then \
      python -m pip install --no-cache-dir --timeout ${PIP_DEFAULT_TIMEOUT} --retries ${PIP_RETRIES} \
        --index-url https://download.pytorch.org/whl/cpu torch ; \
    fi \
 && python -m pip install --no-cache-dir --timeout ${PIP_DEFAULT_TIMEOUT} --retries ${PIP_RETRIES} \
      -r requirements.txt

COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./
COPY datasets ./datasets
COPY scripts ./scripts
COPY docs ./docs

# Run as a non-root user; the storage volume must be writable by it.
RUN useradd --create-home --uid 10001 nexora \
 && mkdir -p storage/uploads storage/index storage/traces \
             storage/cache/embeddings \
             storage/cache/huggingface \
 && chown -R nexora:nexora /app
USER nexora

ENV STORAGE_DIR=/app/storage \
    UPLOAD_DIR=/app/storage/uploads \
    INDEX_DIR=/app/storage/index \
    TRACE_DIR=/app/storage/traces \
    EMBEDDING_CACHE_DIR=/app/storage/cache/embeddings \
    HF_HOME=/app/storage/cache/huggingface \
    SENTENCE_TRANSFORMERS_HOME=/app/storage/cache/huggingface \
    HF_HUB_CACHE=/app/storage/cache/huggingface/hub \
    ENVIRONMENT=production

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=5 \
  CMD curl -fsS http://127.0.0.1:8000/api/v1/ready || exit 1

# Migrations first, then the server. A failed migration stops the container
# instead of serving against a half-built schema.
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1"]
