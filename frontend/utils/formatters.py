"""Presentation helpers. Numbers are formatted, never invented."""
from __future__ import annotations

from datetime import datetime, timezone


def human_int(value) -> str:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return "—"
    if number >= 10_000_000:
        return f"{number / 10_000_000:.1f} Cr"
    if number >= 100_000:
        return f"{number / 100_000:.1f} L"
    if number >= 1_000:
        return f"{number:,}"
    return str(number)


def money_usd(value, *, unknown: bool = False) -> str:
    if unknown:
        return "not published"
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return "—"
    if amount == 0:
        return "$0.00"
    if amount < 0.01:
        return f"${amount:.5f}"
    return f"${amount:,.4f}".rstrip("0").rstrip(".")


def rupees(usd_value) -> str:
    """Rough INR conversion for readability, using a fixed documented rate."""
    try:
        return f"≈ ₹{float(usd_value) * 88:,.2f}"
    except (TypeError, ValueError):
        return "—"


def ms(value) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    if number >= 1000:
        return f"{number / 1000:.2f} s"
    return f"{number:.0f} ms"


def percent(value, digits: int = 0) -> str:
    try:
        return f"{float(value) * 100:.{digits}f}%"
    except (TypeError, ValueError):
        return "—"


def timestamp(value: str | None, *, relative: bool = True) -> str:
    if not value:
        return "—"
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return value
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    if not relative:
        return parsed.strftime("%d %b %Y, %H:%M")
    delta = datetime.now(timezone.utc) - parsed
    seconds = int(delta.total_seconds())
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{seconds // 60} min ago"
    if seconds < 86400:
        return f"{seconds // 3600} h ago"
    if seconds < 604800:
        return f"{seconds // 86400} d ago"
    return parsed.strftime("%d %b %Y")


def bytes_human(value) -> str:
    try:
        size = float(value)
    except (TypeError, ValueError):
        return "—"
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


def truncate(text: str, limit: int = 160) -> str:
    text = (text or "").strip().replace("\n", " ")
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"
