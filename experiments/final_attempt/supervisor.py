"""Deadline and durable-evidence supervision for the final experiment."""
import json
import math
import re
import sys
from pathlib import Path
from time import perf_counter

from experiments.challenger.journal import read_journal
from experiments.challenger.supervisor import session_quiescent
from experiments.challenger.watchdog import run_process

from .evaluation import schedule
from .protocol import EVALUATION_MS, HORIZONS, OPPORTUNITY_MS, QUERIES, SEEDS, SMOKE_MS


def run_worker(request: dict) -> dict:
    """Supervise one worker, verify both tagged databases, and retain evidence."""
    started = perf_counter()
    kind, query = request.get("kind"), request.get("query_id")
    horizon, seed, tag = request.get("horizon"), request.get("seed"), request.get("tag")
    if (kind not in ("opportunity", "evaluation", "smoke_evaluation")
            or query not in QUERIES
            or horizon not in HORIZONS or seed not in SEEDS
            or not isinstance(tag, str) or not re.fullmatch(r"mqch_[0-9a-f]{24}", tag)
            or (kind == "smoke_evaluation"
                and (type(request.get("pairs")) is not int
                     or not 1 <= request["pairs"] <= 4))):
        return {"status": "invalid_request", "selected": None}
    path = Path(request["journal_path"])
    if path.exists():
        raise FileExistsError("preserve existing journal")
    limit = (OPPORTUNITY_MS if kind == "opportunity"
             else SMOKE_MS if kind == "smoke_evaluation" else EVALUATION_MS)
    child = run_process([sys.executable, "-m", "experiments.final_attempt.worker"],
                        limit / 1000, input_text=json.dumps(request))
    primary_clean = session_quiescent("primary", tag)
    shadow_clean = session_quiescent("shadow", tag)
    result = {"status": child["status"], "selected": None, "journal": []}
    try:
        result["journal"] = read_journal(path)
    except (OSError, ValueError):
        result["journal_error"] = "missing_or_invalid"
    result["wall_ms"] = max(child["wall_ms"], (perf_counter() - started) * 1000)
    if not primary_clean or not shadow_clean:
        result["status"] = "cleanup_unverified"
        return result
    if child["status"] != "ok":
        return result
    try:
        payload = json.loads(child["stdout"])
        records = result["journal"]
        start = {"kind": "worker_start", "query_id": query, "horizon": horizon,
                 "seed": seed, "operation": kind, "selected": request.get("selected")}
        if (not records or records[0]["event"] != start
                or records[-1]["event"] != {"kind": "worker_result", "result": payload}):
            raise ValueError("terminal mismatch")
        if kind in ("evaluation", "smoke_evaluation"):
            body = [r["event"] for r in records[1:-1]]
            if len(body) % 2:
                raise ValueError("unpaired sample event")
            completed = []
            for begin, end in zip(body[::2], body[1::2], strict=True):
                sample = end.get("sample")
                if (begin.get("kind") != "sample_start" or end.get("kind") != "sample_end"
                        or not isinstance(sample, dict)
                        or any(begin.get(key) != sample.get(key)
                               for key in ("index", "method", "name"))):
                    raise ValueError("sample start/end mismatch")
                completed.append(sample)
            if completed != payload["samples"]:
                raise ValueError("sample mismatch")
            if (payload["status"] == "complete"
                    and [(s["index"], s["method"]) for s in completed] != schedule(horizon, seed)):
                raise ValueError("incomplete sample schedule")
            if (kind == "smoke_evaluation"
                    and (payload["status"] != "smoke_complete"
                         or len(completed) != 2 * request["pairs"])):
                raise ValueError("invalid smoke schedule")
        else:
            completed = [{k: v for k, v in r["event"].items() if k != "phase"}
                         for r in records[1:-1] if r["event"].get("phase") == "end"]
            if completed != payload["events"]:
                raise ValueError("opportunity mismatch")
        result["payload"] = payload
        result["status"] = payload["status"]
        result["wall_ms"] = max(child["wall_ms"], (perf_counter() - started) * 1000)
        if kind == "opportunity" and payload["status"] == "accepted":
            saving = payload["decision"]["saving_ms"]
            if (not isinstance(saving, (float, int)) or isinstance(saving, bool)
                    or not math.isfinite(saving) or saving <= 0):
                raise ValueError("invalid saving")
            if result["wall_ms"] >= limit or saving * horizon <= result["wall_ms"]:
                result["status"] = "nonpositive_full_cost"
            else:
                result["selected"] = payload["selected"]
    except (TypeError, KeyError, ValueError):
        result["status"] = "invalid_checkpoint"
        result["selected"] = None
    result["wall_ms"] = max(child["wall_ms"], (perf_counter() - started) * 1000)
    if (kind == "opportunity" and result["status"] == "accepted"
            and (result["wall_ms"] >= limit
                 or result["payload"]["decision"]["saving_ms"] * horizon <= result["wall_ms"])):
        result["status"], result["selected"] = "nonpositive_full_cost", None
    return result
