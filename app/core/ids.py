"""Identifier helpers.

Primary keys are UUID4 strings.  They are generated in Python (not by the
database) so the same object is usable before it is flushed, and so the code is
identical on SQLite and PostgreSQL.
"""
from __future__ import annotations

import uuid


def new_id() -> str:
    return str(uuid.uuid4())


def short_id(prefix: str = "") -> str:
    raw = uuid.uuid4().hex[:12]
    return f"{prefix}-{raw}" if prefix else raw


def is_uuid(value: str) -> bool:
    try:
        uuid.UUID(str(value))
        return True
    except (ValueError, AttributeError, TypeError):
        return False
