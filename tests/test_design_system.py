"""Design-system tests.

Pixel screenshots are not available in this environment (headless Chromium is
blocked), so the visual contract is asserted structurally instead: the tokens and
rules the layout depends on must exist in the stylesheet, and every component must
emit the class names those rules target. That catches the realistic regressions —
a renamed class, a dropped rule, a page that stops using the shared header.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from frontend.components import art, layout

ROOT = Path(__file__).resolve().parents[1]
STYLES = ROOT / "frontend" / "styles"
PAGES = ROOT / "frontend" / "pages"

THEME = (STYLES / "theme.css").read_text(encoding="utf-8")
COMPONENTS = (STYLES / "components.css").read_text(encoding="utf-8")
ALL_CSS = THEME + COMPONENTS


# ------------------------------------------------------------------ tokens
@pytest.mark.parametrize("token", [
    "--nx-bg", "--nx-surface", "--nx-border", "--nx-text", "--nx-text-soft",
    "--nx-muted", "--nx-indigo", "--nx-violet", "--nx-blue", "--nx-cyan",
    "--nx-green", "--nx-amber", "--nx-rose", "--nx-grad", "--nx-grad-hero",
    "--nx-grad-sidebar", "--nx-grad-btn", "--nx-radius", "--nx-shadow", "--nx-glow",
])
def test_design_tokens_exist(token: str):
    assert token in THEME, f"{token} is missing from the design tokens"


def test_both_themes_are_defined():
    assert '[data-theme="dark"]' in THEME
    # dark mode must override the surfaces, not just one or two values
    dark_block = THEME.split('[data-theme="dark"]', 1)[1][:2000]
    for token in ("--nx-bg", "--nx-surface", "--nx-text", "--nx-border"):
        assert token in dark_block, f"dark theme does not override {token}"


@pytest.mark.parametrize("rule,reason", [
    ('[data-testid="stSidebar"]', "the sidebar must be styled"),
    ("--nx-grad-sidebar", "the sidebar must use the navy gradient"),
    ('a[aria-current="page"]', "the active nav item must be highlighted"),
    ('href$="/approvals"', "the approvals badge targets the nav href"),
    ('div[class*="st-key-nxhero"]', "the hero is styled through its keyed container"),
    ('div[class*="st-key-nxpanel_"]', "panels are styled through their keyed container"),
    ('div[class*="st-key-nxqa_"]', "quick actions are styled through their keyed container"),
    (".nx-kpi", "KPI cards"),
    (".nx-kpi-icon--indigo", "KPI icon tones"),
    (".nx-feed-item", "activity feed rows"),
    (".nx-empty", "empty states"),
    (".nx-badge--ok", "status badges"),
    (".nx-hero-title", "hero typography"),
    ("header[data-testid=\"stHeader\"]", "Streamlit's own header must be hidden"),
])
def test_required_css_rules(rule: str, reason: str):
    assert rule in ALL_CSS, f"missing rule for {reason}: {rule}"


def test_widget_skin_covers_the_main_controls():
    for selector in ("stButton", "stTextInput", "stTabs", "stExpander", "stDataFrame",
                     "stFileUploaderDropzone", "stChatInput"):
        assert selector in COMPONENTS, f"{selector} is not skinned"


def test_no_duplicate_root_token_block():
    # A second :root block silently overrides the first — a classic redesign bug.
    assert THEME.count("\n:root {") <= 1


# -------------------------------------------------------------- components
def test_logo_is_a_gradient_svg():
    svg = art.logo()
    assert svg.startswith("<svg") and svg.rstrip().endswith("</svg>")
    assert "linearGradient" in svg and "22d3ee" in svg


def test_logo_with_wordmark_renders_brand_classes():
    html = art.logo(wordmark=True, tagline="Copilot")
    assert "nx-brand" in html and "NEXORA" in html and "nx-brand-tag" in html


@pytest.mark.parametrize("name", ["dashboard", "chat", "book", "search", "bot", "workflow",
                                  "shield", "chart", "eye", "settings", "bell", "sparkles",
                                  "upload", "wrench", "history", "activity", "check-circle",
                                  "alert", "x-circle", "info", "sun", "moon", "file", "layers",
                                  "database", "clock", "arrow-right", "trend-up", "trend-down",
                                  "plus", "logout", "gauge", "play", "users"])
def test_every_named_icon_renders(name: str):
    svg = art.icon(name)
    assert svg.startswith("<svg") and "currentColor" in svg
    assert "<path" in svg or "<circle" in svg or "<rect" in svg


def test_unknown_icon_falls_back_instead_of_breaking():
    assert "<svg" in art.icon("does-not-exist")


def test_hero_art_is_a_complete_svg():
    svg = art.hero_art()
    assert svg.count("<svg") == 1 and svg.count("</svg>") == 1
    assert "linearGradient" in svg
    assert len(svg) > 2000, "the hero illustration should be substantial"


def test_kpi_card_emits_the_expected_markup():
    html = layout.kpi_card("Documents", "12", icon_name="database", tone="indigo",
                           trend="+20%", trend_note="vs last week")
    assert 'class="nx-kpi"' in html
    assert "nx-kpi-icon--indigo" in html
    assert "nx-kpi-value" in html and ">12<" in html
    assert "nx-kpi-trend--up" in html


def test_kpi_card_handles_a_downward_trend():
    html = layout.kpi_card("Errors", "3", trend="-12%")
    assert "nx-kpi-trend--down" in html


def test_unknown_tone_is_clamped():
    html = layout.kpi_card("X", "1", tone="chartreuse")
    assert "nx-kpi-icon--indigo" in html


# --------------------------------------------------- rendered through AppTest
COMPONENT_SCRIPT = """
import streamlit as st
from frontend.components import layout
from frontend.components.states import empty, page_header

