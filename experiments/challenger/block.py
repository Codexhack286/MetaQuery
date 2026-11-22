"""Bounded, journaled block core; callbacks must enforce database safety."""
import hashlib
import json
import math
import random
from pathlib import Path
from time import perf_counter

from .adapter import FIXTURES
from .journal import Journal
from .preflight import validate_pair
from .worker import CANDIDATES


def run_block(output: Path, queries: list[str], horizon: int, cap_ms: float, seed: int,
              preflight, opportunity, execute, now=lambda: perf_counter() * 1000) -> dict:
    """Collect one block; preflight/report generation are outside collection wall.

    Opportunity and execute callbacks MUST enforce their own client deadlines,
    tagged-session cleanup, and read-only fixture restrictions. All time from
    block_start through query_end checkpoints is charged. The final block_end
    record is report generation, outside the collection boundary.
    """
    output = Path(output)
    if output.exists():
        raise FileExistsError("preserve existing output")
    if (not queries or len(set(queries)) != len(queries) or any(q not in FIXTURES for q in queries)
            or type(horizon) is not int or horizon < 1 or type(seed) is not int
            or not isinstance(cap_ms, (int, float)) or isinstance(cap_ms, bool)
            or not math.isfinite(cap_ms) or cap_ms <= 0):
        raise ValueError("invalid block configuration")
    primary, shadow = preflight()
    validate_pair(primary, shadow)
    order = list(queries)
    random.Random(seed).shuffle(order)
    output.mkdir(parents=True, exist_ok=False)
    result = {"status": "incomplete", "queries": [
        {"query_id": query, "status": "not_attempted", "samples": [], "net_ms": None}
        for query in order
    ]}
    with Journal(output / "block.jsonl") as journal:
        cursor = now()
        journal.append({"kind": "block_start", "horizon": horizon, "seed": seed,
                        "cap_ms": cap_ms, "query_order": order,
                        "fixture_sha256": {q: hashlib.sha256(FIXTURES[q].encode()).hexdigest()
                                           for q in order},
                        "primary": primary, "shadow": shadow})
        for record in result["queries"]:
            query = record["query_id"]
            record["status"] = "incomplete"
            journal.append({"kind": "opportunity_start", "query_id": query})
            try:
                decision = opportunity(query, cap_ms, output / (query + "-opportunity.jsonl"))
            except Exception as exc:
                decision = {"status": "error", "error_type": type(exc).__name__}
            journal.append({"kind": "opportunity_end", "query_id": query, "decision": decision})
            stamp = now()
            record["optimization_ms"] = stamp - cursor
            cursor = stamp
            status = decision.get("status") if isinstance(decision, dict) else "invalid_decision"
            selected = decision.get("selected") if isinstance(decision, dict) else None
            accepted = status == "accepted" and selected in CANDIDATES
            if accepted:
                saving = decision.get("worker_result", {}).get("decision", {}).get("saving_ms")
                if (not isinstance(saving, (int, float)) or isinstance(saving, bool)
                        or not math.isfinite(saving) or saving <= 0):
                    status, accepted, selected = "invalid_decision", False, None
                elif saving * 20 <= record["optimization_ms"]:
                    status, accepted, selected = "nonpositive_full_cost", False, None
            journal.append({"kind": "decision_check", "query_id": query,
                            "status": status, "selected": selected})
            stamp = now()
            record["optimization_ms"] += stamp - cursor
            cursor = stamp
            if accepted and saving * 20 <= record["optimization_ms"]:
                status, accepted, selected = "nonpositive_full_cost", False, None
            record["decision_status"] = status
            record["selected"] = selected
            if not accepted and not (status in {"nonpositive_net", "nonpositive_full_cost",
                                                "no_distinct_plan"} and selected is None):
                record["status"] = status or "invalid_decision"
                journal.append({"kind": "query_end", "query_id": query, "status": record["status"]})
                break
            # The opportunity callback decides profitability; any extra collector cost
            # is included in final measured net, not hidden as free infrastructure.
            expected = tuple(primary["queries"][query])
            totals = {"native": 0.0, "policy": 0.0}
            failed = False
            for index in range(horizon):
                methods = (("native", "policy") if (index + seed) % 2 == 0
                           else ("policy", "native"))
                for method in methods:
                    name = selected if method == "policy" and accepted else None
                    journal.append({"kind": "execution_start", "query_id": query,
                                    "method": method, "index": index, "name": name})
                    try:
                        sample = execute(query, name, index, method)
                    except Exception as exc:
                        sample = {"status": "error", "error_type": type(exc).__name__}
                    sample = dict(sample) if isinstance(sample, dict) else {"status": "invalid"}
                    journal.append({"kind": "execution_end", "query_id": query, "method": method,
                                    "index": index, "sample": sample})
                    stamp = now()
                    charged = stamp - cursor
                    cursor = stamp
                    totals[method] += charged
                    record["samples"].append({"method": method, "index": index,
                                              "charged_ms": charged, **sample})
                    if (sample.get("status") != "ok"
                            or (sample.get("rows"), sample.get("result_hash")) != expected):
                        record["status"] = "invalid_sample"
                        failed = True
                        break
                if failed:
                    break
            if not failed:
                record.update(status="complete", native_ms=totals["native"],
                              policy_ms=totals["policy"])
            journal.append({"kind": "query_end", "query_id": query, "status": record["status"]})
            stamp = now()
            record["optimization_ms"] += stamp - cursor
            cursor = stamp
            if not failed:
                record["net_ms"] = totals["native"] - totals["policy"] - record["optimization_ms"]
            if failed:
                break
        if len(result["queries"]) == len(order) and all(
            r["status"] == "complete" for r in result["queries"]
        ):
            result["status"] = "complete"
        journal.append({"kind": "block_end", "result": json.loads(json.dumps(result))})
    return result
