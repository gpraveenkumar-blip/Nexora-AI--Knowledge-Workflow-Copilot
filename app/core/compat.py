"""Compatibility shims for the supported Python range (3.10+).

The project targets Python 3.10 and newer. A few conveniences only exist in 3.11,
so they are defined once here instead of being scattered as version checks.

``StrEnum`` is the one that matters: it arrived in Python 3.11, and importing it
at module scope makes the whole application fail to start on 3.10 with
``ImportError: cannot import name 'StrEnum' from 'enum'``. The shim below is
behaviourally identical — ``str(member)``, ``f"{member}"``, ``member == "value"``,
``member.value`` and database binding all yield the plain string value — so code
that uses it behaves the same on 3.10 and 3.12.

The selection is a ``try``/``ImportError`` rather than a version comparison: that
is what actually decides whether the name exists, and it keeps the fallback
exercisable on any interpreter (see ``tests/test_compat.py``).
"""
from __future__ import annotations

from enum import Enum


def legacy_str_enum() -> type:
    """The 3.10-compatible implementation (always constructible, for tests)."""

    class _StrEnum(str, Enum):
        """``enum.StrEnum`` for Python 3.10.

        ``str`` and ``format`` are redirected at the *value*, because a plain
        ``class X(str, Enum)`` renders as ``"X.MEMBER"`` on 3.10 — which would
        leak into log lines, API payloads and f-strings.
        """

        def __str__(self) -> str:
            return str(self.value)

        def __format__(self, format_spec: str) -> str:
            return str.__format__(self.value, format_spec)

    return _StrEnum


def _select_str_enum() -> type:
    try:  # Python 3.11+
        from enum import StrEnum as _StdStrEnum
    except ImportError:  # Python 3.10
        return legacy_str_enum()
    return _StdStrEnum


StrEnum = _select_str_enum()

__all__ = ["StrEnum", "legacy_str_enum"]
