"""API contract tests: authentication, authorization, validation, real payloads.

Every test here goes through HTTP, so it exercises routing, dependencies, Pydantic
validation, the service layer and the database together.  Model calls are mocked.
"""
from __future__ import annotations

import io


def make_pdf(lines: list[str]) -> bytes:
    import pymupdf

    document = pymupdf.open()
    page = document.new_page()
    y = 72
    for line in lines:
        page.insert_text((72, y), line, fontsize=11)
        y += 18
    buffer = io.BytesIO()
    document.save(buffer)
    document.close()
    return buffer.getvalue()


PDF_BYTES = make_pdf([
    "Annual leave entitlement is 24 days per calendar year.",
    "Up to 10 unused days may be carried over to the following year.",
])


# ------------------------------------------------------------------ health
def test_health_reports_capabilities_without_secrets(api_client):
    response = api_client.get("/api/v1/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] in {"ok", "degraded"}
    assert "database" in payload["components"]
    assert "llm" in payload["components"]
    body = response.text
    assert "test-key-not-a-real-credential" not in body
    assert payload["components"]["llm"].get("masked_key", "") != "test-key-not-a-real-credential"


def test_ready_returns_200_when_the_database_answers(api_client):
    response = api_client.get("/api/v1/ready")
    assert response.status_code == 200
    assert response.json()["ready"] is True


def test_openapi_document_is_served(api_client):
    schema = api_client.get("/openapi.json").json()
    paths = schema["paths"]
    for required in ("/api/v1/health", "/api/v1/documents/upload", "/api/v1/chat/ask",
                     "/api/v1/agents/run", "/api/v1/workflows", "/api/v1/tools",
                     "/api/v1/evaluation/report", "/api/v1/observability/metrics",
                     "/api/v1/settings/providers"):
        assert required in paths, f"{required} is missing from the API"


# -------------------------------------------------------------------- auth
def test_registration_returns_tokens_and_a_profile(api_client):
    response = api_client.post("/api/v1/auth/register", json={
        "email": "new.user@example.com", "password": "StrongPassword123", "full_name": "New User",
    })
    assert response.status_code == 201
    payload = response.json()
    assert payload["token_type"] == "bearer"
    assert payload["access_token"] and payload["refresh_token"]
    assert payload["user"]["email"] == "new.user@example.com"


def test_weak_password_is_rejected(api_client):
    response = api_client.post("/api/v1/auth/register", json={
        "email": "weak@example.com", "password": "12345678",
    })
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_duplicate_registration_is_a_conflict(api_client):
    payload = {"email": "dupe@example.com", "password": "StrongPassword123"}
    assert api_client.post("/api/v1/auth/register", json=payload).status_code == 201
    second = api_client.post("/api/v1/auth/register", json=payload)
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "conflict"


def test_login_with_wrong_password_is_401(api_client, auth_headers):
    me = api_client.get("/api/v1/auth/me", headers=auth_headers).json()
    response = api_client.post("/api/v1/auth/login",
                               json={"email": me["email"], "password": "WrongPassword1"})
    assert response.status_code == 401
    assert "Incorrect email or password" in response.json()["error"]["message"]


def test_login_succeeds_with_the_right_password(api_client):
    api_client.post("/api/v1/auth/register", json={
        "email": "login@example.com", "password": "StrongPassword123"})
    response = api_client.post("/api/v1/auth/login", json={
        "email": "login@example.com", "password": "StrongPassword123"})
    assert response.status_code == 200
    assert response.json()["user"]["email"] == "login@example.com"


def test_protected_endpoint_without_a_token_is_401(api_client):
    response = api_client.get("/api/v1/documents")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "authentication_error"


def test_protected_endpoint_with_a_bad_token_is_401(api_client):
    response = api_client.get("/api/v1/documents", headers={"Authorization": "Bearer nonsense"})
    assert response.status_code == 401


def test_refresh_token_cannot_be_used_as_an_access_token(api_client):
    register = api_client.post("/api/v1/auth/register", json={
        "email": "refresh@example.com", "password": "StrongPassword123"}).json()
    response = api_client.get("/api/v1/auth/me",
                              headers={"Authorization": f"Bearer {register['refresh_token']}"})
    assert response.status_code == 401
    assert "access token" in response.json()["error"]["message"]


def test_refresh_returns_a_new_access_token(api_client):
    register = api_client.post("/api/v1/auth/register", json={
        "email": "refresh2@example.com", "password": "StrongPassword123"}).json()
    response = api_client.post("/api/v1/auth/refresh",
                               json={"refresh_token": register["refresh_token"]})
    assert response.status_code == 200
    assert response.json()["access_token"]


# --------------------------------------------------------------- documents
def test_upload_indexes_a_pdf(api_client, auth_headers):
    response = api_client.post(
        "/api/v1/documents/upload", headers=auth_headers,
        files={"files": ("handbook.pdf", PDF_BYTES, "application/pdf")},
    )
    assert response.status_code == 201, response.text
    document = response.json()["documents"][0]
    assert document["status"] == "indexed"
    assert document["page_count"] == 1
    assert document["chunk_count"] >= 1


def test_upload_rejects_a_non_pdf(api_client, auth_headers):
    response = api_client.post(
        "/api/v1/documents/upload", headers=auth_headers,
        files={"files": ("notes.txt", b"just text", "text/plain")},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "ingestion_error"


def test_duplicate_upload_is_a_conflict(api_client, auth_headers):
    api_client.post("/api/v1/documents/upload", headers=auth_headers,
                    files={"files": ("dup.pdf", PDF_BYTES, "application/pdf")})
    second = api_client.post("/api/v1/documents/upload", headers=auth_headers,
                             files={"files": ("dup.pdf", PDF_BYTES, "application/pdf")})
    assert second.status_code == 409


def test_document_list_detail_delete_roundtrip(api_client, auth_headers):
    created = api_client.post(
        "/api/v1/documents/upload", headers=auth_headers,
        files={"files": ("roundtrip.pdf", make_pdf(["Roundtrip content about leave."]), "application/pdf")},
    ).json()["documents"][0]

    listing = api_client.get("/api/v1/documents", headers=auth_headers).json()
    assert any(item["id"] == created["id"] for item in listing["documents"])

    detail = api_client.get(f"/api/v1/documents/{created['id']}", headers=auth_headers).json()
    assert detail["filename"] == "roundtrip.pdf"
    assert detail["pages"]

    assert api_client.delete(f"/api/v1/documents/{created['id']}",
                             headers=auth_headers).status_code == 200
    assert api_client.get(f"/api/v1/documents/{created['id']}",
                          headers=auth_headers).status_code == 404


def test_users_cannot_read_each_other_documents(api_client, auth_headers):
    other = api_client.post("/api/v1/auth/register", json={
        "email": "intruder@example.com", "password": "StrongPassword123"}).json()
    other_headers = {"Authorization": f"Bearer {other['access_token']}"}

    created = api_client.post(
        "/api/v1/documents/upload", headers=auth_headers,
        files={"files": ("private.pdf", make_pdf(["Confidential salary data."]), "application/pdf")},
    ).json()["documents"][0]

    response = api_client.get(f"/api/v1/documents/{created['id']}", headers=other_headers)
    # 404 rather than 403: a 403 would confirm the id exists.
    assert response.status_code == 404

    listing = api_client.get("/api/v1/documents", headers=other_headers).json()
    assert all(item["id"] != created["id"] for item in listing["documents"])


# -------------------------------------------------------------------- chat
def test_chat_answers_with_citations(api_client, auth_headers, monkeypatch):
    from app.llm.schemas import LLMResponse, Usage
    from app.services import llm_gateway

    class FakeProvider:
        async def chat(self, request):
            return LLMResponse(text="Employees get 24 days of annual leave [1].",
                               provider="groq", model="fake",
                               usage=Usage(input_tokens=50, output_tokens=10, cost_usd=0.00001))

        async def aclose(self):
            return None

    monkeypatch.setattr(llm_gateway, "create_provider", lambda *a, **k: FakeProvider())

    api_client.post("/api/v1/documents/upload", headers=auth_headers,
                    files={"files": ("chat.pdf", make_pdf(
                        ["Annual leave entitlement is 24 days per calendar year."]),
                        "application/pdf")})

    response = api_client.post("/api/v1/chat/ask", headers=auth_headers,
                               json={"question": "How many days of annual leave are there?"})
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["conversation_id"]
    assert "[1]" in payload["answer"]
    assert payload["citations"]
    assert payload["citations"][0]["page"] == 1
    assert payload["generation_mode"] == "llm"


def test_chat_refuses_an_unanswerable_question(api_client, auth_headers):
    api_client.post("/api/v1/documents/upload", headers=auth_headers,
                    files={"files": ("refuse.pdf", make_pdf(
                        ["Annual leave entitlement is 24 days per calendar year."]),
                        "application/pdf")})

    response = api_client.post("/api/v1/chat/ask", headers=auth_headers,
                               json={"question": "What is the share price of Infosys today?"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["refused"] is True
    assert payload["citations"] == []


def test_conversation_history_is_persisted(api_client, auth_headers, monkeypatch):
    from app.llm.schemas import LLMResponse, Usage
    from app.services import llm_gateway

    class FakeProvider:
        async def chat(self, request):
            return LLMResponse(text="Sick leave is 12 days [1].", provider="groq",
                               model="fake", usage=Usage(input_tokens=20, output_tokens=5))

        async def aclose(self):
            return None

    monkeypatch.setattr(llm_gateway, "create_provider", lambda *a, **k: FakeProvider())

    api_client.post("/api/v1/documents/upload", headers=auth_headers,
                    files={"files": ("history.pdf", make_pdf(
                        ["Sick leave is 12 days per calendar year."]), "application/pdf")})

    first = api_client.post("/api/v1/chat/ask", headers=auth_headers,
                            json={"question": "How much sick leave is there?"}).json()
    conversation_id = first["conversation_id"]

    detail = api_client.get(f"/api/v1/chat/conversations/{conversation_id}",
                            headers=auth_headers).json()
    assert len(detail["messages"]) == 2
    assert detail["messages"][0]["role"] == "user"
    assert detail["messages"][1]["role"] == "assistant"

    renamed = api_client.patch(f"/api/v1/chat/conversations/{conversation_id}",
                               headers=auth_headers, json={"title": "Sick leave"}).json()
    assert renamed["title"] == "Sick leave"

    assert api_client.delete(f"/api/v1/chat/conversations/{conversation_id}",
                             headers=auth_headers).status_code == 200
    assert api_client.get(f"/api/v1/chat/conversations/{conversation_id}",
                          headers=auth_headers).status_code == 404


# ------------------------------------------------------------------ search
def test_search_explorer_returns_all_retrievers(api_client, admin_headers):
    api_client.post("/api/v1/documents/upload", headers=admin_headers,
                    files={"files": ("search.pdf", make_pdf(
                        ["Remote work is allowed three days per week."]), "application/pdf")})

    response = api_client.post("/api/v1/search", headers=admin_headers,
                               json={"query": "remote work days", "top_k": 5})
    assert response.status_code == 200
    payload = response.json()
    for key in ("semantic", "keyword", "hybrid", "reranked", "fusion"):
        assert key in payload
    assert payload["semantic"]
    assert payload["chunks_in_scope"] >= 1


# ------------------------------------------------------------------ agents
def test_agent_run_requires_a_provider(api_client, auth_headers, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "llm_api_key", "")
    response = api_client.post("/api/v1/agents/run", headers=auth_headers,
                               json={"task": "Summarise the handbook", "agent": "copilot"})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "llm_not_configured"


def test_tools_endpoint_exposes_schemas_and_risk(api_client, admin_headers):
    payload = api_client.get("/api/v1/tools", headers=admin_headers).json()
    names = {tool["name"] for tool in payload["tools"]}
    assert {"calculator", "search_documents", "create_task"} <= names
    calculator = next(tool for tool in payload["tools"] if tool["name"] == "calculator")
    assert calculator["risk_level"] == "low"
    assert calculator["input_schema"]["required"] == ["expression"]
    assert "permissions" in payload


# --------------------------------------------------------------- workflows
def test_workflow_endpoints_enforce_approval(api_client, auth_headers, monkeypatch):
    from app.workflows import orchestrator

    async def fake_generate(db, user, request, *, document_ids=None, title=""):
        return {"summary": "Plan the review.", "rationale": "Because.",
                "actions": [{"type": "task", "title": "Read the contract", "priority": "high"}],
                "generation_mode": "llm", "sources": []}

    monkeypatch.setattr(orchestrator, "generate_draft", fake_generate)

    created = api_client.post("/api/v1/workflows", headers=auth_headers,
                              json={"request": "Review the vendor contract"}).json()
    workflow_id = created["id"]
    assert created["status"] == "awaiting_approval"
    assert created["approval_required"] is True

    pending = api_client.get("/api/v1/workflows/pending", headers=auth_headers).json()
    assert any(item["id"] == workflow_id for item in pending["workflows"])

    approved = api_client.post(f"/api/v1/workflows/{workflow_id}/approve",
                               headers=auth_headers, json={"note": "ok"}).json()
    assert approved["status"] == "completed"
    assert len(approved["tasks"]) == 1

    again = api_client.post(f"/api/v1/workflows/{workflow_id}/approve",
                            headers=auth_headers, json={"note": "again"})
    assert again.status_code == 409


def test_reject_requires_a_reason(api_client, auth_headers, monkeypatch):
    from app.workflows import orchestrator

    async def fake_generate(db, user, request, *, document_ids=None, title=""):
        return {"summary": "s", "actions": [{"type": "task", "title": "t"}],
                "rationale": "", "generation_mode": "llm", "sources": []}

    monkeypatch.setattr(orchestrator, "generate_draft", fake_generate)
    workflow = api_client.post("/api/v1/workflows", headers=auth_headers,
                               json={"request": "Do something"}).json()

    bad = api_client.post(f"/api/v1/workflows/{workflow['id']}/reject",
                          headers=auth_headers, json={"reason": "x"})
    assert bad.status_code == 422

    good = api_client.post(f"/api/v1/workflows/{workflow['id']}/reject",
                           headers=auth_headers, json={"reason": "Wrong scope entirely"})
    assert good.status_code == 200
    assert good.json()["status"] == "rejected"


# ---------------------------------------------------------------- settings
def test_provider_settings_never_return_a_key(api_client, admin_headers):
    api_client.post("/api/v1/settings/providers", headers=admin_headers, json={
        "provider": "groq", "api_key": "gsk_super_secret_value_123456", "model": "llama-3.1-8b-instant",
    })
    response = api_client.get("/api/v1/settings/providers", headers=admin_headers)
    assert response.status_code == 200
    body = response.text
    assert "gsk_super_secret_value_123456" not in body

    payload = response.json()
    groq = next(item for item in payload["providers"] if item["provider"] == "groq")
    assert groq["configured"] is True
    assert groq["masked_key"].startswith("*")
    assert groq["is_active"] is True


def test_unknown_provider_is_rejected(api_client, admin_headers):
    response = api_client.post("/api/v1/settings/providers", headers=admin_headers,
                               json={"provider": "ollama"})
    assert response.status_code == 422
    assert "Unknown provider" in response.json()["error"]["message"]


def test_rag_settings_update_validates_overlap(api_client, admin_headers):
    response = api_client.post("/api/v1/settings/rag", headers=admin_headers,
                               json={"chunk_size": 100, "chunk_overlap": 200})
    assert response.status_code == 422

    ok = api_client.post("/api/v1/settings/rag", headers=admin_headers,
                         json={"final_top_k": 5})
    assert ok.status_code == 200
    assert ok.json()["updated"]["final_top_k"] == 5


# ---------------------------------------------------- evaluation/observability
def test_evaluation_report_works_before_any_run(api_client, admin_headers):
    response = api_client.get("/api/v1/evaluation/report", headers=admin_headers)
    assert response.status_code == 200
    payload = response.json()
    assert "dataset" in payload
    assert payload["latest_run"] is None or "summary" in payload


def test_observability_metrics_are_labelled_when_empty(api_client, admin_headers):
    response = api_client.get("/api/v1/observability/metrics", headers=admin_headers)
    assert response.status_code == 200
    payload = response.json()
    assert payload["requests"] >= 0
    assert "note" in payload
    assert payload["estimated_cost_usd"] >= 0


def test_admin_surfaces_are_closed_to_regular_users(api_client, db):
    """The admin console must not be reachable with a plain user token."""
    import uuid

    from sqlalchemy import select

    from app.db.models import User

    email = f"rbac-{uuid.uuid4().hex[:8]}@example.com"
    registered = api_client.post("/api/v1/auth/register", json={
        "email": email, "password": "StrongPassword123", "full_name": "Regular User"}).json()
    row = db.execute(select(User).where(User.email == email)).scalar_one()
    row.role = "user"
    db.commit()
    headers = {"Authorization": f"Bearer {registered['access_token']}"}

    for method, path in (
        ("get", "/api/v1/tools"),
        ("get", "/api/v1/evaluation/report"),
        ("get", "/api/v1/observability/metrics"),
        ("get", "/api/v1/settings/providers"),
        ("get", "/api/v1/settings/system"),
        ("get", "/api/v1/settings/rag"),
        ("post", "/api/v1/search"),
    ):
        response = getattr(api_client, method)(
            path, headers=headers, **({"json": {"query": "leave"}} if method == "post" else {}))
        assert response.status_code == 403, f"{path} answered {response.status_code} for a user"

    # …while the user workspace stays open.
    assert api_client.get("/api/v1/overview", headers=headers).status_code == 200
    assert api_client.get("/api/v1/documents", headers=headers).status_code == 200


def test_activity_feed_reflects_real_events(api_client, auth_headers):
    api_client.post("/api/v1/documents/upload", headers=auth_headers,
                    files={"files": ("activity.pdf", make_pdf(["Activity feed content."]),
                                     "application/pdf")})
    events = api_client.get("/api/v1/activity", headers=auth_headers).json()["events"]
    actions = {event["action"] for event in events}
    assert "document.uploaded" in actions
    assert "document.indexed" in actions


def test_overview_numbers_come_from_the_database(api_client, auth_headers):
    before = api_client.get("/api/v1/overview", headers=auth_headers).json()
    api_client.post("/api/v1/documents/upload", headers=auth_headers,
                    files={"files": ("overview.pdf", make_pdf(["Overview content here."]),
                                     "application/pdf")})
    after = api_client.get("/api/v1/overview", headers=auth_headers).json()
    assert after["documents"] == before["documents"] + 1
    assert after["chunks"] >= before["chunks"]
    assert "system" in after and "provider" in after


def test_clear_data_endpoint_requires_admin_and_confirmation(api_client, auth_headers):
    # First registered user in test DB may or may not be admin; register a second non-admin user.
    non_admin = api_client.post("/api/v1/auth/register", json={
        "email": "regular-clear@example.com", "password": "StrongPassword123",
    }).json()
    non_admin_headers = {"Authorization": f"Bearer {non_admin['access_token']}"}
    if non_admin["user"]["role"] != "admin":
        denied = api_client.post(
            "/api/v1/settings/clear-data",
            headers=non_admin_headers,
            json={"confirm": "CLEAR"},
        )
        assert denied.status_code == 403

    # Ensure an admin user exists via database promotion if needed
    from app.db.database import SessionLocal
    from app.db.models import User

    me = api_client.get("/api/v1/auth/me", headers=auth_headers).json()
    session = SessionLocal()
    try:
        row = session.get(User, me["id"])
        row.role = "admin"
        session.commit()
    finally:
        session.close()

    # Wrong confirmation phrase is rejected with 422
    bad_confirm = api_client.post(
        "/api/v1/settings/clear-data",
        headers=auth_headers,
        json={"confirm": "WRONG"},
    )
    assert bad_confirm.status_code == 422

    # Save a provider key and upload a PDF, then wipe data
    api_client.post("/api/v1/settings/providers", headers=auth_headers, json={
        "provider": "groq", "api_key": "gsk_preserve_me_123456", "model": "llama-3.1-8b-instant",
    })
    api_client.post(
        "/api/v1/documents/upload", headers=auth_headers,
        files={"files": ("wipe-me.pdf", make_pdf(["Temporary policy content."]), "application/pdf")},
    )
    wiped = api_client.post(
        "/api/v1/settings/clear-data",
        headers=auth_headers,
        json={"confirm": "CLEAR"},
    )
    assert wiped.status_code == 200, wiped.text
    payload = wiped.json()
    assert payload["cleared"]["documents"] >= 1
    assert "llm_providers" in payload["preserved"]

    # Documents & activity are now empty, while saved provider key & user still work
    docs_after = api_client.get("/api/v1/documents", headers=auth_headers).json()
    assert docs_after["documents"] == []
    providers_after = api_client.get("/api/v1/settings/providers", headers=auth_headers).json()
    groq = next(item for item in providers_after["providers"] if item["provider"] == "groq")
    assert groq["configured"] is True
