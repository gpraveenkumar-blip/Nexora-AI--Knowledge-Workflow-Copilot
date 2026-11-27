# NEXORA AI — Streamlit frontend image.
FROM python:3.12-slim

ARG PIP_DEFAULT_TIMEOUT=300
ARG PIP_RETRIES=10

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DEFAULT_TIMEOUT=${PIP_DEFAULT_TIMEOUT} \
    PIP_RETRIES=${PIP_RETRIES}

WORKDIR /app

RUN apt-get update \
 && apt-get install -y --no-install-recommends curl \
 && rm -rf /var/lib/apt/lists/*

COPY frontend/requirements.txt ./requirements.txt
RUN python -m pip install --no-cache-dir --timeout ${PIP_DEFAULT_TIMEOUT} --retries ${PIP_RETRIES} \
      -r requirements.txt

COPY frontend ./frontend
# Streamlit reads .streamlit/config.toml from the working directory.
COPY .streamlit ./.streamlit

RUN useradd --create-home --uid 10002 nexora && chown -R nexora:nexora /app
USER nexora

EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8501/_stcore/health || exit 1

CMD ["streamlit", "run", "frontend/app.py", "--server.port=8501", \
     "--server.address=0.0.0.0", "--server.headless=true"]
