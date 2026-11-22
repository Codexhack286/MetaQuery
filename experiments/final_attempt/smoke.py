"""Explicitly unpooled, shortened smoke run; never part of the registered blocks."""
import argparse
import json
import uuid
from pathlib import Path

from experiments.challenger.journal import Journal
from experiments.challenger.worker import CANDIDATES
from experiments.final_attempt import preflight as preflight_module
from experiments.final_attempt.evaluation import schedule
from experiments.final_attempt.protocol import HORIZONS, QUERIES, SEEDS, source_hashes
from experiments.final_attempt.supervisor import run_worker

UNPROMOTED = {"nonpositive_net", "nonpositive_full_cost", "no_distinct_plan"}
SMOKE_HORIZON = HORIZONS[0]
SMOKE_SEED = SEEDS[0]


def run(output: Path, preflight=preflight_module.supervised, worker=run_worker,
        query: str = "join_range", pairs: int = 2) -> dict:
    """Run one real opportunity and a two-pair evaluation, labelled as smoke.

    The shortened evaluation cannot produce registered-protocol or pooled
    evidence. The parent still verifies tagged-session cleanup and charges the
    supervised worker wall time in its journals.
    """
    output = Path(output)
    if output.exists():
        raise FileExistsError("preserve existing smoke output")
    if query not in QUERIES or type(pairs) is not int or not 1 <= pairs <= 4:
        raise ValueError("invalid smoke configuration")
    evidence = preflight()
    try:
        preflight_module.validate(evidence["primary"], evidence["shadow"],
                                  evidence["primary_range"], evidence["shadow_range"])
        expected = tuple(evidence["primary_range"] if query == "join_range"
                         else evidence["primary"]["queries"][query])
    except (KeyError, TypeError) as exc:
        raise ValueError("invalid preflight evidence") from exc
    source = source_hashes()
    output.mkdir(parents=True, exist_ok=False)
    result = {"status": "incomplete", "pooled": False, "query_id": query,
              "horizon": SMOKE_HORIZON, "pairs": pairs, "selected": None,
              "source_sha256": source}
    with Journal(output / "smoke.jsonl") as journal:
        journal.append({"kind": "smoke_start", "pooled": False, "query_id": query,
                        "horizon": SMOKE_HORIZON, "seed": SMOKE_SEED, "pairs": pairs,
                        "source_sha256": source, "preflight": evidence})
        decision = worker({
            "kind": "opportunity", "query_id": query, "horizon": SMOKE_HORIZON,
            "seed": SMOKE_SEED, "selected": None,
            "tag": "mqch_" + uuid.uuid4().hex[:24],
            "journal_path": str(output / "opportunity.jsonl"),
        })
        journal.append({"kind": "opportunity_end", "decision": decision})
        status = decision.get("status") if isinstance(decision, dict) else None
        selected = decision.get("selected") if isinstance(decision, dict) else None
        if status == "accepted" and selected in CANDIDATES:
            result["selected"] = selected
        elif not (status in UNPROMOTED and selected is None):
            result["status"] = status or "invalid_decision"
            journal.append({"kind": "smoke_end", "result": result})
            (output / "smoke_summary.json").write_text(
                json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
            return result
        evaluation = worker({
            "kind": "smoke_evaluation", "query_id": query, "horizon": SMOKE_HORIZON,
            "seed": SMOKE_SEED, "selected": result["selected"],
            "expected": list(expected), "pairs": pairs,
            "tag": "mqch_" + uuid.uuid4().hex[:24],
            "journal_path": str(output / "evaluation.jsonl"),
        })
        journal.append({"kind": "evaluation_end", "evaluation": evaluation})
        samples = ((evaluation.get("payload") or {}).get("samples")
                   if isinstance(evaluation, dict) else None)
        order = schedule(SMOKE_HORIZON, SMOKE_SEED)[:pairs * 2]
        complete = (isinstance(evaluation, dict)
                    and evaluation.get("status") == "smoke_complete"
                    and isinstance(samples, list) and len(samples) == len(order)
                    and all(isinstance(sample, dict)
                            and (sample.get("index"), sample.get("method")) == pair
                            and sample.get("status") == "ok"
                            and (sample.get("rows"), sample.get("result_hash")) == expected
                            for sample, pair in zip(samples, order, strict=True)))
        if complete and source_hashes() == source:
            result["status"] = "complete"
        else:
            result["selected"] = None
        journal.append({"kind": "smoke_end", "result": result})
    (output / "smoke_summary.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--query", default="join_range", choices=sorted(QUERIES))
    parser.add_argument("--pairs", type=int, default=2)
    args = parser.parse_args()
    result = run(args.output, query=args.query, pairs=args.pairs)
    print(json.dumps({"status": result["status"], "pooled": False,
                      "selected": result["selected"]}))
    return 0 if result["status"] == "complete" else 1


if __name__ == "__main__":
    raise SystemExit(main())
