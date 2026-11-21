"""One bounded native-only diagnostic pass over the official JOB workload."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import psycopg
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from benchmarks.job.official import (
    DATABASES,
    QUERY_NAMES,
    REVISION,
    configured_dsn,
    digest,
    reject_route_overrides,
    safe_connection_info,
    validate_query_inventory,
    verify_assets,
    write_json,
)


def validate_pilot_dsn(dsn: str) -> str:
    reject_route_overrides(dsn)
    params = conninfo_to_dict(dsn)
    role = next((role for role, name in DATABASES.items()
                 if params.get("dbname") == name), None)
    if role is None:
        raise ValueError("Pilot may connect only to isolated JOB databases")
    expected = conninfo_to_dict(configured_dsn(role))
    if any(params.get(key) != expected.get(key) for key in ("host", "port")):
        raise ValueError("Pilot server must match its configured role")
    return role


def measure_native(connection: psycopg.Connection, query: str) -> dict:
    started = time.perf_counter()
    try:
        with connection.transaction():
            connection.execute("SET TRANSACTION READ ONLY")
            connection.execute("SET LOCAL statement_timeout = '30s'")
            explain_started = time.perf_counter()
            plan = connection.execute(f"EXPLAIN (FORMAT JSON) {query}").fetchone()[0][0]
            explain_ms = (time.perf_counter() - explain_started) * 1000
            query_started = time.perf_counter()
            rows = connection.execute(query).fetchall()
            query_ms = (time.perf_counter() - query_started) * 1000
        from adaptivedb.validator.shadow_executor import ShadowExecutor
        return {
            "status": "ok", "explain_ms": explain_ms, "query_ms": query_ms,
            "rows": len(rows),
            "result_hash": hashlib.sha256(
                json.dumps(rows, default=str, separators=(",", ":")).encode()
            ).hexdigest(),
            "plan": plan,
            "plan_hash": ShadowExecutor._compute_plan_hash(plan["Plan"]),
            "wall_ms": (time.perf_counter() - started) * 1000,
        }
    except psycopg.errors.QueryCanceled:
        return {"status": "statement_timeout",
                "wall_ms": (time.perf_counter() - started) * 1000}


def worker(dsn: str, assets: Path, query_name: str) -> dict:
    validate_pilot_dsn(dsn)
    if query_name not in QUERY_NAMES:
        raise ValueError("Unknown JOB query")
    manifest = json.loads((assets / "manifest.json").read_text(encoding="utf-8"))
    path = assets / "queries" / query_name
    if digest(path) != manifest["files"][f"queries/{query_name}"]:
        raise ValueError("SQL changed after preflight")
    with psycopg.connect(make_conninfo(dsn, connect_timeout=10), autocommit=True) as conn:
        identity = conn.execute(
            "SELECT manifest_sha256, revision FROM metaquery_job_control.fixture"
        ).fetchall()
        if identity != [(digest(assets / "manifest.json"), REVISION)]:
            raise ValueError("Database does not match verified JOB assets")
        result = measure_native(conn, path.read_text(encoding="utf-8"))
    return {"query_id": query_name[:-4], "sql_sha256": digest(path), **result}


def run_native_pilot(dsn: str, assets: Path, output: Path) -> dict:
    role = validate_pilot_dsn(dsn)
    if output.exists():
        raise FileExistsError("Preserve existing pilot output")
    verify_assets(assets)
    validate_query_inventory(list((assets / "queries").glob("*.sql")))
    output.mkdir(parents=True, exist_ok=False)
    manifest = {
        "kind": "native_only_diagnostic", "revision": REVISION,
        "connection": safe_connection_info(dsn),
        "asset_manifest_sha256": digest(assets / "manifest.json"),
        "query_inventory": list(QUERY_NAMES), "statement_timeout_seconds": 30,
        "client_deadline_seconds": 45, "block_deadline_seconds": 1800,
        "cache": "uncontrolled/warming, not cold-cache",
        "limitations": "One pass; no speedup, correctness equivalence or profitability claim",
        "sources": {str(path): digest(path) for path in
                    [*Path("adaptivedb").rglob("*.py"),
                     Path("benchmarks/job/official.py"), Path(__file__).resolve()]},
    }
    write_json(output / "manifest.json", manifest)
    report = {"status": "incomplete", "queries": []}
    write_json(output / "results.json", report)
    started = time.perf_counter()
    environment = dict(os.environ, METAQUERY_JOB_PILOT_DSN=dsn)
    for name in QUERY_NAMES:
        if time.perf_counter() - started >= 1800:
            report["stop_reason"] = "block_deadline"
            break
        try:
            child = subprocess.run(
                [sys.executable, "-m", "experiments.job_native_pilot", "--worker",
                 "--assets", str(assets.resolve()), "--query", name],
                env=environment, capture_output=True, text=True, timeout=45, check=False,
            )
            if child.returncode:
                result = {"query_id": name[:-4], "status": "worker_failed",
                          "returncode": child.returncode}
            else:
                result = json.loads(child.stdout)
                if (result.get("query_id") != name[:-4]
                        or result.get("status") not in ("ok", "statement_timeout")):
                    raise ValueError("Malformed worker result")
        except subprocess.TimeoutExpired:
            result = {"query_id": name[:-4], "status": "client_deadline"}
        except (ValueError, OSError):
            result = {"query_id": name[:-4], "status": "worker_failed"}
        report["queries"].append(result)
        write_json(output / "results.json", report)
        print(f"{role}: {name}: {result['status']}", flush=True)
        if result["status"] not in ("ok", "statement_timeout"):
            report["stop_reason"] = result["status"]
            break
    else:
        report["status"] = "complete"
    report["elapsed_seconds"] = time.perf_counter() - started
    write_json(output / "results.json", report)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--role", choices=tuple(DATABASES), default="primary")
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--query", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        result = worker(os.environ["METAQUERY_JOB_PILOT_DSN"], args.assets, args.query)
        print(json.dumps(result, default=str))
    else:
        if args.output is None:
            parser.error("--output is required")
        dsn = make_conninfo(configured_dsn(args.role), dbname=DATABASES[args.role])
        result = run_native_pilot(dsn, args.assets, args.output)
        if result["status"] != "complete":
            raise SystemExit(1)


if __name__ == "__main__":
    main()
