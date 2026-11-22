"""Fresh-root block collection with independent H20/H100 decisions."""
import json
import math
import uuid
from pathlib import Path
from time import perf_counter

from experiments.challenger.journal import Journal
from experiments.challenger.worker import CANDIDATES
from experiments.final_attempt import preflight as preflight_module
from experiments.final_attempt.evaluation import summarize
from experiments.final_attempt.protocol import (
    HORIZONS,
    SEEDS,
    source_hashes,
)
from experiments.final_attempt.protocol import (
    schedule as opportunity_schedule,
)
from experiments.final_attempt.supervisor import run_worker

UNPROMOTED = {"nonpositive_net", "nonpositive_full_cost", "no_distinct_plan"}


def _finite_wall(value) -> float:
    if (not isinstance(value, (int, float)) or isinstance(value, bool)
            or not math.isfinite(value) or value < 0):
        raise ValueError("invalid charged wall")
    return float(value)


def run_block(output: Path, seed: int, preflight, worker,
              now=lambda: perf_counter() * 1000) -> dict:
    """Collect one block; every identity gets its own opportunity and evaluation.

    `preflight()` and `worker(request)` are responsible for their own database
    safety and tagged-session cleanup. All reported worker wall time, including
    startup, journaling and cleanup, is charged. Preflight and final analysis
    are explicitly outside the block collection boundary.
    """
    output = Path(output)
    if output.exists():
        raise FileExistsError("preserve existing experiment output")
    if type(seed) is not int or seed not in SEEDS:
        raise ValueError("seed is outside the registered protocol")
    evidence = preflight()
    try:
        primary, shadow = evidence["primary"], evidence["shadow"]
        preflight_module.validate(primary, shadow, evidence["primary_range"],
                                  evidence["shadow_range"])
    except (KeyError, TypeError) as exc:
        raise ValueError("invalid preflight evidence") from exc
    source = source_hashes()
    order = opportunity_schedule(seed)
    output.mkdir(parents=True, exist_ok=False)
    result = {"status": "incomplete", "seed": seed, "records": []}
    for query, horizon in order:
        result["records"].append({
            "query_id": query, "horizon": horizon, "seed": seed,
            "status": "not_attempted", "optimal": None,
            "opportunity_ms": None, "evaluation_ms": None, "summary": None,
        })
    references = {
        "join_selective": tuple(primary["queries"]["join_selective"]),
        "join_broad": tuple(primary["queries"]["join_broad"]),
        "join_range": tuple(evidence["primary_range"]),
    }
    with Journal(output / "block.jsonl") as journal:
        cursor = now()
        journal.append({
            "kind": "block_start", "protocol": "final-low-overhead-v1", "seed": seed,
            "horizons": list(HORIZONS), "query_order": order,
            "source_sha256": source, "preflight": evidence,
        })
        for record in result["records"]:
            if source_hashes() != source:
                journal.append({"kind": "block_error", "seed": seed,
                                "error_type": "SourceChanged"})
                break
            query, horizon = record["query_id"], record["horizon"]
            journal.append({"kind": "opportunity_start", "query_id": query,
                            "horizon": horizon, "seed": seed})
            try:
                decision = worker({
                    "kind": "opportunity", "query_id": query, "horizon": horizon,
                    "seed": seed, "selected": None,
                })
            except Exception as exc:
                decision = {"status": "error", "error_type": type(exc).__name__}
            if not isinstance(decision, dict):
                decision = {"status": "invalid_decision"}
            stamp = now()
            record["opportunity_ms"] = max(
                0.0, stamp - cursor, _finite_wall(decision.get("wall_ms", 0)),
            )
            cursor = stamp
            journal.append({"kind": "opportunity_end", "query_id": query,
                            "horizon": horizon, "decision": decision,
                            "wall_ms": record["opportunity_ms"]})
            status = decision.get("status")
            selected = decision.get("selected")
            accepted = status == "accepted" and selected in CANDIDATES
            if accepted:
                payload = decision.get("payload") or {}
                saving = (payload.get("decision") or {}).get("saving_ms")
                if (not isinstance(saving, (int, float)) or isinstance(saving, bool)
                        or not math.isfinite(saving) or saving <= 0
                        or saving * horizon <= record["opportunity_ms"]):
                    status, selected, accepted = "nonpositive_full_cost", None, False
            journal.append({"kind": "decision_check", "query_id": query,
                            "horizon": horizon, "status": status,
                            "selected": selected if accepted else None})
            record["decision_status"] = status
            record["optimal"] = selected if accepted else None
            if not accepted and not (status in UNPROMOTED and selected is None):
                record["status"] = status or "invalid_decision"
                journal.append({"kind": "query_end", "query_id": query,
                                "horizon": horizon, "status": record["status"]})
                break
            journal.append({"kind": "evaluation_start", "query_id": query,
                            "horizon": horizon, "selected": record["optimal"]})
            try:
                evaluation = worker({
                    "kind": "evaluation", "query_id": query, "horizon": horizon,
                    "seed": seed, "selected": record["optimal"],
                    "expected": list(references[query]),
                })
            except Exception as exc:
                evaluation = {"status": "error", "error_type": type(exc).__name__}
            if not isinstance(evaluation, dict):
                evaluation = {"status": "invalid_evaluation"}
            stamp = now()
            record["evaluation_ms"] = max(
                0.0, stamp - cursor, _finite_wall(evaluation.get("wall_ms", 0)),
            )
            cursor = stamp
            journal.append({"kind": "evaluation_end", "query_id": query,
                            "horizon": horizon, "evaluation": evaluation,
                            "wall_ms": record["evaluation_ms"]})
            if evaluation.get("status") != "complete":
                record["status"] = evaluation.get("status") or "invalid_evaluation"
                journal.append({"kind": "query_end", "query_id": query,
                                "horizon": horizon, "status": record["status"]})
                break
            payload = evaluation.get("payload") or {}
            try:
                summary = summarize(
                    payload.get("samples"), references[query],
                    record["opportunity_ms"], horizon, seed,
                    record["evaluation_ms"], record["optimal"] is not None,
                )
            except (TypeError, ValueError):
                summary = {"status": "unevaluable", "net_study_ms": None,
                           "net_deployment_ms": None}
            record["summary"] = summary
            if summary.get("status") not in ("evaluable", "unpromoted"):
                record["status"] = "unevaluable"
                journal.append({"kind": "query_end", "query_id": query,
                                "horizon": horizon, "status": record["status"]})
                break
            record["status"] = "complete"
            record["native_ms"] = summary["native_wall_ms"]
            record["policy_ms"] = summary["policy_wall_ms"]
            record["gross_saving_ms"] = summary["gross_saving_ms"]
            record["net_study_ms"] = summary["net_study_ms"]
            record["net_deployment_ms"] = summary["net_deployment_ms"]
            journal.append({"kind": "query_end", "query_id": query,
                            "horizon": horizon, "status": "complete"})
        if (all(record["status"] == "complete" for record in result["records"])
                and source_hashes() == source):
            result["status"] = "complete"
        elif source_hashes() != source:
            journal.append({"kind": "block_error", "seed": seed,
                            "error_type": "SourceChanged"})
        journal.append({"kind": "block_end", "result": json.loads(json.dumps(result))})
    return result


