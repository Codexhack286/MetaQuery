"""Offline verification of frozen final-attempt evidence; never overwrites it."""
import json
import math
from pathlib import Path

from experiments.challenger.journal import read_journal

from . import preflight as preflight_module
from .evaluation import summarize as summarize_samples
from .protocol import HORIZONS, QUERIES, SEEDS, schedule

SUMMARY_FIELDS = ("native_wall_ms", "policy_wall_ms", "gross_saving_ms",
                  "opportunity_ms", "evaluation_wall_ms", "study_overhead_ms",
                  "net_deployment_ms", "net_study_ms")


def _finite(value) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value) and value >= 0)


def _expect(condition, reason: str) -> None:
    if not condition:
        raise ValueError(reason)


def _block_seed(path: Path) -> int:
    try:
        return int(path.name.removeprefix("block-"))
    except ValueError as exc:
        raise ValueError("invalid_block_name") from exc


def _references(start: dict) -> dict:
    evidence = start.get("preflight")
    _expect(isinstance(evidence, dict), "invalid_preflight")
    primary, shadow = evidence.get("primary"), evidence.get("shadow")
    try:
        preflight_module.validate(primary, shadow, evidence.get("primary_range"),
                                  evidence.get("shadow_range"))
    except (ValueError, KeyError, TypeError) as exc:
        raise ValueError("invalid_preflight") from exc
    return {
        "join_selective": tuple(primary["queries"]["join_selective"]),
        "join_broad": tuple(primary["queries"]["join_broad"]),
        "join_range": tuple(evidence["primary_range"]),
    }


def _single(events: list[dict], kind: str, seed: int, query: str, horizon: int) -> dict:
    found = [event for event in events
             if event.get("kind") == kind and event.get("query_id") == query
             and event.get("horizon") == horizon]
    _expect(len(found) == 1, f"missing_{kind}")
    return found[0]


def _verify_identity(events: list[dict], start: dict, record: dict, seed: int) -> dict:
    query, horizon = record.get("query_id"), record.get("horizon")
    _expect(query in QUERIES and horizon in HORIZONS, "unknown_identity")
    _expect(record.get("seed") == seed, "seed_mismatch")
    _expect(record.get("status") == "complete", "record_incomplete")
    check = _single(events, "decision_check", seed, query, horizon)
    opportunity = _single(events, "opportunity_end", seed, query, horizon)
    evaluation = _single(events, "evaluation_end", seed, query, horizon)
    _single(events, "query_end", seed, query, horizon)
    _expect(_finite(opportunity.get("wall_ms")), "invalid_opportunity_wall")
    _expect(_finite(evaluation.get("wall_ms")), "invalid_evaluation_wall")
    selected = check.get("selected")
    promoted = selected is not None
    _expect(not promoted or (check.get("status") == "accepted"
                             and selected == record.get("optimal")),
            "invalid_decision")
    _expect(promoted or check.get("status") in {
        "nonpositive_net", "nonpositive_full_cost", "no_distinct_plan",
    }, "invalid_decision")
    payload = evaluation.get("evaluation")
    _expect(isinstance(payload, dict) and payload.get("status") == "complete",
            "evaluation_incomplete")
    samples = (payload.get("payload") or {}).get("samples")
    recomputed = summarize_samples(samples, _references(start)[query],
                           opportunity["wall_ms"], horizon, seed,
                           evaluation["wall_ms"], promoted)
    summary = record.get("summary")
    _expect(isinstance(summary, dict), "missing_summary")
    for field in SUMMARY_FIELDS:
        _expect(summary.get(field) == recomputed.get(field), "summary_mismatch")
    _expect(summary.get("status") == recomputed.get("status"), "summary_mismatch")
    return {"query_id": query, "horizon": horizon, "seed": seed,
            "status": summary["status"], "gross_saving_ms": summary["gross_saving_ms"],
            "native_wall_ms": summary["native_wall_ms"],
            "policy_wall_ms": summary["policy_wall_ms"],
            "opportunity_ms": opportunity["wall_ms"],
            "evaluation_wall_ms": evaluation["wall_ms"],
            "study_overhead_ms": summary["study_overhead_ms"],
            "net_deployment_ms": summary["net_deployment_ms"],
            "net_study_ms": summary["net_study_ms"]}


