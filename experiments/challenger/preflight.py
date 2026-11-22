"""Fail-closed comparison of primary/shadow fixture snapshots."""
import hashlib
import json
import re
import sys
from uuid import uuid4

import psycopg

from adaptivedb.config import get_settings

from .adapter import FIXTURES
from .supervisor import session_quiescent
from .watchdog import run_process

TABLES = frozenset({"crossover_customers", "crossover_orders"})
REQUIRED_INDEXES = frozenset({"crossover_customers_pkey", "crossover_orders_pkey",
                              "idx_crossover_customers_segment",
                              "idx_crossover_orders_customer"})
REQUIRED_SETTINGS = frozenset({"work_mem", "shared_buffers", "effective_cache_size",
                               "random_page_cost", "seq_page_cost",
                               "max_parallel_workers_per_gather", "jit"})


def inspect_connection(conn) -> dict:
    """Read-only fixture snapshot; caller must enforce an outer client deadline."""
    with conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        conn.execute("SET LOCAL statement_timeout = '30s'")
        host, port, database, version = conn.execute(
            "SELECT inet_server_addr()::text, inet_server_port(), current_database(), "
            "current_setting('server_version')"
        ).fetchone()
        active = conn.execute(
            "SELECT pid FROM pg_stat_activity WHERE datname = current_database() "
            "AND state = 'active' AND pid <> pg_backend_pid()"
        ).fetchall()
        settings = dict(conn.execute(
            "SELECT name, setting FROM pg_settings WHERE name IN "
            "('work_mem','shared_buffers','effective_cache_size','random_page_cost',"
            "'seq_page_cost','max_parallel_workers_per_gather','jit') ORDER BY name"
        ).fetchall())
        indexes = [list(row) for row in conn.execute(
            "SELECT p.indexname, p.indexdef, i.indisvalid, i.indisready FROM pg_indexes p "
            "JOIN pg_class c ON c.relname = p.indexname "
            "AND c.relnamespace = p.schemaname::regnamespace "
            "JOIN pg_index i ON i.indexrelid = c.oid WHERE p.schemaname='public' "
            "AND p.tablename IN ('crossover_customers','crossover_orders') ORDER BY p.indexname"
        ).fetchall()]
        tables = {}
        for name in sorted(TABLES):
            # Table identifiers come only from the fixed module-level allowlist.
            tables[name] = list(conn.execute(
                f"SELECT count(*), bit_xor(hashtextextended(row_to_json(t)::text, 0)) FROM {name} t"
            ).fetchone())
        queries = {}
        for name, sql in FIXTURES.items():
            rows = conn.execute(sql).fetchall()
            digest = hashlib.sha256(json.dumps(rows, default=str, separators=(",", ":"))
                                    .encode()).hexdigest()
            queries[name] = [len(rows), digest]
    return {"endpoint": [host, port, database], "server_version": version,
            "active": [row[0] for row in active], "settings": settings,
            "indexes": indexes, "tables": tables, "queries": queries}


def validate_pair(primary: dict, shadow: dict) -> None:
    """Require independent endpoints and equal, nonempty fixture evidence.

    Fingerprints are collision-prone diagnostics, not proof of exact row equality.
    Snapshot collection is a separate read-only operation.
    """
    for record in (primary, shadow):
        if not isinstance(record, dict):
            raise ValueError("missing snapshot")
        endpoint = record.get("endpoint")
        tables, queries = record.get("tables"), record.get("queries")
        if (not isinstance(endpoint, (list, tuple)) or len(endpoint) != 3
                or any(v is None or v == "" for v in endpoint)
                or not isinstance(record.get("active"), list) or record["active"]
                or not isinstance(record.get("server_version"), str)
                or not record["server_version"] or not isinstance(record.get("settings"), dict)
                or set(record["settings"]) != REQUIRED_SETTINGS
                or any(not isinstance(v, str) or not v for v in record["settings"].values())
                or not isinstance(record.get("indexes"), list)
                or not record["indexes"] or not isinstance(tables, dict)
                or set(tables) != TABLES or not isinstance(queries, dict)
                or set(queries) != set(FIXTURES)):
            raise ValueError("incomplete snapshot or active sessions")
        for value in tables.values():
            if (not isinstance(value, (list, tuple)) or len(value) != 2
                    or type(value[0]) is not int or value[0] <= 0
                    or type(value[1]) is not int):
                raise ValueError("invalid table fingerprint")
        if (any(not isinstance(row, (tuple, list)) or len(row) != 4
                or not isinstance(row[0], str) or not isinstance(row[1], str) or not row[1]
                or row[2] is not True or row[3] is not True
                for row in record["indexes"])
                or not REQUIRED_INDEXES.issubset({row[0] for row in record["indexes"]})):
            raise ValueError("required index missing")
        for value in queries.values():
            if (not isinstance(value, (list, tuple)) or len(value) != 2
                    or type(value[0]) is not int or value[0] < 0
                    or not isinstance(value[1], str) or not value[1]):
                raise ValueError("invalid result fingerprint")
    if primary["endpoint"] == shadow["endpoint"]:
        raise ValueError("primary and shadow are not isolated")
    for key in ("server_version", "settings", "tables", "indexes", "queries"):
        if primary[key] != shadow[key]:
            raise ValueError(f"primary/shadow {key} mismatch")


def supervised_preflight() -> tuple[dict, dict]:
    """Collect read-only snapshots in a bounded, uniquely tagged process."""
    tag = "mqch_" + uuid4().hex[:24]
    child = run_process([sys.executable, "-m", "experiments.challenger.preflight"],
                        80, input_text=json.dumps({"tag": tag}))
    primary_clean = session_quiescent("primary", tag)
    shadow_clean = session_quiescent("shadow", tag)
    if not primary_clean or not shadow_clean:
        raise RuntimeError("preflight cleanup unverified")
    if child["status"] != "ok":
        raise RuntimeError(f"preflight {child['status']}")
    try:
        records = json.loads(child["stdout"])
        if not isinstance(records, list) or len(records) != 2:
            raise ValueError("invalid preflight output")
        validate_pair(*records)
    except (TypeError, KeyError, ValueError) as exc:
        raise RuntimeError("preflight evidence invalid") from exc
    return records[0], records[1]


def main() -> int:
    try:
        tag = json.load(sys.stdin).get("tag", "")
        if not isinstance(tag, str) or not re.fullmatch(r"mqch_[0-9a-f]{24}", tag):
            return 2
        settings = get_settings()
        records = []
        for database in (settings.postgres, settings.shadow_postgres):
            with psycopg.connect(database.dsn, autocommit=True, connect_timeout=5,
                                 application_name=tag) as conn:
                records.append(inspect_connection(conn))
        print(json.dumps(records, allow_nan=False))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "error", "error_type": type(exc).__name__}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
