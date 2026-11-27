"""Reusable layout primitives: hero, KPI cards, panels, feed, quick actions.

These are the building blocks the 13 pages compose. Each one renders through a
keyed Streamlit container (``st.container(key=...)``) so the design system's CSS
can style the *whole* block — including the widgets inside it.
"""
from __future__ import annotations

from contextlib import contextmanager

import streamlit as st

from frontend.components import art
from frontend.utils.navigation import safe_switch_page


# --------------------------------------------------------------------- hero
def hero(
    *,
    eyebrow: str,
    title: str,
    highlight: str,
    subtitle: str,
    text: str,
    primary_label: str,
    primary_page: str,
    secondary_label: str = "",
    secondary_page: str = "",
    art_svg: str | None = None,
) -> None:
    """Reference-matched dashboard hero: luminous left copy, futuristic AI art right."""
    with st.container(key="nxhero"):
        left, right = st.columns([1.08, 1.0], gap="small")

        with left:
            st.markdown(
                f"""<div class="nx-hero-body">
                      <span class="nx-hero-eyebrow">{art.icon('sparkles', 12)} {eyebrow}</span>
                      <div class="nx-hero-title">{title} <span class="nx-grad-text">{highlight}</span></div>
                      <div class="nx-hero-sub">{subtitle}</div>
                      <div class="nx-hero-text">{text}</div>
                    </div>""",
                unsafe_allow_html=True,
            )
            button_columns = st.columns([1.35, 1.1, 0.4], gap="small")
            with button_columns[0]:
                if st.button(primary_label, key="nxbtn_hero_primary", type="primary", width="stretch"):
                    safe_switch_page(primary_page)
            if secondary_label and secondary_page:
                with button_columns[1]:
                    if st.button(secondary_label, key="nxbtn_hero_secondary", width="stretch"):
                        safe_switch_page(secondary_page)

        with right:
            st.markdown(
                f'<div class="nx-hero-art">{art_svg or art.hero_art()}</div>',
                unsafe_allow_html=True,
            )


# ---------------------------------------------------------------------- KPI
_TONES = ("indigo", "violet", "amber", "green", "cyan", "rose")


def kpi_card(
    label: str,
    value: str,
    *,
    icon_name: str = "chart",
    tone: str = "indigo",
    trend: str = "",
    trend_note: str = "",
) -> str:
    """Return the HTML for one KPI card with pastel icon badge and trend or factual note."""
    tone = tone if tone in _TONES else "indigo"
    trend_html = ""
    if trend:
        direction = "up" if trend.strip().startswith(("+", "▲")) else (
            "down" if trend.strip().startswith(("-", "▼")) else "flat"
        )
        arrow = "trend-up" if direction == "up" else ("trend-down" if direction == "down" else "activity")
        note = f"<em>{trend_note}</em>" if trend_note else ""
        trend_html = (
            f'<div class="nx-kpi-trend nx-kpi-trend--{direction}">'
            f"{art.icon(arrow, 11, 2.2)} {trend}{note}</div>"
        )
    elif trend_note:
        trend_html = f'<div class="nx-kpi-trend nx-kpi-trend--flat">{trend_note}</div>'
    return f"""<div class="nx-kpi">
      <div class="nx-kpi-icon nx-kpi-icon--{tone}">{art.icon(icon_name, 20, 1.9)}</div>
      <div class="nx-kpi-body">
        <div class="nx-kpi-value">{value}</div>
        <div class="nx-kpi-label">{label}</div>
        {trend_html}
      </div>
    </div>"""


def kpi_row(cards: list[dict], columns: int = 4) -> None:
    """Render KPI cards in a responsive grid."""
    for start in range(0, len(cards), columns):
        row = st.columns(columns, gap="small")
        for column, card in zip(row, cards[start:start + columns], strict=False):
            with column:
                st.markdown(
                    kpi_card(
                        card.get("label", ""),
                        card.get("value", "—"),
                        icon_name=card.get("icon", "chart"),
                        tone=card.get("tone", "indigo"),
                        trend=card.get("trend", ""),
                        trend_note=card.get("note", ""),
                    ),
                    unsafe_allow_html=True,
                )
        st.markdown('<div class="nx-spacer"></div>', unsafe_allow_html=True)


