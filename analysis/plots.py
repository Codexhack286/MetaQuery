"""Plotly-based publication-quality plots for AdaptiveDB experiments."""
from __future__ import annotations

from typing import Sequence

import plotly.graph_objects as go
import plotly.express as px
import pandas as pd


# ── Color palette (consistent across paper figures) ──────────────────────────
COLORS = {
    "native": "#a0aec0",
    "static_threshold": "#63b3ed",
    "adaptivedb": "#667eea",
    "oracle": "#68d391",
    "regression": "#fc8181",
}

LAYOUT_DEFAULTS = dict(
    plot_bgcolor="#ffffff",
    paper_bgcolor="#ffffff",
    font=dict(family="Inter, sans-serif", size=12),
    margin=dict(t=40, b=60, l=60, r=20),
)


def plot_latency_cdf(
    latency_series: dict[str, Sequence[float]],
    title: str = "CDF of Query Latency",
    x_label: str = "Latency (ms)",
) -> go.Figure:
    """
    CDF plot comparing latency distributions across methods.

    Args:
        latency_series: dict of method_name → list of latencies
    """
    fig = go.Figure()
    for name, latencies in latency_series.items():
        sorted_lat = sorted(latencies)
        n = len(sorted_lat)
        cdf = [(i + 1) / n for i in range(n)]
        fig.add_trace(go.Scatter(
            x=sorted_lat, y=cdf,
            mode="lines",
            name=name,
            line=dict(color=COLORS.get(name.lower().replace(" ", "_"), "#a0aec0"), width=2),
        ))
    fig.update_layout(
        title=title,
        xaxis_title=x_label,
        yaxis_title="Cumulative Fraction",
        **LAYOUT_DEFAULTS,
    )
    return fig


def plot_net_speedup_bar(
    methods: Sequence[str],
    net_speedups: Sequence[float],
    title: str = "Net Speedup vs Native PostgreSQL",
) -> go.Figure:
    """Bar chart of net speedup (after overhead) per method."""
    colors = [COLORS.get(m.lower().replace(" ", "_"), "#667eea") for m in methods]
    fig = go.Figure(go.Bar(
        x=list(methods),
        y=list(net_speedups),
        marker_color=colors,
        text=[f"{s:.2f}x" for s in net_speedups],
        textposition="outside",
    ))
    fig.add_hline(y=1.0, line_dash="dash", line_color="#a0aec0", annotation_text="baseline")
    fig.update_layout(
        title=title,
        yaxis_title="Net Speedup (×)",
        **LAYOUT_DEFAULTS,
    )
    return fig


def plot_workload_latency_timeline(
    df: pd.DataFrame,
    event_markers: list[dict] | None = None,
    title: str = "Workload Latency Over Time",
) -> go.Figure:
    """
    Line plot of latency over time with optional drift event markers.

    Args:
        df: DataFrame with columns ['timestamp', 'latency_ms', 'method']
        event_markers: list of {'timestamp': ..., 'label': ...} for drift annotations
    """
    fig = px.line(
        df, x="timestamp", y="latency_ms", color="method",
        color_discrete_map=COLORS,
        title=title,
        labels={"latency_ms": "Latency (ms)", "timestamp": "Time"},
    )
    if event_markers:
        for marker in event_markers:
            fig.add_vline(
                x=marker["timestamp"],
                line_dash="dot",
                line_color="#f6ad55",
                annotation_text=marker.get("label", "Drift"),
                annotation_position="top",
            )
    fig.update_layout(**LAYOUT_DEFAULTS)
    return fig


def plot_optimization_overhead_breakdown(
    labels: Sequence[str],
    values_ms: Sequence[float],
    title: str = "Optimization Overhead Breakdown",
) -> go.Figure:
    """Donut chart of optimization overhead components."""
    fig = go.Figure(go.Pie(
        labels=list(labels),
        values=list(values_ms),
        hole=0.5,
        marker_colors=["#667eea", "#764ba2", "#63b3ed", "#68d391", "#f6ad55"],
    ))
    fig.update_layout(
        title=title,
        **{k: v for k, v in LAYOUT_DEFAULTS.items() if k != "margin"},
    )
    return fig


def plot_win_loss_count(
    methods: Sequence[str],
    wins: Sequence[int],
    losses: Sequence[int],
    title: str = "Win / Loss Count vs Native PostgreSQL",
) -> go.Figure:
    """Grouped bar chart of win/loss counts per method."""
    fig = go.Figure()
    fig.add_trace(go.Bar(name="Wins", x=list(methods), y=list(wins), marker_color="#68d391"))
    fig.add_trace(go.Bar(name="Losses", x=list(methods), y=list(losses), marker_color="#fc8181"))
    fig.update_layout(
        barmode="group",
        title=title,
        yaxis_title="Query Count",
        **LAYOUT_DEFAULTS,
    )
    return fig
