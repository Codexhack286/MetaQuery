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
                    row = {
                        "query_template": str(src.stem) + ":" + str(sel),
                        "selectivity": sel,
                        "plan_hash": cand.get("plan_hash", ""),
                        "est_cost": cand.get("estimated_cost", 0.0),
                        "candidate": cand.get("candidate", ""),
                        "measured_ms": cand.get("measured_ms", 0.0),
                        "correct": bool(cand.get("correct", cand.get("validated", False))),
                        "promoted": bool(cand.get("net_improvement", False)),
                        "validation_ms": entry.get("validation_overhead_ms", 0.0),
                        "net_benefit_ms": cand.get("net_benefit_ms", 0.0),
                    }
                    f.write(json.dumps(row) + "\n")
                    rows += 1
                    if row["promoted"]:
                        promoted += 1
    return {"num_rows": rows, "num_promoted": promoted}

def ml_ready(num_promoted: int, num_templates: int, trials_per_cell: int) -> dict:
    ready = num_promoted >= 10 and num_templates >= 3 and trials_per_cell >= 5
    return {"ready": ready, "num_promoted": num_promoted, "num_templates": num_templates, "trials_per_cell": trials_per_cell}