# -------------------------------------------------------------------- panel
@contextmanager
def panel(
    title: str,
    *,
    key: str,
    subtitle: str = "",
    action_label: str = "",
    action_page: str = "",
    icon_name: str = "",
):
    """A card with a titled header; yields the body area for any widget."""
    with st.container(key=f"nxpanel_{key}"):
        head_left, head_right = st.columns([2.5, 1.45], gap="small")
        with head_left:
            title_icon = art.icon(icon_name, 15, 2) if icon_name else ""
            st.markdown(
                f"""<div class="nx-panel-head" style="margin-bottom:0.15rem">
                      <div>
                        <div class="nx-panel-title">{title_icon} {title}</div>
                        {f'<div class="nx-panel-sub">{subtitle}</div>' if subtitle else ''}
                      </div>
                    </div>""",
                unsafe_allow_html=True,
            )
        with head_right:
            if action_label and action_page:
                if st.button(action_label, key=f"nxbtn_panel_{key}"):
                    safe_switch_page(action_page)
        yield


# --------------------------------------------------------------------- feed
_FEED_TONES = {
    "document": ("indigo", "file"),
    "chat": ("violet", "chat"),
    "workflow": ("cyan", "workflow"),
    "approval": ("amber", "check-circle"),
    "agent": ("violet", "bot"),
    "tool": ("cyan", "wrench"),
    "evaluation": ("green", "gauge"),
    "security": ("rose", "shield"),
    "user": ("green", "users"),
    "settings": ("indigo", "settings"),
    "provider": ("indigo", "sparkles"),
}


def _feed_style(action: str) -> tuple[str, str]:
    prefix = (action or "").split(".")[0]
    return _FEED_TONES.get(prefix, ("indigo", "activity"))


def activity_feed(events: list[dict], *, empty_text: str = "Nothing has happened yet.") -> None:
    """A compact, icon-led list of audit events."""
    if not events:
        st.markdown(f'<div class="nx-hint">{empty_text}</div>', unsafe_allow_html=True)
        return

    from frontend.utils.formatters import timestamp

    items = []
    for event in events:
        tone, icon_name = _feed_style(event.get("action", ""))
        title = event.get("label") or event.get("action", "")
        summary = event.get("summary") or ""
        items.append(
            f"""<div class="nx-feed-item">
                  <div class="nx-feed-icon nx-kpi-icon--{tone}">{art.icon(icon_name, 15, 2)}</div>
                  <div class="nx-feed-text">
                    <div class="nx-feed-title">{title}</div>
                    <div class="nx-feed-meta">{summary[:74] or timestamp(event.get('created_at'))}</div>
                  </div>
                  <div class="nx-feed-meta" style="white-space:nowrap">{timestamp(event.get('created_at'))}</div>
                </div>"""
        )
    st.markdown(f'<div class="nx-feed">{"".join(items)}</div>', unsafe_allow_html=True)


# ------------------------------------------------------------ quick actions
def quick_actions(actions: list[tuple[str, str, str]]) -> None:
    """``[(label, icon_name, page_path)]`` — each one navigates for real."""
    for index, (label, icon_name, page) in enumerate(actions):
        with st.container(key=f"nxqa_{index}"):
            cols = st.columns([0.58, 4.2], gap="small")
            with cols[0]:
                st.markdown(
                    f'<div class="nx-qa-icon" style="margin-top:4px">{art.icon(icon_name, 15, 2)}</div>',
                    unsafe_allow_html=True,
                )
            with cols[1]:
                if st.button(label, key=f"nxbtn_qa_{index}", width="stretch"):
                    safe_switch_page(page)


def stat_line(items: list[tuple[str, str]]) -> None:
    """A single-line summary used under panel titles (label → value)."""
    body = "".join(
        f'<span style="display:inline-flex;gap:.35rem;align-items:center">'
        f'<span class="nx-hint">{label}</span>'
        f'<strong style="color:var(--nx-text);font-size:.82rem">{value}</strong></span>'
        for label, value in items
    )
    st.markdown(
        f'<div style="display:flex;gap:1.15rem;flex-wrap:wrap;margin:.15rem 0 .65rem 0">{body}</div>',
        unsafe_allow_html=True,
    )
