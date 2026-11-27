"""Charts, styled to the NEXORA AI visual language.

Smooth splines with translucent area fills, cyan/indigo/violet series, subtle
horizontal grids, and transparent backgrounds so charts sit cleanly inside
cards. Every data point comes from the FastAPI backend — nothing is invented.
"""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

INDIGO = "#4f46e5"
VIOLET = "#7c3aed"
BLUE = "#3b82f6"
CYAN = "#22d3ee"
GREEN = "#10b981"
AMBER = "#f59e0b"
ROSE = "#f43f5e"
GRID = "rgba(122, 134, 153, 0.16)"

PALETTE = [INDIGO, BLUE, CYAN, VIOLET, GREEN, AMBER, ROSE]


def _hex_to_rgba(hex_color: str, alpha: float) -> str:
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return f"rgba(79, 70, 229, {alpha})"
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r}, {g}, {b}, {alpha})"


def _layout(title: str = "", height: int = 260, *, legend: bool = False,
            y_suffix: str = "", x_suffix: str = "") -> dict:
    return {
        "title": {"text": title, "font": {"size": 12, "color": "#7f8ba6"},
                  "x": 0, "xanchor": "left"} if title else None,
        "height": height,
        "margin": {"l": 6, "r": 10, "t": 28 if title else 12, "b": 6},
        "paper_bgcolor": "rgba(0,0,0,0)",
        "plot_bgcolor": "rgba(0,0,0,0)",
        "font": {"size": 11, "family": "Inter, Segoe UI, sans-serif", "color": "#7f8ba6"},
        "hoverlabel": {"bgcolor": "#0b1533", "font": {"color": "#fff", "size": 11},
                       "bordercolor": "#4f46e5"},
        "xaxis": {"gridcolor": "rgba(0,0,0,0)", "zeroline": False, "showline": False,
                  "tickfont": {"size": 10}, "ticksuffix": x_suffix},
        "yaxis": {"gridcolor": GRID, "zeroline": False, "showline": False,
                  "tickfont": {"size": 10}, "ticksuffix": y_suffix, "nticks": 4},
        "showlegend": legend,
        "legend": {"orientation": "h", "yanchor": "bottom", "y": 1.02,
                   "xanchor": "right", "x": 1, "font": {"size": 10}},
    }


def _empty(message: str = "No data in this window yet.") -> None:
    st.markdown(f'<div class="nx-hint">{message}</div>', unsafe_allow_html=True)


def line_chart(rows: list[dict], x: str, y: str, title: str = "", height: int = 240,
               *, suffix: str = "", colour: str = INDIGO) -> None:
    if not rows:
        _empty()
        return
    frame = pd.DataFrame(rows)
    figure = go.Figure(
        go.Scatter(
            x=frame[x], y=frame[y], mode="lines+markers", name=y,
            line={"color": colour, "width": 2.6, "shape": "spline", "smoothing": 0.65},
            marker={"size": 4.5, "color": colour, "line": {"color": "#ffffff", "width": 1}},
            fill="tozeroy", fillcolor=_hex_to_rgba(colour, 0.10),
            hovertemplate="%{x}<br><b>%{y}</b>" + suffix + "<extra></extra>",
        )
    )
    figure.update_layout(**_layout(title, height, y_suffix=suffix))
    st.plotly_chart(figure, width="stretch", config={"displayModeBar": False})


def dual_line_chart(rows: list[dict], x: str, series: list[tuple[str, str, str]],
                    title: str = "", height: int = 260, *, highlight_peak: bool = False) -> None:
    """Two or more smooth area/spline series on one axis — Analytics Overview pattern."""
    if not rows:
        _empty()
        return
    frame = pd.DataFrame(rows)
    figure = go.Figure()
    for idx, (column, label, colour) in enumerate(series):
        if column not in frame:
            continue
        figure.add_trace(
            go.Scatter(
                x=frame[x], y=frame[column], mode="lines", name=label,
                line={"color": colour, "width": 2.7, "shape": "spline", "smoothing": 0.7},
                fill="tozeroy" if idx == 0 else "none",
                fillcolor=_hex_to_rgba(colour, 0.13) if idx == 0 else None,
                hovertemplate=f"{label}: <b>%{{y}}</b><extra></extra>",
            )
        )
    if highlight_peak and series and series[0][0] in frame and len(frame) > 0:
        col0 = series[0][0]
        peak_idx = frame[col0].astype(float).idxmax()
        peak_val = float(frame.loc[peak_idx, col0])
        if peak_val > 0:
            peak_x = frame.loc[peak_idx, x]
            figure.add_trace(
                go.Scatter(
                    x=[peak_x], y=[peak_val], mode="markers", showlegend=False,
                    marker={"size": 9, "color": series[0][2],
                            "line": {"color": "#ffffff", "width": 2}},
                    hoverinfo="skip",
                )
            )
            figure.add_annotation(
                x=peak_x, y=peak_val,
                text=f"<b>Peak: {peak_val:,.0f}</b>",
                showarrow=True, arrowhead=0, ax=0, ay=-26,
                bgcolor="#ffffff", bordercolor="#e5eaf6", borderwidth=1,
                font={"size": 10, "color": "#0b1533"},
            )
    layout = _layout(title, height, legend=True)
    layout["hovermode"] = "x unified"
    figure.update_layout(**layout)
    st.plotly_chart(figure, width="stretch", config={"displayModeBar": False})


