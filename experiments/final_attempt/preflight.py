"""Read-only, supervised snapshot checks including the new fixed query."""
import json
import re
import sys
from uuid import uuid4

import psycopg

from adaptivedb.config import get_settings
from experiments.challenger.preflight import inspect_connection, validate_pair
from experiments.challenger.supervisor import session_quiescent
from experiments.challenger.watchdog import run_process
from experiments.validation_budget.measurement import execute_fresh

from .protocol import QUERIES, STATEMENT_MS


def validate(primary: dict, shadow: dict, primary_range: list, shadow_range: list) -> None:
    validate_pair(primary, shadow)
    if (not isinstance(primary_range, list) or len(primary_range) != 2
            or type(primary_range[0]) is not int or primary_range[0] < 0
            or not isinstance(primary_range[1], str) or not primary_range[1]
            or primary_range != shadow_range):
        raise ValueError("range reference mismatch")


def supervised() -> dict:
    tag = "mqch_" + uuid4().hex[:24]
    child = run_process([sys.executable, "-m", "experiments.final_attempt.preflight"], 80,
                        input_text=json.dumps({"tag": tag}))
    primary_clean = session_quiescent("primary", tag)
    shadow_clean = session_quiescent("shadow", tag)
    if not primary_clean or not shadow_clean:
        raise RuntimeError("preflight cleanup unverified")
    if child["status"] != "ok":
        raise RuntimeError("preflight " + child["status"])
    try:
        data = json.loads(child["stdout"])
        validate(data["primary"], data["shadow"], data["primary_range"], data["shadow_range"])
        return data
    except (ValueError, KeyError, TypeError) as exc:
        raise RuntimeError("invalid preflight evidence") from exc


def main() -> int:
    try:
        tag = json.load(sys.stdin).get("tag")
        if not isinstance(tag, str) or not re.fullmatch(r"mqch_[0-9a-f]{24}", tag):
            return 2
        settings = get_settings()
        records = []
        ranges = []
        for database in (settings.postgres, settings.shadow_postgres):
            with psycopg.connect(database.dsn, autocommit=True, connect_timeout=5,
                                 application_name=tag) as conn:
                records.append(inspect_connection(conn))
                sample = execute_fresh(conn, QUERIES["join_range"], None, STATEMENT_MS)
                if sample["status"] != "ok":
                    raise RuntimeError("range query failed")
                ranges.append([sample["rows"], sample["result_hash"]])
        validate(records[0], records[1], ranges[0], ranges[1])
        print(json.dumps({"primary": records[0], "shadow": records[1],
                          "primary_range": ranges[0], "shadow_range": ranges[1]}))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "error", "error_type": type(exc).__name__}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
