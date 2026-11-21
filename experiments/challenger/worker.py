"""Fixed-fixture worker primitives for the experimental challenger."""
import json
import math
import re
import sys
from contextlib import nullcontext
from pathlib import Path

import psycopg

from adaptivedb.candidate_search.catalogue import CANDIDATE_TEMPLATES
from adaptivedb.candidate_search.models import HintSet
from adaptivedb.config import get_settings
from experiments.validation_budget.measurement import execute_fresh, measure_pair
from experiments.validation_budget.models import PairSample

from .adapter import FIXTURES, explain_fixture
from .controller import optimize
from .journal import Journal

CANDIDATES = {name: HintSet(**settings) for name, settings in CANDIDATE_TEMPLATES[:3]}


def execute_operation(conn, query_id: str, kind: str, name: str | None,
                      timeout_ms: int, candidate_first: bool) -> dict:
    """Operate on a built-in fixture; caller owns connection and client watchdog."""
    if (query_id not in FIXTURES or kind not in ("admission", "plan", "pair", "execute")
            or not isinstance(timeout_ms, int) or isinstance(timeout_ms, bool)
            or timeout_ms < 1 or not isinstance(candidate_first, bool)
            or (name is not None and name not in CANDIDATES)
            or (kind == "pair" and name is None)
            or (kind == "admission" and name is not None)):
        return {"status": "invalid_request"}
    hints = CANDIDATES.get(name)
    if kind == "plan":
        return {"status": "ok", **explain_fixture(conn, query_id, hints, timeout_ms)}
    if kind == "pair":
        sample = measure_pair(conn, FIXTURES[query_id], hints, candidate_first, timeout_ms)
        return {"status": sample.status, "sample": sample.to_dict()}
    return execute_fresh(conn, FIXTURES[query_id], hints, timeout_ms)


def execute_opportunity(primary, shadow, query_id: str, horizon: int, cap_ms: float,
                        observe=None) -> dict:
    """Run the controller in one worker; the parent enforces the hard deadline."""
    index = 0

    def run(kind, name, remaining_ms):
        nonlocal index
        first = bool(index % 2) if kind == "pair" else False
        if kind == "pair":
            index += 1
        conn = primary if kind == "admission" else shadow
        result = execute_operation(conn, query_id, kind, name,
                                   max(1, min(30_000, math.floor(remaining_ms))), first)
        if kind == "pair" and result.get("status") == "ok":
            values = dict(result["sample"])
            values.pop("correct", None)
            result["sample"] = PairSample(**values)
        return result

    return optimize(run, list(CANDIDATES), horizon, cap_ms, observe=observe)


def main() -> int:
    try:
        request = json.load(sys.stdin)
        tag = request.get("tag", "")
        role = request.get("role")
        if (not isinstance(tag, str) or not re.fullmatch(r"mqch_[0-9a-f]{24}", tag)
                or role not in ("primary", "shadow")):
            print(json.dumps({"status": "invalid_request"}))
            return 2
        settings = get_settings()
        if request.get("kind") == "opportunity":
            if role != "shadow" or request.get("query_id") not in FIXTURES:
                print(json.dumps({"status": "invalid_request"}))
                return 2
            journal_path = request.get("journal_path")
            manager = Journal(Path(journal_path)) if journal_path else nullcontext(None)
            with manager as journal:
                if journal:
                    journal.append({"kind": "opportunity_start", "query_id": request["query_id"]})
                with (psycopg.connect(settings.postgres.dsn, autocommit=True, connect_timeout=5,
                                      application_name=tag) as primary,
                      psycopg.connect(settings.shadow_postgres.dsn, autocommit=True,
                                      connect_timeout=5, application_name=tag) as shadow):
                    result = execute_opportunity(primary, shadow, request["query_id"],
                                                 request["horizon"], request["cap_ms"],
                                                 observe=journal.append if journal else None)
                if journal:
                    journal.append({"kind": "opportunity_result", "result": result})
            print(json.dumps(result, default=str, allow_nan=False))
            return 0
        dsn = settings.postgres.dsn if role == "primary" else settings.shadow_postgres.dsn
        with psycopg.connect(dsn, autocommit=True, connect_timeout=5,
                             application_name=tag) as conn:
            result = execute_operation(conn, request["query_id"], request["kind"],
                                       request.get("name"), request["timeout_ms"],
                                       request["candidate_first"])
        print(json.dumps(result, default=str, allow_nan=False))
        return 0 if result.get("status") == "ok" else 1
    except Exception as exc:
        print(json.dumps({"status": "worker_error", "error_type": type(exc).__name__}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
