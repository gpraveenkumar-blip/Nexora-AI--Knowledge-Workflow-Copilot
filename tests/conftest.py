"""Shared pytest fixtures.

The suite must never need a paid API or the network, so:
* every test runs against an isolated temporary SQLite database,
* environment variables are set before the app's settings are imported,
* provider calls are mocked at the HTTP layer by each test that needs one.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Must be set before app.core.config is imported anywhere.
_TMP = Path(tempfile.mkdtemp(prefix="nexora-tests-"))
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_TMP/'test.db'}")
os.environ.setdefault("JWT_SECRET_KEY", "test-signing-key-that-is-long-enough-for-hs256")
os.environ.setdefault("STORAGE_DIR", str(_TMP / "storage"))
os.environ.setdefault("UPLOAD_DIR", str(_TMP / "storage" / "uploads"))
os.environ.setdefault("INDEX_DIR", str(_TMP / "storage" / "index"))
os.environ.setdefault("TRACE_DIR", str(_TMP / "storage" / "traces"))
os.environ.setdefault("EMBEDDING_CACHE_DIR", str(_TMP / "storage" / "cache"))
os.environ.setdefault("EMBEDDING_PROVIDER", "hashing")
os.environ.setdefault("LLM_PROVIDER", "groq")
os.environ.setdefault("LLM_API_KEY", "test-key-not-a-real-credential")
os.environ.setdefault("AUTH_ENABLED", "true")
os.environ.setdefault("ALLOW_EXTRACTIVE_FALLBACK", "true")
os.environ.setdefault("RATE_LIMIT_PER_MINUTE", "100000")
os.environ.setdefault("USE_LANGGRAPH", "true")

import numpy as np  # noqa: E402

from app.core.security import hash_password  # noqa: E402
from app.db.database import SessionLocal, engine, init_db  # noqa: E402
from app.db.models import Base, Organization, User  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _database():
    init_db()
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def db():
    session = SessionLocal()
    try:
        yield session
        session.commit()
    finally:
        session.rollback()
        session.close()


@pytest.fixture()
def org(db) -> Organization:
    organization = Organization(name="Test Org", slug=f"test-org-{os.urandom(3).hex()}")
    db.add(organization)
    db.commit()
    return organization


@pytest.fixture()
def user(db, org) -> User:
    account = User(
        organization_id=org.id,
        email=f"user-{os.urandom(3).hex()}@example.com",
        full_name="Test User",
        password_hash=hash_password("TestPassword123"),
        role="user",
    )
    db.add(account)
    db.commit()
    return account


@pytest.fixture()
def admin(db, org) -> User:
    account = User(
        organization_id=org.id,
        email=f"admin-{os.urandom(3).hex()}@example.com",
        full_name="Test Admin",
        password_hash=hash_password("AdminPassword123"),
        role="admin",
    )
    db.add(account)
    db.commit()
    return account


@pytest.fixture()
def api_client():
    """A FastAPI TestClient with the real routers and a test database."""
    from fastapi.testclient import TestClient

    from app.main import create_app

    app = create_app()
    with TestClient(app) as client:
        yield client


@pytest.fixture()
def auth_headers(api_client) -> dict[str, str]:
    """Register a fresh account and return its bearer header."""
    import uuid

    payload = {
        "email": f"api-{uuid.uuid4().hex[:8]}@example.com",
        "password": "StrongPassword123",
        "full_name": "API User",
    }
    response = api_client.post("/api/v1/auth/register", json=payload)
    assert response.status_code in (200, 201), response.text
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def admin_headers(api_client, db) -> dict[str, str]:
    """A bearer header for an account with the admin role.

    The product separates the user workspace from the admin console, so the
    admin-only surfaces (providers, RAG tuning, tools, evaluation, observability,
    search inspection, data management) need a real admin. The role is read from
    the database on every request, so promoting the row is enough.
    """
    import uuid

    from sqlalchemy import select

    from app.db.models import User

    payload = {
        "email": f"admin-api-{uuid.uuid4().hex[:8]}@example.com",
        "password": "StrongPassword123",
        "full_name": "API Admin",
    }
    response = api_client.post("/api/v1/auth/register", json=payload)
    assert response.status_code in (200, 201), response.text
    token = response.json()["access_token"]

    row = db.execute(select(User).where(User.email == payload["email"])).scalar_one()
    row.role = "admin"
    db.commit()

    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def sample_chunks() -> list[dict]:
    return [
        {"chunk_id": "c1", "document_id": "doc-1", "filename": "policy.pdf", "page": 1,
         "chunk_index": 0, "text": "Employees may work remotely up to three days per week."},
        {"chunk_id": "c2", "document_id": "doc-1", "filename": "policy.pdf", "page": 2,
         "chunk_index": 1, "text": "The reimbursement limit for home internet is 1500 rupees monthly."},
        {"chunk_id": "c3", "document_id": "doc-2", "filename": "handbook.pdf", "page": 4,
         "chunk_index": 0, "text": "Annual leave is 24 days and carries over up to 10 days."},
    ]


@pytest.fixture()
def fake_vectors() -> np.ndarray:
    rng = np.random.default_rng(7)
    matrix = rng.normal(size=(3, 16)).astype("float32")
    return matrix / np.linalg.norm(matrix, axis=1, keepdims=True)
