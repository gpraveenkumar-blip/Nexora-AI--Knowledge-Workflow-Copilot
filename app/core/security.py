"""Password hashing and JSON Web Tokens.

Passwords are hashed with bcrypt (via the ``bcrypt`` package directly — no
passlib indirection).  bcrypt truncates at 72 bytes, so the password is first
reduced with SHA-256 and base64-encoded; that keeps the full entropy of long
passphrases and avoids the silent truncation bug.

Tokens are short-lived HS256 JWTs carrying the subject, the role and a token
type, so an access token can never be replayed as a refresh token.
"""
from __future__ import annotations

import base64
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
import jwt

from app.core.config import settings
from app.core.errors import AuthenticationError
from app.core.ids import new_id

ACCESS_TOKEN = "access"
REFRESH_TOKEN = "refresh"

ROLE_ADMIN = "admin"
ROLE_USER = "user"


# --------------------------------------------------------------- passwords
def _prehash(password: str) -> bytes:
    digest = hashlib.sha256(password.encode("utf-8")).digest()
    return base64.b64encode(digest)


def hash_password(password: str) -> str:
    if not password or len(password) < 8:
        raise ValueError("Password must be at least 8 characters")
    return bcrypt.hashpw(_prehash(password), bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_password(password: str, hashed: str) -> bool:
    """Constant-time verification; a malformed hash is a failed login, not a crash."""
    if not password or not hashed:
        return False
    try:
        return bcrypt.checkpw(_prehash(password), hashed.encode("utf-8"))
    except (ValueError, TypeError):
        return False


# ------------------------------------------------------------------ tokens
def _encode(subject: str, token_type: str, expires: timedelta, **claims: Any) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": subject,
        "type": token_type,
        "iat": int(now.timestamp()),
        "nbf": int(now.timestamp()),
        "exp": int((now + expires).timestamp()),
        "jti": new_id(),
        "iss": settings.app_name,
        **claims,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def create_access_token(user_id: str, role: str, organization_id: str | None = None) -> str:
    return _encode(
        user_id,
        ACCESS_TOKEN,
        timedelta(minutes=settings.access_token_expire_minutes),
        role=role,
        org=organization_id,
    )


def create_refresh_token(user_id: str) -> str:
    return _encode(user_id, REFRESH_TOKEN, timedelta(days=settings.refresh_token_expire_days))


def decode_token(token: str, expected_type: str = ACCESS_TOKEN) -> dict[str, Any]:
    """Decode and validate. Raises :class:`AuthenticationError` with a real reason."""
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["exp", "sub", "type"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("Session expired. Please sign in again.") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthenticationError("Invalid credentials token") from exc

    if payload.get("type") != expected_type:
        raise AuthenticationError(f"Expected a {expected_type} token")
    return payload


def token_expiry_seconds() -> int:
    return settings.access_token_expire_minutes * 60


def new_api_secret(prefix: str = "nx") -> str:
    """A random machine credential, for user-issued API keys."""
    return f"{prefix}_{secrets.token_urlsafe(32)}"


def mask_secret(value: str, visible: int = 4) -> str:
    """Show that a secret exists without revealing it."""
    if not value:
        return ""
    if len(value) <= visible:
        return "*" * len(value)
    return f"{'*' * 8}{value[-visible:]}"


def secret_fingerprint(value: str) -> str:
    """Stable, non-reversible id for a secret (used to detect changes)."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]
