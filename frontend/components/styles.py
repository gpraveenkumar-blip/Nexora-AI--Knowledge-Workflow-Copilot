"""Injects the design system and keeps the theme in sync.

The stylesheet lives in ``frontend/styles`` so it can be reviewed like any other
source file. Two things are generated at runtime because they depend on live
data:

* the active theme override (applied directly as CSS variables so dark mode
  works reliably even though Streamlit sanitises inline ``<script>`` tags),
* the pending-approval count rendered as a badge on the sidebar's Approvals item
  (hidden whenever the count is zero).
"""
from __future__ import annotations

import streamlit as st

from frontend.config import STYLES_DIR

_DARK_OVERRIDE_CSS = """
:root, .stApp, [data-testid="stAppViewContainer"] {
  color-scheme: dark;
  --nx-bg: #070b18;
  --nx-bg-soft: #0a1022;
  --nx-surface: #101733;
  --nx-surface-2: #131c3c;
  --nx-surface-3: #182248;
  --nx-border: #1e2b52;
  --nx-border-strong: #2c3c6b;
  --nx-text: #eef2ff;
  --nx-text-soft: #bcc7e2;
  --nx-muted: #8594b8;
  --nx-grad-soft: linear-gradient(135deg, #16204a 0%, #1d184e 50%, #0d2c3f 100%);
  --nx-grad-hero: linear-gradient(112deg, #11183c 0%, #192254 44%, #2e328a 74%, #114c74 100%);
  --nx-grad-brand-text: linear-gradient(110deg, #a5b4fc 0%, #c084fc 54%, #67e8f9 100%);
  --nx-shadow: 0 2px 6px rgba(0, 0, 0, 0.42), 0 18px 40px -20px rgba(0, 0, 0, 0.72);
  --nx-shadow-lg: 0 4px 10px rgba(0, 0, 0, 0.48), 0 30px 60px -26px rgba(0, 0, 0, 0.86);
  --nx-grad-sidebar: linear-gradient(180deg, #060a18 0%, #0a1027 50%, #0f1738 100%);
}
.nx-kpi-icon--indigo { background: rgba(79, 70, 229, 0.2); color: #a5b4fc; }
.nx-kpi-icon--violet { background: rgba(124, 58, 237, 0.2); color: #c4b5fd; }
.nx-kpi-icon--amber { background: rgba(245, 158, 11, 0.18); color: #fcd34d; }
.nx-kpi-icon--green { background: rgba(16, 185, 129, 0.18); color: #6ee7b7; }
.nx-kpi-icon--cyan { background: rgba(34, 211, 238, 0.18); color: #67e8f9; }
.nx-kpi-icon--rose { background: rgba(244, 63, 94, 0.18); color: #fda4af; }
.nx-badge--ok { background: rgba(16, 185, 129, 0.16); color: #6ee7b7; }
.nx-badge--warn { background: rgba(245, 158, 11, 0.16); color: #fcd34d; }
.nx-badge--err { background: rgba(244, 63, 94, 0.16); color: #fda4af; }
.nx-badge--info { background: rgba(99, 102, 241, 0.2); color: #a5b4fc; }
.nx-badge--cyan { background: rgba(34, 211, 238, 0.16); color: #67e8f9; }
.nx-alert--info { background: rgba(99, 102, 241, 0.16); color: #c7d2fe; }
.nx-alert--warn { background: rgba(245, 158, 11, 0.14); color: #fde68a; }
.nx-alert--err { background: rgba(244, 63, 94, 0.14); color: #fecdd3; }
.nx-alert--ok { background: rgba(16, 185, 129, 0.14); color: #a7f3d0; }
.nx-hero-eyebrow { background: rgba(255, 255, 255, 0.12); border-color: rgba(165, 180, 252, 0.28); color: #c7d2fe; }
[data-testid="stAlert"] { background: var(--nx-surface-2) !important; color: var(--nx-text) !important; }
[data-testid="stTab"] { color: #bcc7e2 !important; }
[data-testid="stTab"]:hover, [data-testid="stTab"][aria-selected="true"], [data-testid="stTab"][data-selected="true"] { color: #a5b4fc !important; }
[data-testid="stTab"][aria-selected="true"] { border-bottom-color: #a5b4fc !important; }
a { color: #a5b4fc; }
[data-testid="stAlert"] p, [data-testid="stAlert"] span { color: var(--nx-text) !important; }
[data-baseweb="popover"] [data-baseweb="menu"], [data-baseweb="popover"] ul[role="listbox"] { background: #101733 !important; border-color: #2c3c6b !important; }
[data-baseweb="popover"] li[role="option"] { color: #eef2ff !important; }
[data-baseweb="popover"] li[role="option"]:hover, [data-baseweb="popover"] li[role="option"][aria-selected="true"] { background: #1e2b52 !important; color: #67e8f9 !important; }
"""


def _read(filename: str) -> str:
    path = STYLES_DIR / filename
    return path.read_text(encoding="utf-8") if path.exists() else ""


def inject_styles(theme: str = "light", *, approval_badge: int | None = None) -> None:
    """Install the CSS and apply the active theme and live approvals badge."""
    css = _read("theme.css") + "\n" + _read("components.css")
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)

    badge_css = ""
    if approval_badge and approval_badge > 0:
        badge_css = (
            '[data-testid="stSidebarNav"] a[href$="/approvals"]::after '
            f'{{ content: "{min(approval_badge, 99)}"; display: inline-flex; '
            "align-items: center; justify-content: center; }"
        )
    theme_css = _DARK_OVERRIDE_CSS if theme == "dark" else ":root { color-scheme: light; }"
    st.markdown(
        f"<style>{theme_css}\n{badge_css}</style>",
        unsafe_allow_html=True,
    )


def theme_toggle(api, current: str, key: str = "theme_toggle") -> str:
    """Flip light/dark, persist the preference, and return the new theme."""
    new_theme = "dark" if current == "light" else "light"
    st.session_state.theme = new_theme
    try:
        from frontend.services import settings_service

        settings_service.set_appearance(api, new_theme)
    except Exception:
        pass
    st.rerun()
    return new_theme
