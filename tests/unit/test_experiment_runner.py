"""Unit tests for aggregate experiment reporting."""
from __future__ import annotations

import json

from experiments.run_experiment import summarize_results


def test_summarize_results_includes_optimization_overhead(tmp_path):
    (tmp_path / "native_baseline.json").write_text(json.dumps([
        {"latencies_ms": [10.0, 10.0]},
    ]))
    (tmp_path / "heuristic_adaptive.json").write_text(json.dumps({
        "queries": [{"latencies_ms": [5.0, 5.0], "gated": True, "promoted": True}],
        "total_validation_overhead_ms": 12.0,
    }))

    summary = summarize_results(tmp_path, runs=2)

    assert summary["native"]["total_query_time_ms"] == 20.0
    assert summary["heuristic_adaptive"]["end_to_end_time_ms"] == 22.0
    assert summary["heuristic_adaptive"]["net_speedup"] == -0.1