page_header("Dashboard", "Subtitle", icon_name="dashboard")
layout.hero(eyebrow="Ready", title="Welcome to", highlight="NEXORA AI",
            subtitle="Copilot", text="Body copy",
            primary_label="Start", primary_page="pages/assistant.py",
            secondary_label="Explore", secondary_page="pages/help_page.py")
layout.kpi_row([{"label": "Documents", "value": "12", "icon": "database", "tone": "indigo"}])
with layout.panel("Analytics", key="testpanel", subtitle="sub", action_label="View",
                  action_page="pages/activity.py"):
    st.write("body")
layout.activity_feed([{"action": "document.uploaded", "label": "Uploaded", "summary": "x",
                       "created_at": "2026-11-25T10:00:00+00:00"}])
layout.quick_actions([("Upload", "upload", "pages/knowledge_base.py")])
empty("Nothing here", "Body")
"""


def test_components_render_without_error():
    app = AppTest.from_string(COMPONENT_SCRIPT, default_timeout=60)
    app.run()
    assert not app.exception, app.exception
    html = " ".join(block.value for block in app.markdown if isinstance(block.value, str))

    assert "nx-hero-title" in html          # hero copy
    assert "nx-kpi" in html                 # KPI card
    assert "nx-panel-title" in html         # panel header
    assert "nx-feed-item" in html           # activity row
    assert "nx-empty-title" in html         # empty state
    assert "nx-page-icon" in html           # page heading icon tile
    assert "<svg" in html                   # artwork actually rendered


# --------------------------------------------------------------------- pages
PAGE_FILES = sorted(path for path in PAGES.glob("*.py") if not path.stem.startswith("__"))


def test_all_thirteen_pages_exist():
    names = {path.stem for path in PAGE_FILES}
    expected = {"overview", "assistant", "knowledge_base", "search_explorer", "agents",
                "workflows", "approvals", "tool_registry", "activity", "evaluations",
                "observability", "settings", "help_page"}
    assert expected <= names, f"missing pages: {expected - names}"


@pytest.mark.parametrize("path", PAGE_FILES, ids=lambda p: p.stem)
def test_page_uses_the_shared_shell(path: Path):
    source = path.read_text(encoding="utf-8")
    # The dashboard's header is the hero; every other page uses the page header.
    assert "page_header(" in source or "hero(" in source, \
        f"{path.stem} must use the shared page header or the hero"
    assert "icon_name=" in source or "hero(" in source, \
        f"{path.stem} must pass an icon to its header"
    assert "top_bar(" in source, f"{path.stem} must render the shared top bar"


@pytest.mark.parametrize("path", PAGE_FILES, ids=lambda p: p.stem)
def test_page_has_no_inline_style_hacks(path: Path):
    """Colours and radii belong to the design system, not to a page."""
    source = path.read_text(encoding="utf-8")
    forbidden = re.findall(r"(background(?:-color)?:\s*#(?!fff\b|ffffff\b)[0-9a-fA-F]{3,6})",
                           source)
    assert not forbidden, f"{path.stem} hardcodes a background colour: {forbidden[:3]}"


def test_no_page_defines_its_own_css():
    for path in PAGE_FILES:
        assert "<style>" not in path.read_text(encoding="utf-8"), \
            f"{path.stem} injects its own CSS; extend the design system instead"
