"""Trace dataset builder — freeze proof traces, enforce ML-readiness gate. No training here."""
from __future__ import annotations

import json
from pathlib import Path


def build_traces(result_files: list[Path], out_path: Path) -> dict:
    rows = 0
    promoted = 0
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w") as f:
        for src in result_files:
            data = json.loads(Path(src).read_text())
            items = data if isinstance(data, list) else data.get("queries", [])
            for entry in items:
                sel = entry.get("selectivity_percent", -1)
                for cand in entry.get("candidates", entry.get("candidate_evaluations", [])):
                    improvement = cand.get("net_improvement", cand.get("measured_improvement", False))
                    correct = bool(cand.get("correct", cand.get("validated", False)))
                    raw_benefit = cand.get("net_benefit_ms", 0.0)
                    benefit_val = raw_benefit if raw_benefit is not None else 0.0
                    benefit_ok = benefit_val > 0 or (
                        "net_benefit_ms" not in cand
                        and "net_improvement" not in cand
                        and bool(cand.get("measured_improvement", False))
                    )
                    is_promoted = bool(improvement) and correct and benefit_ok
                    measured = cand.get("measured_ms", 0.0)
                    measured_val = measured if measured is not None else 0.0
                    benefit_raw = cand.get("net_benefit_ms", 0.0)
                    # Baseline-relative + plan-shape enrichment (may be absent
                    # in older files — None preserves backward compat).
                    plan = cand.get("plan", {}) or {}
                    row = {
                        # Namespace by parent dir: same-stem files in different
                        # result dirs (e.g. scan vs misestimation heuristic
                        # runs, join-sweep vs shop-sweep results.json) are
                        # distinct templates. split_by_template keys on the
                        # part before ":" so this stays compatible.
                        "query_template": f"{src.parent.name}/{src.stem}:{sel}",
                        "selectivity": sel,
                        "plan_hash": cand.get("plan_hash", ""),
                        "est_cost": cand.get("estimated_cost", 0.0),
                        "actual_ms": measured_val,
                        "candidate": cand.get("candidate", ""),
                        "measured_ms": measured_val,
                        "correct": correct,
                        "promoted": is_promoted,
                        "validation_ms": entry.get("validation_overhead_ms", 0.0),
                        "net_benefit_ms": benefit_raw if benefit_raw is not None else 0.0,
                        "baseline_cost": entry.get("baseline_cost"),
                        "baseline_ms": entry.get("baseline_ms"),
                        "est_cost_ratio": cand.get("est_cost_ratio"),
                        "est_rows_ratio": cand.get("est_rows_ratio"),
                        "plan_num_joins": plan.get("plan_num_joins"),
                        "plan_has_hashjoin": plan.get("plan_has_hashjoin"),
                        "plan_has_mergejoin": plan.get("plan_has_mergejoin"),
                        "plan_has_nestloop": plan.get("plan_has_nestloop"),
                        "plan_num_aggs": plan.get("plan_num_aggs"),
                        "plan_num_sorts": plan.get("plan_num_sorts"),
                        "plan_est_rows": plan.get("plan_est_rows"),
                    }
                    f.write(json.dumps(row) + "\n")
                    rows += 1
                    if row["promoted"]:
                        promoted += 1
    return {"num_rows": rows, "num_promoted": promoted}


def split_by_template(traces_path: Path, held_out: list[str], out_train: Path, out_test: Path) -> dict:
    train_rows = 0
    test_rows = 0
    out_train.parent.mkdir(parents=True, exist_ok=True)
    out_test.parent.mkdir(parents=True, exist_ok=True)
    with Path(traces_path).open() as src, out_train.open("w") as ftrain, out_test.open("w") as ftest:
        for line in src:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            prefix = str(row.get("query_template", "")).split(":")[0]
            if prefix in held_out:
                ftest.write(json.dumps(row) + "\n")
                test_rows += 1
            else:
                ftrain.write(json.dumps(row) + "\n")
                train_rows += 1
    return {"train_rows": train_rows, "test_rows": test_rows}

def ml_ready(num_promoted: int, num_templates: int, trials_per_cell: int) -> dict:
    ready = num_promoted >= 10 and num_templates >= 3 and trials_per_cell >= 5
    return {"ready": ready, "num_promoted": num_promoted, "num_templates": num_templates, "trials_per_cell": trials_per_cell}
