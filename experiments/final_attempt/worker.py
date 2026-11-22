"""Persistent-connection, read-only held-out evaluation worker."""
import json
import math
import re
import sys
from pathlib import Path

import psycopg

from adaptivedb.config import get_settings
from adaptivedb.validator.shadow_executor import ShadowExecutor
from experiments.challenger.controller import optimize
from experiments.challenger.journal import Journal
from experiments.challenger.worker import CANDIDATES
from experiments.validation_budget.measurement import execute_fresh, measure_pair

from .evaluation import schedule
from .protocol import HORIZONS, OPPORTUNITY_MS, QUERIES, SEEDS, STATEMENT_MS


def explain_sql(conn, sql: str, hints, timeout_ms: int) -> dict:
    """Plan a fixed trusted SQL without executing it; roll back all local settings."""
    with conn.transaction(force_rollback=True):
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        conn.execute("SELECT set_config('statement_timeout', %s, true)", (str(timeout_ms),))
        for command in hints.to_local_set_commands() if hints else ():
            conn.execute(command)
        plan = conn.execute(f"EXPLAIN (FORMAT JSON) {sql}").fetchone()[0][0]["Plan"]
        return {"status": "ok", "cost": float(plan["Total Cost"]), "plan": plan,
                "plan_hash": ShadowExecutor._compute_plan_hash(plan)}


def opportunity_session(primary, shadow, query_id: str, horizon: int, journal) -> dict:
    """Use the requested horizon for an independent decision."""
    if query_id not in QUERIES or horizon not in HORIZONS:
        raise ValueError("invalid opportunity")
    index = 0
    sql = QUERIES[query_id]

    def run(kind, name, remaining_ms):
        nonlocal index
        timeout_ms = max(1, min(STATEMENT_MS, math.floor(remaining_ms)))
        if kind == "admission":
            return execute_fresh(primary, sql, None, timeout_ms)
        if kind == "plan":
            return explain_sql(shadow, sql, CANDIDATES.get(name), timeout_ms)
        first = bool(index % 2)
        index += 1
        sample = measure_pair(shadow, sql, CANDIDATES[name], first, timeout_ms)
        return {"status": sample.status, "sample": sample}

    return optimize(run, list(CANDIDATES), horizon, OPPORTUNITY_MS, observe=journal.append)


def evaluate_session(conn, query_id: str, selected: str | None, horizon: int, seed: int,
                     expected: tuple, journal, pairs: int | None = None) -> dict:
    """Execute fresh balanced pairs on one connection; journal every attempted arm.

    `pairs` is only for an explicitly unpooled smoke run; it shortens the
    schedule and never returns the registered protocol's `complete` status.
    """
    if (query_id not in QUERIES or (selected is not None and selected not in CANDIDATES)
            or not isinstance(expected, tuple) or len(expected) != 2
            or type(expected[0]) is not int or expected[0] < 0
            or not isinstance(expected[1], str) or not expected[1]
            or (pairs is not None and (type(pairs) is not int or not 1 <= pairs <= 4))):
        raise ValueError("invalid evaluation request")
    order = schedule(horizon, seed)
    if pairs is not None:
        if pairs * 2 > len(order):
            raise ValueError("smoke evaluation exceeds the registered schedule")
        order = order[:pairs * 2]
    samples = []
    for index, method in order:
        name = selected if method == "policy" else None
        journal.append({"kind": "sample_start", "index": index, "method": method, "name": name})
        try:
            raw = execute_fresh(conn, QUERIES[query_id], CANDIDATES.get(name), STATEMENT_MS)
        except Exception as exc:
            raw = {"status": "error", "error_type": type(exc).__name__}
        if not isinstance(raw, dict):
            raw = {"status": "invalid_response"}
        sample = {**raw, "index": index, "method": method, "name": name}
        samples.append(sample)
        journal.append({"kind": "sample_end", "sample": sample})
        if sample.get("status") != "ok":
            return {"status": "sample_failed", "samples": samples}
        if (sample.get("rows"), sample.get("result_hash")) != expected:
            return {"status": "result_mismatch", "samples": samples}
    return {"status": "complete" if pairs is None else "smoke_complete",
            "samples": samples}


def main() -> int:
    try:
        request = json.load(sys.stdin)
        tag, kind = request.get("tag"), request.get("kind")
        query, horizon = request.get("query_id"), request.get("horizon")
        seed, selected = request.get("seed"), request.get("selected")
        path = request.get("journal_path")
        pairs = request.get("pairs")
        if (not isinstance(tag, str) or not re.fullmatch(r"mqch_[0-9a-f]{24}", tag)
                or kind not in ("opportunity", "evaluation", "smoke_evaluation")
                or query not in QUERIES
                or horizon not in HORIZONS or seed not in SEEDS
                or (selected is not None and selected not in CANDIDATES)
                or not isinstance(path, str) or not path
                or (kind == "smoke_evaluation"
                    and (type(pairs) is not int or not 1 <= pairs <= 4))):
            print(json.dumps({"status": "invalid_request"}))
            return 2
        settings = get_settings()
        with Journal(Path(path)) as journal:
            journal.append({"kind": "worker_start", "query_id": query, "horizon": horizon,
                            "seed": seed, "operation": kind, "selected": selected})
            with psycopg.connect(settings.postgres.dsn, autocommit=True, connect_timeout=5,
                                 application_name=tag) as primary:
                if kind == "opportunity":
                    with psycopg.connect(settings.shadow_postgres.dsn, autocommit=True,
                                         connect_timeout=5, application_name=tag) as shadow:
                        result = opportunity_session(primary, shadow, query, horizon, journal)
                else:
                    result = evaluate_session(
                        primary, query, selected, horizon, seed,
                        tuple(request["expected"]), journal,
                        pairs=pairs if kind == "smoke_evaluation" else None,
                    )
            journal.append({"kind": "worker_result", "result": result})
        print(json.dumps(result, allow_nan=False, default=str))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "worker_error", "error_type": type(exc).__name__}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