def _load_block(path: Path) -> dict:
    seed = _block_seed(path)
    _expect(seed in SEEDS, "unregistered_seed")
    records = read_journal(path / "block.jsonl")
    _expect(len(records) >= 2, "empty_block")
    events = [record["event"] for record in records]
    start, end = events[0], events[-1]
    _expect(start.get("kind") == "block_start", "missing_block_start")
    _expect(end.get("kind") == "block_end", "missing_block_end")
    _expect(start.get("protocol") == "final-low-overhead-v1", "wrong_protocol")
    _expect(start.get("seed") == seed, "seed_mismatch")
    _expect(start.get("query_order") == [list(item) for item in schedule(seed)],
            "wrong_order")
    source = start.get("source_sha256")
    _expect(isinstance(source, dict) and source and all(
        isinstance(key, str) and isinstance(value, str) and len(value) == 64
        for key, value in source.items()), "missing_source_hashes")
    result = end.get("result")
    _expect(isinstance(result, dict) and result.get("status") == "complete",
            "block_incomplete")
    block_records = result.get("records")
    _expect(isinstance(block_records, list) and len(block_records) == 6,
            "wrong_identity_count")
    _expect([[row.get("query_id"), row.get("horizon")] for row in block_records]
            == [list(item) for item in schedule(seed)], "wrong_identity_order")
    verified = [_verify_identity(events[1:-1], start, row, seed)
                for row in block_records]
    return {"seed": seed, "source": source, "verified": verified}


def summarize(root: Path) -> dict:
    """Read every block journal and report only qualified per-identity results."""
    root = Path(root)
    paths = sorted((path for path in root.glob("block-*") if path.is_dir()),
                   key=lambda path: path.name)
    blocks, censored = [], []
    seen = set()
    for path in paths:
        try:
            seed = _block_seed(path)
            _expect(seed not in seen, "duplicate_seed")
            seen.add(seed)
            blocks.append(_load_block(path))
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
            reason = str(exc) or type(exc).__name__
            try:
                seed = _block_seed(path)
            except ValueError:
                seed = None
            censored.append({"seed": seed, "reason": reason})
    for seed in sorted(set(SEEDS) - seen):
        censored.append({"seed": seed, "reason": "missing_block"})
    sources = {json.dumps(block["source"], sort_keys=True) for block in blocks}
    if len(sources) > 1:
        counts = {json.dumps(block["source"], sort_keys=True): 0 for block in blocks}
        for block in blocks:
            counts[json.dumps(block["source"], sort_keys=True)] += 1
        reference = max(counts, key=counts.get)
        kept = []
        for block in blocks:
            if json.dumps(block["source"], sort_keys=True) == reference:
                kept.append(block)
            else:
                censored.append({"seed": block["seed"], "reason": "source_changed"})
        blocks = kept
    results = []
    for query in QUERIES:
        for horizon in HORIZONS:
            rows = [row for block in blocks for row in block["verified"]
                    if (row["query_id"], row["horizon"]) == (query, horizon)]
            row = {"query_id": query, "horizon": horizon, "blocks": len(rows)}
            for field in ("native_wall_ms", "policy_wall_ms", "gross_saving_ms",
                          "opportunity_ms", "evaluation_wall_ms",
                          "study_overhead_ms", "net_deployment_ms", "net_study_ms"):
                row[field] = sum(item[field] for item in rows) if rows else None
            row["block_gross_saving_ms"] = [item["gross_saving_ms"] for item in rows]
            row["block_net_deployment_ms"] = [item["net_deployment_ms"] for item in rows]
            row["status"] = ("complete" if len(rows) == 3 else "incomplete")
            results.append(row)
    complete = (not censored and len(blocks) == 3
                and all(row["blocks"] == 3 for row in results))
    positive = complete and all(
        row["net_deployment_ms"] is not None and row["net_deployment_ms"] > 0
        for row in results
    )
    return {
        "status": "complete" if complete else "incomplete",
        "blocks": [{"seed": block["seed"], "status": "complete"} for block in blocks],
        "censored": censored,
        "results": results,
        "claim": {
            "cost_complete_improvement": bool(positive),
            "scope": "per query/horizon only; H20 and H100 are not additive; "
                     "no whole-workload projection",
            "exclusions": "preflight and report generation are outside collection; "
                          "study overhead is disclosed separately",
        },
    }


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    result = summarize(args.root)
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "complete" else 1


if __name__ == "__main__":
    raise SystemExit(main())
