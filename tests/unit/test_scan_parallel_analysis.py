from experiments.analyze_scan_parallel import analyze


def _run(query_id: str, process_run: int, arm: str, candidate: list[float]) -> dict:
    baseline = [10.0, 10.1, 9.9]
    return {
        "query_id": query_id,
        "process_run": process_run,
        "native_latencies_ms": baseline,
        "arms": [
            {
                "arm": "native",
                "latencies_ms": baseline,
                "net_benefit_ms": -1.0,
                "rows_verified": True,
                "result_hash_verified": True,
                "plan_divergent": False,
            },
            {
                "arm": arm,
                "latencies_ms": candidate,
                "net_benefit_ms": 10.0,
                "rows_verified": True,
                "result_hash_verified": True,
                "plan_divergent": True,
            },
        ],
    }


def test_analyze_reports_paired_confidence_and_robust_winner():
    rows = [
        _run("scan_common", 1, "workers-4", [8.0, 8.1, 7.9]),
        _run("scan_common", 2, "workers-4", [8.2, 8.0, 8.1]),
    ]

    summary = analyze(rows)[0]

    assert summary["trial_count"] == 6
    assert summary["median_improvement_ms"] == 2.0
    assert summary["bootstrap_ci95_ms"][0] > 0
    assert summary["positive_net_benefit_runs"] == 2
    assert summary["robust_winner"] is True
