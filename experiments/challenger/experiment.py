"""Controlled single-challenger crossover study; no seeding or policy persistence."""
import argparse
import hashlib
import json
import uuid
from pathlib import Path

from .block import run_block
from .journal import Journal
from .preflight import supervised_preflight
from .supervisor import run_operation, run_opportunity

SOURCES = tuple(sorted([
    *Path("experiments/challenger").glob("*.py"),
    Path("experiments/validation_budget/measurement.py"),
    Path("experiments/validation_budget/models.py"),
    Path("adaptivedb/candidate_search/catalogue.py"),
    Path("adaptivedb/candidate_search/models.py"),
    Path("adaptivedb/config.py"),
    Path("adaptivedb/validator/shadow_executor.py"),
]))
QUERIES = ("join_selective", "join_broad")


def source_hashes() -> dict:
    return {str(path).replace("\\", "/"): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in SOURCES}


def run_experiment(output: Path, blocks: int, horizon: int, cap_ms: float) -> dict:
    """Run at most five blocks, preserving every output; never auto-load fixtures."""
    output = Path(output)
    if output.exists():
        raise FileExistsError("preserve existing experiment output")
    if (type(blocks) is not int or not 1 <= blocks <= 5
            or type(horizon) is not int or not 1 <= horizon <= 100
            or not isinstance(cap_ms, (float, int)) or isinstance(cap_ms, bool)
            or not 1000 <= cap_ms <= 30_000):
        raise ValueError("invalid experiment bounds")
    source = source_hashes()
    output.mkdir(parents=True, exist_ok=False)
    result = {"status": "incomplete", "blocks": []}
    with Journal(output / "experiment.jsonl") as journal:
        journal.append({"kind": "experiment_start", "protocol": "challenger-crossover-v1",
                        "blocks": blocks, "evaluation_horizon": horizon,
                        "decision_horizon": 20, "cap_ms": cap_ms, "sources": source,
                        "limitations": [
                            "exploratory fixtures used during development",
                            "fresh worker per primary observation includes process overhead",
                            "preflight and final report generation excluded",
                            "native versus challenger only; no frozen-v1 comparison",
                        ]})
        for index in range(blocks):
            seed = 42 + index
            journal.append({"kind": "block_start", "seed": seed})
            if source_hashes() != source:
                journal.append({"kind": "block_error", "seed": seed,
                                "error_type": "SourceChanged"})
                break

            def opportunity(query, cap, path):
                return run_opportunity(query, 20, cap, "mqch_" + uuid.uuid4().hex[:24],
                                       journal_path=path)

            def execute(query, name, index, method):
                return run_operation(query, "primary", "execute", name, 5000, False,
                                     "mqch_" + uuid.uuid4().hex[:24])

            try:
                block = run_block(output / f"block-{seed}", list(QUERIES), horizon,
                                  cap_ms, seed, supervised_preflight, opportunity, execute)
            except Exception as exc:
                journal.append({"kind": "block_error", "seed": seed,
                                "error_type": type(exc).__name__})
                break
            result["blocks"].append(block)
            journal.append({"kind": "block_end", "seed": seed, "status": block["status"]})
            if block["status"] != "complete" or source_hashes() != source:
                break
        if len(result["blocks"]) == blocks and all(
            block["status"] == "complete" for block in result["blocks"]
        ) and source_hashes() == source:
            result["status"] = "complete"
        journal.append({"kind": "experiment_end", "status": result["status"],
                        "completed_blocks": len(result["blocks"])})
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--blocks", type=int, required=True)
    parser.add_argument("--horizon", type=int, required=True)
    parser.add_argument("--cap-ms", type=float, required=True)
    args = parser.parse_args()
    result = run_experiment(args.output, args.blocks, args.horizon, args.cap_ms)
    print(json.dumps({"status": result["status"], "blocks": len(result["blocks"])}))


if __name__ == "__main__":
    main()
