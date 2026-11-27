"""Frontend configuration.

The frontend is a pure client: it holds a JWT and talks to the FastAPI backend.
It never talks to an LLM provider directly and never sees a provider key.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
ROOT_DIR = ROOT  # the frontend package root, e.g. /app/frontend
load_dotenv(ROOT.parent / ".env")

API_BASE_URL = os.getenv("API_URL", "http://127.0.0.1:8000/api/v1").rstrip("/")
APP_NAME = "NEXORA AI"
APP_TAGLINE = "Intelligent Knowledge & Workflow Copilot"
REQUEST_TIMEOUT = float(os.getenv("FRONTEND_TIMEOUT", "120"))

PAGE_TITLES = [
    "Overview",
    "AI Assistant",
    "Knowledge Base",
    "Search Explorer",
    "AI Agents",
    "Workflows",
    "Approvals",
    "Tool Registry",
    "Activity History",
    "Evaluations",
    "Observability",
    "Settings",
    "Help & Documentation",
]

STYLES_DIR = ROOT / "styles"
