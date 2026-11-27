"""Security primitives, usage accounting and tracing."""
from __future__ import annotations

import pytest

from app.core.crypto import decrypt_secret, encrypt_secret
from app.core.errors import AuthenticationError
from app.core.logging import redact
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    mask_secret,
    verify_password,
)
from app.llm.schemas import Usage
from app.services import usage as usage_service


# --------------------------------------------------------------- passwords
def test_password_hash_is_not_reversible_and_verifies():
    hashed = hash_password("CorrectHorse123")
    assert hashed != "CorrectHorse123"
    assert hashed.startswith("$2b$")
    assert verify_password("CorrectHorse123", hashed) is True
    assert verify_password("wrong", hashed) is False


def test_short_passwords_are_refused():
    with pytest.raises(ValueError):
        hash_password("short")


def test_long_passwords_are_not_truncated():
    long_password = "a" * 200 + "Z9"
    hashed = hash_password(long_password)
    assert verify_password(long_password, hashed) is True
    assert verify_password("a" * 72, hashed) is False


def test_malformed_hash_fails_closed():
    assert verify_password("anything", "not-a-bcrypt-hash") is False


# ------------------------------------------------------------------ tokens
def test_access_token_round_trip():
    token = create_access_token("user-1", "admin", "org-1")
    claims = decode_token(token)
    assert claims["sub"] == "user-1"
    assert claims["role"] == "admin"
    assert claims["org"] == "org-1"


def test_refresh_token_cannot_be_used_as_an_access_token():
    with pytest.raises(AuthenticationError):
        decode_token(create_refresh_token("user-1"))


def test_tampered_token_is_rejected():
    token = create_access_token("user-1", "user")
    with pytest.raises(AuthenticationError):
        decode_token(token[:-4] + "abcd")


def test_mask_secret_keeps_only_the_tail():
    masked = mask_secret("gsk_abcdefghijklmnop")
    assert masked.endswith("mnop")
    assert "abcdefghij" not in masked


# ------------------------------------------------------------------ crypto
def test_provider_keys_are_encrypted_at_rest():
    stored = encrypt_secret("gsk_secret_value")
    assert stored.startswith("enc:v1:")
    assert "gsk_secret_value" not in stored
    assert decrypt_secret(stored) == "gsk_secret_value"


def test_undecryptable_value_returns_empty_not_an_exception():
    assert decrypt_secret("enc:v1:not-a-real-token") == ""


# ---------------------------------------------------------------- logging
def test_redaction_removes_credentials():
    # A hyphen early in the token keeps this obviously fake value from matching the
    # `sk-[A-Za-z0-9]{20,}` pattern the CI secret scan greps for, while still being
    # long enough (>= 12 chars) for app.core.logging to redact it.
    fake_key = "sk-test-not-a-real-credential"
    message = f"calling with Authorization: Bearer {fake_key} and api_key=topsecret123"
    cleaned = redact(message)
    assert fake_key not in cleaned
    assert "topsecret123" not in cleaned
    assert "***redacted***" in cleaned


# -------------------------------------------------------------- usage
def test_usage_is_recorded_and_summarised(db, user):
    usage_service.record_usage(
        db, usage=Usage(input_tokens=1000, output_tokens=500, cost_usd=0.002),
        provider="groq", model="llama-3.3-70b-versatile", operation="rag_answer", user=user,
        latency_ms=250.0,
    )
    usage_service.record_usage(
        db, usage=None, provider="groq", model="llama-3.3-70b-versatile", operation="rag_answer",
        user=user, latency_ms=100.0, status="error", error_code="llm_timeout",
    )

    summary = usage_service.usage_summary(db, user, days=30)
    assert summary["requests"] >= 2
    assert summary["input_tokens"] >= 1000
    assert summary["output_tokens"] >= 500
    assert summary["estimated_cost_usd"] >= 0.002
    assert summary["errors"] >= 1
    assert summary["error_rate"] > 0


def test_usage_by_provider_groups_correctly(db, user):
    usage_service.record_usage(db, usage=Usage(input_tokens=10, output_tokens=5),
                               provider="openai", model="gpt-4o-mini", operation="chat",
                               user=user)
    rows = usage_service.usage_by_provider(db, user, days=30)
    assert any(row["provider"] == "openai" for row in rows)


def test_recent_failures_lists_error_rows(db, user):
    usage_service.record_usage(db, usage=None, provider="groq", model="m", operation="chat",
                               user=user, status="error", error_code="llm_auth_error")
    failures = usage_service.recent_failures(db, user)
    assert any(item["error_code"] == "llm_auth_error" for item in failures)


def test_timeline_returns_dated_buckets(db, user):
    usage_service.record_usage(db, usage=Usage(input_tokens=5, output_tokens=5),
                               provider="groq", model="m", operation="chat", user=user)
    timeline = usage_service.usage_timeline(db, user, days=7)
    assert timeline and "date" in timeline[0]


# --------------------------------------------------------------- tracing
def test_trace_and_span_are_written(tmp_path, monkeypatch):
    from app.core.config import settings
    from app.observability import tracing

    monkeypatch.setattr(settings, "trace_dir", str(tmp_path / "traces"))
    with tracing.start_trace("unit_test", operation_detail="x") as trace:
        with tracing.start_span("retrieval", candidates=3):
            pass

    events = tracing.read_traces(limit=10)
    assert any(event["type"] == "trace" for event in events)
    assert any(event["type"] == "span" and event["span"] == "retrieval" for event in events)
    assert trace["trace_id"].startswith("tr-")


def test_trace_records_errors(tmp_path, monkeypatch):
    from app.core.config import settings
    from app.observability import tracing

    monkeypatch.setattr(settings, "trace_dir", str(tmp_path / "traces"))
    with pytest.raises(RuntimeError):
        with tracing.start_trace("failing"):
            raise RuntimeError("boom")

    events = tracing.read_traces(limit=10)
    failed = [event for event in events if event["type"] == "trace"]
    assert failed and failed[0]["status"] == "error"
    assert "boom" in failed[0]["error"]