def run_experiment(output: Path, preflight, worker) -> dict:
    """Run exactly three registered blocks into a fresh, preserved root."""
    output = Path(output)
    if output.exists():
        raise FileExistsError("preserve existing experiment output")
    source = source_hashes()
    output.mkdir(parents=True, exist_ok=False)
    result = {"status": "incomplete", "blocks": []}
    with Journal(output / "experiment.jsonl") as journal:
        journal.append({
            "kind": "experiment_start", "protocol": "final-low-overhead-v1",
            "seeds": list(SEEDS), "horizons": list(HORIZONS),
            "source_sha256": source,
            "limitations": [
                "exploratory fixtures used during development",
                "preflight and final report generation excluded from block collection",
                "H20 and H100 are separate decisions and not additive",
            ],
        })
        for seed in SEEDS:
            if source_hashes() != source:
                journal.append({"kind": "block_error", "seed": seed,
                                "error_type": "SourceChanged"})
                break
            try:
                block = run_block(output / f"block-{seed}", seed, preflight, worker)
            except Exception as exc:
                journal.append({"kind": "block_error", "seed": seed,
                                "error_type": type(exc).__name__})
                break
            result["blocks"].append({"seed": seed, "status": block["status"]})
            journal.append({"kind": "block_summary", "seed": seed,
                            "status": block["status"]})
            if block["status"] != "complete":
                break
        if (len(result["blocks"]) == len(SEEDS)
                and all(block["status"] == "complete" for block in result["blocks"])
                and source_hashes() == source):
            result["status"] = "complete"
        journal.append({"kind": "experiment_end", "status": result["status"],
                        "completed_blocks": len(result["blocks"])})
    return result


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    def worker(request):
        block = args.output / f"block-{request['seed']}"
        path = block / (
            f"{request['query_id']}-{request['horizon']}-{request['kind']}.jsonl"
        )
        return run_worker({
            **request, "tag": "mqch_" + uuid.uuid4().hex[:24],
            "journal_path": str(path),
        })

    result = run_experiment(args.output, preflight_module.supervised, worker)
    print(json.dumps({"status": result["status"], "blocks": len(result["blocks"])}))


if __name__ == "__main__":
    raise SystemExit(main())
