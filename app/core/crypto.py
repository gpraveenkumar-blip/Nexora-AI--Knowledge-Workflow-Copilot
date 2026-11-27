"""Encryption for credentials that must be stored in the database.

Provider API keys are entered through the UI, so they have to live somewhere.
They are stored encrypted with Fernet (AES-128-CBC + HMAC-SHA256) using a key
derived from ``JWT_SECRET_KEY`` through HKDF.  That means a database dump alone
does not leak a vendor key.

This is deliberately *not* presented as a full secret manager: a production
deployment should back ``JWT_SECRET_KEY`` with a KMS or a vault, and rotate it
if it is ever exposed.  ``docs/security.md`` says so.
"""
from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

_PREFIX = "enc:v1:"


def _fernet() -> Fernet:
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=b"nexora-ai-provider-credentials",
        info=b"fernet-key",
    )
    key = hkdf.derive(settings.jwt_secret.encode("utf-8"))
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_secret(plaintext: str) -> str:
    if not plaintext:
        return ""
    token = _fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")
    return f"{_PREFIX}{token}"


def decrypt_secret(stored: str) -> str:
    """Return the plaintext, or an empty string if the token cannot be read.

    A rotated signing key makes old tokens unreadable; that must surface as
    "please re-enter your key", not as a crash.
    """
    if not stored:
        return ""
    if not stored.startswith(_PREFIX):
        # Value stored before encryption existed; treat as plaintext and re-save
        # on the next write.
        return stored
    try:
        return _fernet().decrypt(stored[len(_PREFIX):].encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError):
        logger.warning("Stored provider credential could not be decrypted; the signing key may have changed")
        return ""


def fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:16] if value else ""