def dual_axis_chart(
    rows: list[dict],
    x: str,
    left_col: str,
    left_label: str,
    right_col: str,
    right_label: str,
    *,
    height: int = 260,
) -> None:
    """Reference Observability hero chart: Requests smooth area + Latency dotted curve."""
    if not rows:
        _empty()
        return
    frame = pd.DataFrame(rows)
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    if left_col in frame:
        fig.add_trace(
            go.Scatter(
                x=frame[x], y=frame[left_col], mode="lines+markers", name=left_label,
                line={"color": BLUE, "width": 2.6, "shape": "spline", "smoothing": 0.65},
                marker={"size": 4.5, "color": BLUE},
                fill="tozeroy", fillcolor=_hex_to_rgba(BLUE, 0.11),
                hovertemplate=f"{left_label}: <b>%{{y}}</b><extra></extra>",
            ),
            secondary_y=False,
        )
    if right_col in frame:
        fig.add_trace(
            go.Scatter(
                x=frame[x], y=frame[right_col], mode="lines+markers", name=right_label,
                line={"color": VIOLET, "width": 2.2, "dash": "dot", "shape": "spline", "smoothing": 0.65},
                marker={"size": 4, "color": VIOLET},
                hovertemplate=f"{right_label}: <b>%{{y:.0f}} ms</b><extra></extra>",
            ),
            secondary_y=True,
        )
    layout = _layout("", height, legend=True)
    layout["hovermode"] = "x unified"
    fig.update_layout(**layout)
    fig.update_yaxes(gridcolor=GRID, zeroline=False, showline=False,
                     tickfont={"size": 10}, secondary_y=False)
    fig.update_yaxes(gridcolor="rgba(0,0,0,0)", zeroline=False, showline=False,
                     tickfont={"size": 10}, ticksuffix=" ms", secondary_y=True)
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})


def donut_metric(
    value_ratio: float,
    label: str = "Accuracy",
    breakdown: list[tuple[str, float, str]] | None = None,
    *,
    height: int = 230,
) -> None:
    """Reference Evaluations ring chart with large center percentage."""
    pct = max(0.0, min(100.0, round(float(value_ratio) * 100, 1)))
    if breakdown:
        labels = [b[0] for b in breakdown]
        values = [max(0.0, float(b[1])) for b in breakdown]
        colours = [b[2] for b in breakdown]
        if sum(values) <= 0:
            labels, values, colours = [label, "Remaining"], [pct, max(0.0, 100.0 - pct)], [CYAN, "rgba(122,134,153,0.14)"]
    else:
        labels = [label, "Remaining"]
        values = [pct, max(0.0, 100.0 - pct)]
        colours = [CYAN, "rgba(122,134,153,0.14)"]

    fig = go.Figure(
        go.Pie(
            labels=labels,
            values=values,
            hole=0.72,
            sort=False,
            marker={"colors": colours, "line": {"color": "rgba(255,255,255,0.6)", "width": 1}},
            textinfo="none",
            hovertemplate="%{label}: <b>%{value:.1f}%</b><extra></extra>",
        )
    )
    fig.update_layout(
        height=height,
        margin={"l": 6, "r": 6, "t": 10, "b": 10},
        paper_bgcolor="rgba(0,0,0,0)",
        showlegend=bool(breakdown),
        legend={"orientation": "v", "yanchor": "middle", "y": 0.5, "x": 1.02,
                "font": {"size": 11, "color": "#7f8ba6"}},
        annotations=[{
            "text": f"<b>{pct:.1f}%</b><br><span style='font-size:11px;color:#7f8ba6'>{label}</span>",
            "x": 0.5, "y": 0.5, "font": {"size": 20, "color": "#4f46e5"},
            "showarrow": False,
        }],
    )
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})


def bar_chart(rows: list[dict], x: str, y: str, title: str = "", height: int = 240) -> None:
    if not rows:
        _empty()
        return
    frame = pd.DataFrame(rows)
    figure = go.Figure(
        go.Bar(x=frame[x], y=frame[y], marker={"color": INDIGO, "line": {"width": 0}},
               hovertemplate="%{x}<br><b>%{y}</b><extra></extra>")
    )
    figure.update_layout(**_layout(title, height))
    st.plotly_chart(figure, width="stretch", config={"displayModeBar": False})


