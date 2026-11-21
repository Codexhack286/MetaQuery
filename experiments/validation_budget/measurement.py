"""Read-only measurements; savepoints roll back local settings between arms."""
import hashlib
import json
from time import perf_counter

import psycopg

from adaptivedb.candidate_search.models import HintSet
from adaptivedb.validator.shadow_executor import ShadowExecutor

from .models import PairSample


def _digest(rows):
    return hashlib.sha256(
        json.dumps(rows, default=str, separators=(",", ":")).encode()
    ).hexdigest()


def _sample(conn, sql, hints, timeout_ms, explain):
    # RELEASE SAVEPOINT would retain SET LOCAL; force_rollback is essential.
    with conn.transaction(force_rollback=True):
        conn.execute("SELECT set_config('statement_timeout', %s, true)", (str(timeout_ms),))
        for command in hints.to_local_set_commands() if hints else []:
            conn.execute(command)
        root = conn.execute(f"EXPLAIN (FORMAT JSON) {sql}").fetchone()[0][0]["Plan"] if explain else {}
        started = perf_counter()
        rows = conn.execute(sql).fetchall()
        query_ms = (perf_counter() - started) * 1000
        return {"query_ms": query_ms, "rows": len(rows), "result_hash": _digest(rows),
                "plan": root, "plan_hash": ShadowExecutor._compute_plan_hash(root) if root else ""}


def measure_pair(conn, sql: str, hints: HintSet, candidate_first: bool,
                 timeout_ms: int = 30_000) -> PairSample:
    started = perf_counter()
    result = PairSample(candidate_first=candidate_first)
    name = ""
    try:
        with conn.transaction():
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            for name in ("candidate", "native") if candidate_first else ("native", "candidate"):
                value = _sample(conn, sql, hints if name == "candidate" else None,
                                timeout_ms, explain=True)
                setattr(result, f"{name}_ms", value["query_ms"])
                setattr(result, f"{name}_rows", value["rows"])
                setattr(result, f"{name}_hash", value["result_hash"])
                setattr(result, f"{name}_plan_hash", value["plan_hash"])
                setattr(result, f"{name}_plan", value["plan"])
        if not result.correct:
            result.status = "mismatch"
    except Exception as exc:
        result.status = "timeout" if isinstance(exc, psycopg.errors.QueryCanceled) else "error"
        result.error = str(exc)
        result.failed_arm = name
    result.pair_wall_ms = (perf_counter() - started) * 1000
    return result


def execute_fresh(conn, sql: str, hints: HintSet | None, timeout_ms: int = 30_000) -> dict:
    started = perf_counter()
    try:
        with conn.transaction():
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            result = _sample(conn, sql, hints, timeout_ms, explain=False)
        result.update(status="ok", error="")
    except Exception as exc:
        result = {"status": "timeout" if isinstance(exc, psycopg.errors.QueryCanceled) else "error",
                  "error": str(exc), "rows": 0, "result_hash": ""}
    result["wall_ms"] = (perf_counter() - started) * 1000
    return result
