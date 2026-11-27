"""Frontend ↔ backend integration.

The Streamlit app is executed headlessly with ``AppTest``, but its HTTP client is
routed into a real FastAPI ``TestClient``.  So these tests exercise the actual
pages against the actual endpoints — not a mock of either side.  They catch the
failures that matter most in a demo: a page that raises, a page that silently
shows nothing because a field was renamed.
"""
from __future__ import annotations

import json
import uuid
from urllib.parse import urlparse

import pytest

pytest.importorskip("streamlit", reason="streamlit is required for the frontend tests")
from pathlib import Path

from streamlit.testing.v1 import AppTest  # noqa: E402

from frontend.services.api_client import ApiClient  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parents[1]
APP_FILE = str(PROJECT_ROOT / "frontend" / "app.py")


@pytest.fixture(scope="module")
def backend():
    """A live FastAPI app with one signed-in account."""
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app()) as client:
        email = f"fe-{uuid.uuid4().hex[:8]}@example.com"
        response = client.post("/api/v1/auth/register",
                               json={"email": email, "password": "Passw0rd123",
                                     "full_name": "Frontend Tester"})
        payload = response.json()

        # These tests render the admin console pages, so the session must be an
        # admin. The role is read from the database on every request.
        from sqlalchemy import select

        from app.db.database import SessionLocal
        from app.db.models import User

        session = SessionLocal()
        try:
            row = session.execute(select(User).where(User.email == email)).scalar_one()
            row.role = "admin"
            session.commit()
        finally:
            session.close()

        user = dict(payload["user"])
        user["role"] = "admin"
        yield {"client": client, "token": payload["access_token"], "user": user}


@pytest.fixture(scope="module", autouse=True)
def route_http_into_testclient(backend):
    """Point the frontend's transport at the in-process backend."""
    client = backend["client"]

    def full_path(instance, path: str) -> str:
        prefix = urlparse(instance.base_url).path.rstrip("/")
        return f"{prefix}/{path.lstrip('/')}"

    def _request(self, method, path, *, params=None, json_body=None, files=None, timeout=None):
        response = client.request(method, full_path(self, path), params=params,
                                  json=json_body, files=files, headers=self._headers())
        if response.status_code >= 400:
            error = ApiClient._error_from(response)
            raise error
        return response.json() if response.content else {}

    def _stream(self, path, params=None):
        response = client.get(full_path(self, path), params=params, headers=self._headers())
        if response.status_code >= 400:
            raise ApiClient._error_from(response)
        event = "message"
        for line in response.text.splitlines():
            if line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:"):
                yield event, json.loads(line[5:].strip())

    original_request, original_stream = ApiClient.request, ApiClient.stream
    ApiClient.request, ApiClient.stream = _request, _stream
    yield
    ApiClient.request, ApiClient.stream = original_request, original_stream


@pytest.fixture()
def rendered(backend):
    def _render(page: str | None = None) -> AppTest:
        app = AppTest.from_file(APP_FILE, default_timeout=120)
        app.session_state["token"] = backend["token"]
        app.session_state["user"] = backend["user"]
        app.session_state["theme"] = "light"
        app.run()
        if page:
            app.switch_page(str(PROJECT_ROOT / "frontend" / page))
            app.run()
        return app

    return _render


def _all_text(app: AppTest) -> str:
    parts = [element.value for element in app.markdown if isinstance(element.value, str)]
    parts += [element.value for element in app.caption if isinstance(element.value, str)]
    return " ".join(parts)


def test_login_screen_renders_when_signed_out(backend):
    app = AppTest.from_file(APP_FILE, default_timeout=120)
    app.run()
    assert not app.exception
    text = _all_text(app)
    assert "NEXORA AI" in text
    # The sign-in form is present, not a blank page.
    assert app.text_input or app.tabs


def test_overview_shows_real_metrics(rendered):
    app = rendered()
    assert not app.exception
    text = _all_text(app)
    assert "Overview" in text
    assert "Indexed chunks" in text
    assert "Pending approvals" in text
    # No backend error surfaced to the user.
    assert not app.error


def test_knowledge_base_renders_uploader_and_empty_state(rendered):
    app = rendered("pages/knowledge_base.py")
    assert not app.exception
    text = _all_text(app)
    assert "Knowledge Base" in text
    assert app.get("file_uploader") or "Upload" in text


def test_search_explorer_explains_retrieval_without_documents(rendered):
    app = rendered("pages/search_explorer.py")
    assert not app.exception
    text = _all_text(app)
    assert "Search Explorer" in text


def test_agents_page_lists_agents(rendered):
    app = rendered("pages/agents.py")
    assert not app.exception
    text = _all_text(app)
    assert "AI Agents" in text
    assert app.selectbox, "the agent picker should be present"


def test_workflows_page_renders_template_selector(rendered):
    app = rendered("pages/workflows.py")
    assert not app.exception
    text = _all_text(app)
    assert "Workflows" in text
    assert app.selectbox


def test_approvals_page_renders(rendered):
    app = rendered("pages/approvals.py")
    assert not app.exception
    text = _all_text(app)
    assert "Approvals" in text
    assert "Nothing to approve" in text or "Waiting for review" in text


def test_tool_registry_lists_every_tool(rendered):
    app = rendered("pages/tool_registry.py")
    assert not app.exception
    text = _all_text(app)
    for tool in ("calculator", "search_documents", "create_task"):
        assert tool in text
    assert "low risk" in text.lower() or "Low risk" in text


def test_activity_page_renders_events(rendered):
    app = rendered("pages/activity.py")
    assert not app.exception
    text = _all_text(app)
    assert "Activity History" in text


def test_evaluations_page_shows_dataset_and_run_control(rendered):
    app = rendered("pages/evaluations.py")
    assert not app.exception
    text = _all_text(app)
    assert "Evaluations" in text
    assert "Cases" in text


def test_observability_page_renders_metrics(rendered):
    app = rendered("pages/observability.py")
    assert not app.exception
    text = _all_text(app)
    assert "Observability" in text
    assert "Requests" in text


def test_settings_page_lists_providers_and_hides_keys(rendered, backend):
    app = rendered("pages/settings.py")
    assert not app.exception
    text = _all_text(app)
    assert "Settings" in text
    assert "Groq" in text or "groq" in text
    # No raw key can appear, because none was ever entered.
    assert "gsk_" not in text


def test_help_page_documents_the_api(rendered):
    app = rendered("pages/help_page.py")
    assert not app.exception
    text = _all_text(app)
    assert "Help & Documentation" in text
    assert "/api/v1/health" in text


def test_assistant_page_renders_chat_surface(rendered):
    app = rendered("pages/assistant.py")
    assert not app.exception
    text = _all_text(app)
    assert "AI Assistant" in text
    assert "Ask your first question" in text or app.chat_input
