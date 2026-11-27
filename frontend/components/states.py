"""Page-level building blocks: headings, empty states, alerts, key/value lists."""
from __future__ import annotations

import streamlit as st

from frontend.components import art

_ALERT_ICONS = {"info": "info", "warn": "alert", "err": "x-circle", "ok": "check-circle"}


def page_header(title: str, subtitle: str = "", *, icon_name: str = "") -> None:
    """The page title block: icon tile, heading, one-line purpose."""
    icon_html = f'<div class="nx-page-icon">{art.icon(icon_name, 19, 1.9)}</div>' if icon_name else ""
    st.markdown(
        f"""<div class="nx-page-head">
              <div class="nx-page-head-row">
                {icon_html}
                <div>
                  <h1>{title}</h1>
                  {f'<div class="nx-page-sub">{subtitle}</div>' if subtitle else ''}
                </div>
              </div>
            </div>""",
        unsafe_allow_html=True,
    )


def empty(title: str, body: str = "", *, icon: str = "", art_html: str | None = None) -> None:
    """Empty state with a matching vector illustration — never a blank area."""
    illustration = art_html if art_html is not None else art.empty_art()
    st.markdown(
        f"""<div class="nx-empty">
              <div class="nx-empty-art">{illustration}</div>
              <div class="nx-empty-title">{title}</div>
              {f'<div class="nx-empty-body">{body}</div>' if body else ''}
            </div>""",
        unsafe_allow_html=True,
    )


def alert(message: str, kind: str = "info") -> None:
    icon_name = _ALERT_ICONS.get(kind, "info")
    st.markdown(
        f'<div class="nx-alert nx-alert--{kind}">{art.icon(icon_name, 15, 2)}{message}</div>',
        unsafe_allow_html=True,
    )


def section(title: str) -> None:
    st.markdown(f'<div class="nx-section-title">{title}</div>', unsafe_allow_html=True)


def kv_table(rows: list[tuple[str, str]]) -> None:
    body = "".join(
        f'<div class="nx-kv"><span class="nx-kv-key">{key}</span>'
        f'<span class="nx-kv-val">{value}</span></div>'
        for key, value in rows
    )
    st.markdown(f'<div class="nx-card">{body}</div>', unsafe_allow_html=True)


def loading(label: str = "Loading…") -> None:
    with st.spinner(label):
        st.empty()


def card(html: str) -> None:
    st.markdown(f'<div class="nx-card">{html}</div>', unsafe_allow_html=True)


def stat_tile(label: str, value: str, hint: str = "") -> None:
    st.markdown(
        f"""<div class="nx-card" style="padding:0.8rem 0.95rem">
              <div class="nx-kpi-label">{label}</div>
              <div style="font-size:1.25rem;font-weight:750;color:var(--nx-text);
                          letter-spacing:-0.03em">{value}</div>
              {f'<div class="nx-hint">{hint}</div>' if hint else ''}
            </div>""",
        unsafe_allow_html=True,
    )
