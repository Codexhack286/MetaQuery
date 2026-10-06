"""Generate the six paper/demo figures from saved (gitignored) result files.

No Docker needed — everything reads from experiments/results/ and
.superpowers/runs/. Outputs self-contained HTML to
experiments/results/figures/ (kaleido is not installed, so no PNGs).

Figures:
  1. speedup_vs_selectivity.html — nested/native speedup per fixture.
  2. estimate_vs_measured.html — est_cost_ratio vs measured speedup scatter.
  3. amortization.html — cumulative net benefit vs reps + break-even marker.
  4. overhead_breakdown.html — where the 20-rep window time goes (donut).
  5. gate_funnel.html — observed → gated → validated → promoted per workload.
  6. feature_signal.html — MI/AUC bars from traces-v4-signal.json.

Usage: uv run python experiments/make_figures.py [--outdir PATH]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import plotly.graph_objects as go

from analysis.plots import (
    LAYOUT_DEFAULTS,
    plot_optimization_overhead_breakdown,
)

RESULTS = Path("experiments/results")
RUNS = Path(".superpowers/runs")

SWEEP_FILES = {
    "small (10k/100k)": ["small-seed42", "small-seed43", "small-seed44"],
    "medium (100k/1M)": ["medium-seed42", "medium-seed43", "medium-seed44", "medium-seed45"],
    "large (200k/2M)": ["large-seed42", "large-seed43"],
}
SIZE_COLORS = {"small (10k/100k)": "#63b3ed", "medium (100k/1M)": "#667eea", "large (200k/2M)": "#764ba2"}

# Measured five-trial record, join_selective, medium seed 42.
# T1/T2 from console logs (research log), T3/T4/T5 from archived per-query JSONs:
# T1 38.100-15.990, T2 39.700-14.245, T3 36.909-14.670,
# T4 38.081-14.178, T5 36.261-14.394 (native_avg - heuristic_avg, ms/rep).
TRIAL_SAVINGS = [22.110, 25.455, 22.239, 23.903, 21.867]  # ms/rep
TRIAL_OVERHEADS = [352.9, 360.4, 351.876, 359.3, 357.1]  # selective validation ms
BROAD_OVERHEAD_MEAN = 1814.0  # rejected-candidate validation, join_broad


def _sweep_entries():
    out = []
    for size, stems in SWEEP_FILES.items():
        for stem in stems:
            path = RESULTS / "join-sweep" / f"{stem}.json"
            if not path.exists():
                continue
            for entry in json.loads(path.read_text()):
                out.append((size, stem, entry))
    return out


def fig_speedup_vs_selectivity() -> go.Figure:
    fig = go.Figure()
    for size, stems in SWEEP_FILES.items():
        for j, stem in enumerate(stems):
            path = RESULTS / "join-sweep" / f"{stem}.json"
            if not path.exists():
                continue
            xs, ys = [], []
            for entry in json.loads(path.read_text()):
                nested = next(c for c in entry["candidates"] if c["candidate"] == "nested_only")
                xs.append(entry["selectivity_percent"])
                ys.append(entry["baseline_ms"] / max(nested["measured_ms"], 1e-9))
            order = sorted(range(len(xs)), key=lambda i: xs[i])
            fig.add_trace(go.Scatter(
                x=[xs[i] for i in order], y=[ys[i] for i in order],
                mode="lines+markers", name=f"{size} {stem.split('-')[-1]}",
                line=dict(color=SIZE_COLORS[size], width=2, dash="solid" if j == 0 else "dot"),
            ))
    fig.add_hline(y=1.0, line_dash="dash", line_color="#a0aec0", annotation_text="native parity")
    fig.update_layout(title="Nested-loop speedup vs native across sizes/seeds",
                      xaxis_title="Selectivity (%)", yaxis_title="Speedup (native / nested)",
                      **LAYOUT_DEFAULTS)
    return fig


def fig_estimate_vs_measured() -> go.Figure:
    rows = [json.loads(line) for line in (RUNS / "traces-v4.jsonl").read_text().splitlines()]
    px, py, pc = [], [], []
    for r in rows:
        if r["est_cost_ratio"] is None or r["baseline_ms"] in (None, 0):
            continue
        speedup = (r["baseline_ms"] - r["measured_ms"]) / max(r["baseline_ms"], 1e-9)
        px.append(r["est_cost_ratio"])
        py.append(speedup)
        pc.append("promoted" if r["promoted"] else "rejected")
    fig = go.Figure()
    for label, color in (("promoted", "#68d391"), ("rejected", "#fc8181")):
        xs = [x for x, c in zip(px, pc, strict=True) if c == label]
        ys = [y for y, c in zip(py, pc, strict=True) if c == label]
        fig.add_trace(go.Scatter(x=xs, y=ys, mode="markers", name=label,
                                 marker=dict(color=color, size=6, opacity=0.7)))
    fig.add_vline(x=1.0, line_dash="dash", line_color="#a0aec0",
                  annotation_text="planner parity")
    fig.add_hline(y=0.0, line_dash="dash", line_color="#a0aec0")
    fig.update_layout(title="Planner estimate vs measured outcome (FN quadrant populated)",
                      xaxis_title="est_cost_ratio (candidate / native)",
                      yaxis_title="Measured speedup ((native - cand) / native)",
                      **LAYOUT_DEFAULTS)
    return fig


def fig_amortization() -> go.Figure:
    import numpy as np

    reps = list(range(1, 101))
    fig = go.Figure()
    for i, (saving, overhead) in enumerate(zip(TRIAL_SAVINGS, TRIAL_OVERHEADS, strict=True)):
        fig.add_trace(go.Scatter(
            x=reps, y=[saving * r - overhead for r in reps],
            mode="lines", name=f"trial {i + 1}",
            line=dict(width=1.5, dash="dot" if i > 0 else "solid",
                      color="#667eea" if i == 0 else "#a0aec0"),
        ))
    mean_saving = float(np.mean(TRIAL_SAVINGS))
    mean_overhead = float(np.mean(TRIAL_OVERHEADS))
    breakeven = mean_overhead / mean_saving
    fig.add_vline(x=breakeven, line_dash="dash", line_color="#f6ad55",
                  annotation_text=f"break-even ≈ {breakeven:.0f} reps")
    fig.add_hline(y=0.0, line_dash="dash", line_color="#a0aec0")
    fig.update_layout(title="Cumulative net benefit vs repetitions (selective join)",
                      xaxis_title="Repetitions", yaxis_title="Net benefit (ms)",
                      **LAYOUT_DEFAULTS)
    return fig


def fig_overhead_breakdown() -> go.Figure:
    import numpy as np

    saved = float(np.mean(TRIAL_SAVINGS)) * 20
    selective_ovh = float(np.mean(TRIAL_OVERHEADS))
    return plot_optimization_overhead_breakdown(
        ["query time saved (20 reps)", "selective validation (pays off)",
         "broad rejected validation (sunk)"],
        [saved, selective_ovh, BROAD_OVERHEAD_MEAN],
        title="Where the 20-rep window goes (mean of 5 trials)",
    )


def fig_gate_funnel() -> go.Figure:
    stages = ["observed", "gated", "validated", "promoted"]
    # Counts from saved summaries + heuristic outputs (matrix T3 file).
    workloads = {
        "join-crossover (matrix)": [2, 2, 2, 1],
        "scan-selectivity": [3, 1, 1, 0],
        "misestimation": [1, 1, 1, 0],
    }
    fig = go.Figure()
    colors = ["#a0aec0", "#63b3ed", "#667eea", "#68d391"]
    for workload, counts in workloads.items():
        fig.add_trace(go.Bar(name=workload, x=stages, y=counts,
                             marker_color=colors, opacity=0.85))
    fig.update_layout(barmode="group", title="Gate funnel per workload (selectivity in action)",
                      yaxis_title="Query count", **LAYOUT_DEFAULTS)
    return fig


def fig_feature_signal() -> go.Figure:
    report = json.loads((RESULTS / "traces-v4-signal.json").read_text())
    feats = report["enriched"]["features"]
    names = [n.replace("plan_", "").replace("_", " ") for n in feats]
    mi = [feats[n]["mutual_info"] for n in feats]
    order = sorted(range(len(names)), key=lambda i: mi[i], reverse=True)
    fig = go.Figure(go.Bar(
        x=[names[i] for i in order], y=[mi[i] for i in order],
        marker_color="#667eea", text=[f"{mi[i]:.3f}" for i in order],
        textposition="outside",
    ))
    fig.update_layout(title="Feature signal: mutual information vs promoted (enriched rows)",
                      yaxis_title="Mutual information", **LAYOUT_DEFAULTS)
    return fig


FIGURES = {
    "1-speedup-vs-selectivity": fig_speedup_vs_selectivity,
    "2-estimate-vs-measured": fig_estimate_vs_measured,
    "3-amortization": fig_amortization,
    "4-overhead-breakdown": fig_overhead_breakdown,
    "5-gate-funnel": fig_gate_funnel,
    "6-feature-signal": fig_feature_signal,
}


DASHBOARD_TITLE = "MetaQuery — evidence figures (all generated, all from saved results)"

SECTION_NOTES = {
    "1-speedup-vs-selectivity": "Nested-loop speedup vs native per fixture size/seed. Advantage fades with row count; stays above parity at 25%.",
    "2-estimate-vs-measured": "Each point is one traced candidate. Promoted points in the planner-says-worse half are the false-negative phenomenon.",
    "3-amortization": "Cumulative net benefit per measured trial (selective join). Break-even ≈16 reps; short windows stay negative.",
    "4-overhead-breakdown": "Mean 20-rep window: query time saved vs validation that pays off vs sunk rejected-candidate validation.",
    "5-gate-funnel": "Selectivity in action: most observed queries never reach validation; controls promote nothing.",
    "6-feature-signal": "Mutual information vs promoted. Estimated cost is anti-predictive (see research log Phase 1).",
}


def write_dashboard(figs: dict[str, object], path: Path) -> None:
    from plotly.io import to_html

    parts = [
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        f"<title>{DASHBOARD_TITLE}</title>"
        "<style>body{font-family:Inter,sans-serif;max-width:1100px;margin:auto;padding:24px;}"
        "section{margin-bottom:48px;}h2{margin-bottom:4px;}p.note{color:#555;}</style>"
        "</head><body>",
        f"<h1>{DASHBOARD_TITLE}</h1>",
        "<p>Regenerate with <code>uv run python experiments/make_figures.py</code>. "
        "Every point traces to a saved result file; see research log for provenance.</p>",
    ]
    for name in FIGURES:
        fig = figs[name]
        parts.append(f"<section><h2>{name}</h2><p class='note'>{SECTION_NOTES[name]}</p>")
        parts.append(to_html(fig, include_plotlyjs="cdn", full_html=False))
        parts.append("</section>")
    parts.append("</body></html>")
    path.write_text("\n".join(parts), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outdir", type=Path, default=RESULTS / "figures")
    args = parser.parse_args()
    args.outdir.mkdir(parents=True, exist_ok=True)
    figs = {}
    for name, fn in FIGURES.items():
        fig = fn()
        figs[name] = fig
        path = args.outdir / f"{name}.html"
        fig.write_html(str(path), include_plotlyjs="cdn")
        print(f"wrote {path} ({len(fig.data)} traces)")
    dashboard = args.outdir / "index.html"
    write_dashboard(figs, dashboard)
    print(f"wrote {dashboard} ({len(figs)} figures combined)")


if __name__ == "__main__":
    main()

