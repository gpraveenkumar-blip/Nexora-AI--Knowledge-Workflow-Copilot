# NEXORA AI — developer shortcuts.
# Windows users: run these from Git Bash, or use the PowerShell commands in INSTALL.md.

PYTHON ?= python

.PHONY: help install install-frontend dev api ui test lint format migrate migration \
        sample clean docker docker-down

help:
	@echo "install          install backend + test dependencies"
	@echo "install-frontend install Streamlit frontend dependencies"
	@echo "api              run the FastAPI backend on :8000"
	@echo "ui               run the Streamlit frontend on :8501"
	@echo "test             run the whole pytest suite"
	@echo "lint             ruff check"
	@echo "format           ruff format"
	@echo "migrate          alembic upgrade head"
	@echo "migration        alembic revision --autogenerate -m \"message\""
	@echo "sample           generate the sample PDFs into ./samples"
	@echo "docker           docker compose up --build"
	@echo "clean            remove caches and the local database"

install:
	$(PYTHON) -m pip install --upgrade pip
	$(PYTHON) -m pip install -r requirements.txt

install-frontend:
	$(PYTHON) -m pip install -r frontend/requirements.txt

api:
	uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

ui:
	streamlit run frontend/app.py

test:
	$(PYTHON) -m pytest -q

lint:
	ruff check app frontend tests scripts

format:
	ruff format app frontend tests scripts
	ruff check --fix app frontend tests scripts

migrate:
	alembic upgrade head

migration:
	alembic revision --autogenerate -m "$(m)"

sample:
	$(PYTHON) scripts/make_sample_pdf.py

docker:
	docker compose up --build

docker-down:
	docker compose down -v

clean:
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	rm -rf .pytest_cache .ruff_cache
	rm -f nexora.db copilot.db