def grouped_bars(rows: list[dict], x: str, series: list[str], title: str = "",
                 height: int = 260) -> None:
    if not rows:
        _empty()
        return
    frame = pd.DataFrame(rows)
    figure = go.Figure()
    for name, colour in zip(series, [INDIGO, CYAN, VIOLET, GREEN], strict=False):
        if name in frame:
            figure.add_bar(x=frame[x], y=frame[name], name=name,
                           marker={"color": colour, "line": {"width": 0}})
    layout = _layout(title, height, legend=True)
    layout["barmode"] = "group"
    layout["bargap"] = 0.42
    layout["bargroupgap"] = 0.14
    figure.update_layout(**layout)
    st.plotly_chart(figure, width="stretch", config={"displayModeBar": False})


def comparison_bars(labels: list[str], values: list[float], title: str = "",
                    height: int = 240, *, suffix: str = "%") -> None:
    """Reference Evaluations vertical comparison bars in blue-indigo-cyan tones."""
    if not labels:
        _empty()
        return
    palette = [BLUE, INDIGO, VIOLET, CYAN, GREEN, AMBER]
    colours = [palette[index % len(palette)] for index in range(len(labels))]
    figure = go.Figure(
        go.Bar(
            x=labels, y=values,
            marker={"color": colours, "line": {"width": 0}},
            text=[f"{value:.0f}{suffix}" if value >= 10 else f"{value:.1f}{suffix}" for value in values],
            textposition="outside", textfont={"size": 10},
            hovertemplate="%{x}<br><b>%{y:.1f}" + suffix + "</b><extra></extra>",
        )
    )
    layout = _layout(title, height, y_suffix=suffix)
    layout["bargap"] = 0.48
    if suffix == "%":
        layout["yaxis"]["range"] = [0, 114]
    figure.update_layout(**layout)
    st.plotly_chart(figure, width="stretch", config={"displayModeBar": False})


def gauge_row(metrics: list[tuple[str, float, float]], title: str = "") -> None:
    """Score dials for evaluation metrics: (label, value, target)."""
    if not metrics:
        return
    columns = st.columns(len(metrics), gap="small")
    for column, (label, value, target) in zip(columns, metrics, strict=False):
        with column:
            passing = value >= target
            figure = go.Figure(
                go.Indicator(
                    mode="gauge+number",
                    value=round(float(value) * 100, 1),
                    number={"suffix": "%", "font": {"size": 19, "color": "#4f46e5"}},
                    gauge={
                        "axis": {"range": [0, 100], "tickwidth": 0,
                                 "tickcolor": "rgba(0,0,0,0)", "tickfont": {"size": 8}},
                        "bar": {"color": GREEN if passing else AMBER, "thickness": 0.28},
                        "bgcolor": "rgba(122,134,153,0.12)",
                        "borderwidth": 0,
                        "threshold": {"line": {"color": VIOLET, "width": 2},
                                      "thickness": 0.8, "value": target * 100},
                    },
                    title={"text": label, "font": {"size": 11, "color": "#7f8ba6"}},
                )
            )
            figure.update_layout(height=154, margin={"l": 12, "r": 12, "t": 38, "b": 4},
                                 paper_bgcolor="rgba(0,0,0,0)")
            st.plotly_chart(figure, width="stretch", config={"displayModeBar": False})


def score_bars(rows: list[tuple[str, float]], title: str = "") -> None:
    """Horizontal percentage bars for the metric list."""
    if not rows:
        return
    labels = [row[0] for row in rows]
    values = [round(row[1] * 100, 1) for row in rows]
    figure = go.Figure(
        go.Bar(x=values, y=labels, orientation="h",
               marker={"color": INDIGO, "line": {"width": 0}},
               text=[f"{value:.0f}%" for value in values], textposition="outside",
               textfont={"size": 10}, hovertemplate="%{y}<br><b>%{x}%</b><extra></extra>")
    )
    layout = _layout(title, max(200, 32 * len(rows)))
    layout["xaxis"] = {"range": [0, 114], "gridcolor": GRID, "zeroline": False,
                       "ticksuffix": "%", "tickfont": {"size": 10}}
    layout["yaxis"] = {"gridcolor": "rgba(0,0,0,0)", "automargin": True,
                       "tickfont": {"size": 10}}
    layout["margin"] = {"l": 6, "r": 32, "t": 8, "b": 6}
    figure.update_layout(**layout)
    st.plotly_chart(figure, width="stretch", config={"displayModeBar": False})


def sparkline(rows: list[dict], x: str, y: str, colour: str = INDIGO) -> None:
    """A minimal trend line for inside a card."""
    if not rows:
        return
    frame = pd.DataFrame(rows)
    figure = go.Figure(
        go.Scatter(x=frame[x], y=frame[y], mode="lines",
                   line={"color": colour, "width": 2, "shape": "spline"},
                   fill="tozeroy", fillcolor=_hex_to_rgba(colour, 0.12),
                   hovertemplate="%{x}<br><b>%{y}</b><extra></extra>")
    )
    layout = _layout("", 88)
    layout["margin"] = {"l": 0, "r": 0, "t": 4, "b": 0}
    layout["xaxis"]["showticklabels"] = False
    layout["yaxis"]["showticklabels"] = False
    layout["yaxis"]["nticks"] = 2
    figure.update_layout(**layout)
    st.plotly_chart(figure, width="stretch", config={"displayModeBar": False})
