"""Status chips with one mapping, so a status means the same colour everywhere."""
from __future__ import annotations

import streamlit as st

STATUS_STYLES = {
    "indexed": ("ok", "Indexed"),
    "processing": ("info", "Processing"),
    "uploaded": ("muted", "Uploaded"),
    "failed": ("err", "Failed"),
    "needs_reindex": ("warn", "Needs re-index"),
    "awaiting_approval": ("warn", "Awaiting approval"),
    "approved": ("ok", "Approved"),
    "rejected": ("err", "Rejected"),
    "changes_requested": ("warn", "Changes requested"),
    "executing": ("info", "Executing"),
    "completed": ("ok", "Completed"),
    "draft": ("muted", "Draft"),
    "running": ("info", "Running"),
    "success": ("ok", "Success"),
    "error": ("err", "Error"),
    "pending": ("warn", "Pending"),
    "warning": ("warn", "Warning"),
    "ok": ("ok", "OK"),
    "degraded": ("warn", "Degraded"),
    "low": ("ok", "Low risk"),
    "medium": ("warn", "Medium risk"),
    "high": ("err", "High risk"),
}


def badge_html(label: str, kind: str = "muted") -> str:
    return f'<span class="nx-badge nx-badge--{kind}">{label}</span>'


def status_badge(status: str) -> str:
    kind, label = STATUS_STYLES.get((status or "").lower(), ("muted", status or "unknown"))
    return badge_html(label, kind)


def badge(status: str) -> None:
    st.markdown(status_badge(status), unsafe_allow_html=True)


def dot(ok: bool) -> str:
    colour = "var(--nx-success)" if ok else "var(--nx-danger)"
    return f'<span class="nx-dot" style="background:{colour}"></span>'
