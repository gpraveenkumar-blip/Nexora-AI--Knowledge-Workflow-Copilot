"""Backwards-compatible metric helpers.

Pages written before the redesign call ``metric_row([(label, value, hint), ...])``.
That signature still works; it now renders the new KPI cards. New code should use
:func:`frontend.components.layout.kpi_row` and pass dicts with an icon and trend.
"""
from __future__ import annotations

import streamlit as st

from frontend.components import layout

_TONE_CYCLE = ("indigo", "violet", "amber", "green", "cyan", "rose")
_ICON_CYCLE = ("database", "chat", "workflow", "gauge", "activity", "shield")


def metric_card(label: str, value: str, hint: str = "") -> None:
    st.markdown(
        layout.kpi_card(label, value, icon_name="chart", tone="indigo", trend_note=hint),
        unsafe_allow_html=True,
    )


def metric_row(cards, columns: int = 4) -> None:
    """Render cards given as tuples ``(label, value, hint)`` or as dicts."""
    normalised: list[dict] = []
    for index, card in enumerate(cards):
        if isinstance(card, dict):
            normalised.append(card)
            continue
        label, value = card[0], card[1]
        hint = card[2] if len(card) > 2 else ""
        normalised.append({
            "label": label,
            "value": value,
            "note": hint,
            "icon": _ICON_CYCLE[index % len(_ICON_CYCLE)],
            "tone": _TONE_CYCLE[index % len(_TONE_CYCLE)],
        })
    layout.kpi_row(normalised, columns=columns)
