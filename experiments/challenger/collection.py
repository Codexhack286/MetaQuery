"""Journaled comparison coordinator; injected execution and preflight required."""
from math import isfinite
from pathlib import Path

from .adapter import FIXTURES
from .evaluation import compare
from .journal import Journal
from .worker import CANDIDATES


def collect_query(output: Path, query_id: str, horizon: int, opportunity, execute) -> dict:
    """Collect fresh paired samples; caller must supply safe, supervised operations.

    `opportunity(path)` must use the supplied new worker journal path. `execute`
    accepts (method, selected_name_or_none, index). This coordinator does not
    itself validate fixture parity, database isolation, deadlines, or overhead
    outside the supplied operation wall times: results are diagnostic only.
    """
    if (query_id not in FIXTURES or not isinstance(horizon, int)
            or isinstance(horizon, bool) or horizon < 1):
        raise ValueError("invalid query or horizon")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    result = {"status": "incomplete", "query_id": query_id, "evaluation": None}
    with Journal(output / "collection.jsonl") as journal:
        journal.append({"kind": "collection_start", "query_id": query_id, "horizon": horizon})
        journal.append({"kind": "opportunity_start"})
        try:
            decision = opportunity(output / "opportunity.jsonl")
        except Exception as exc:
            result["reason"] = "opportunity_error"
            journal.append({"kind": "opportunity_error", "error_type": type(exc).__name__})
            journal.append({"kind": "result", "result": result})
            return result
        journal.append({"kind": "opportunity_end", "decision": decision})
        if not isinstance(decision, dict):
            result["reason"] = "invalid_decision"
        else:
            status, selected, cost = (decision.get("status"), decision.get("selected"),
                                      decision.get("cost_ms"))
            allowed = {"accepted", "nonpositive_net", "nonpositive_full_cost",
                       "no_distinct_plan"}
            if status not in allowed:
                result["reason"] = status if isinstance(status, str) else "invalid_decision"
            elif (not isinstance(cost, (int, float)) or isinstance(cost, bool)
                  or not isfinite(cost) or cost < 0
                  or (status == "accepted" and selected not in CANDIDATES)
                  or (status != "accepted" and selected is not None)):
                result["reason"] = "invalid_decision"
            else:
                def measured(method, index):
                    name = selected if method == "policy" and status == "accepted" else None
                    journal.append({"kind": "execution_start", "method": method, "index": index,
                                    "name": name})
                    sample = execute(method, name, index)
                    journal.append({"kind": "execution_end", "method": method, "index": index,
                                    "sample": sample})
                    return sample

                result["evaluation"] = compare(measured, horizon, cost)
                result["status"] = result["evaluation"]["status"]
                result["scope"] = "diagnostic; journal and coordinator overhead excluded"
        journal.append({"kind": "result", "result": result})
    return result
