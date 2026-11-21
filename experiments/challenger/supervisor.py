"""Fail-closed supervisor for one tagged experimental database worker."""
import json
import math
import re
import sys
from pathlib import Path
from time import perf_counter

import psycopg

from adaptivedb.config import get_settings
from experiments.validation_budget.models import PairSample

from .journal import read_journal
from .watchdog import run_process


def session_quiescent(role: str, tag: str) -> bool:
    """Check only the exact session tag on the configured target database."""
    if role not in ("primary", "shadow") or not re.fullmatch(r"mqch_[0-9a-f]{24}", tag):
        return False
    try:
        settings = get_settings()
        dsn = settings.postgres.dsn if role == "primary" else settings.shadow_postgres.dsn
        with psycopg.connect(dsn, autocommit=True, connect_timeout=3,
                             application_name="mqch_cleanup") as conn:
            with conn.transaction():
                conn.execute("SET TRANSACTION READ ONLY")
                conn.execute("SET LOCAL statement_timeout = '2s'")
                return not conn.execute(
                    "SELECT 1 FROM pg_stat_activity WHERE application_name = %s "
                    "AND datname = current_database() LIMIT 1", (tag,)
                ).fetchone()
    except Exception:
        return False


def run_operation(query_id: str, role: str, kind: str, name: str | None,
                  remaining_ms: float, candidate_first: bool, tag: str) -> dict:
    """Supervise a single worker, including cleanup in the reported wall time."""
    started = perf_counter()
    if (role not in ("primary", "shadow") or not isinstance(tag, str)
            or not re.fullmatch(r"mqch_[0-9a-f]{24}", tag)
            or not isinstance(remaining_ms, (int, float))
            or isinstance(remaining_ms, bool) or not math.isfinite(remaining_ms)
            or remaining_ms < 1):
        return {"status": "invalid_request", "wall_ms": 0.0}
    request = {"query_id": query_id, "role": role, "kind": kind, "name": name,
               "timeout_ms": min(30_000, math.floor(remaining_ms)),
               "candidate_first": candidate_first, "tag": tag}
    child = run_process([sys.executable, "-m", "experiments.challenger.worker"],
                        remaining_ms / 1000, input_text=json.dumps(request))
    clean = session_quiescent(role, tag)
    result = {"status": child["status"], "worker_wall_ms": child["wall_ms"]}
    if not clean:
        result["status"] = "cleanup_unverified"
    elif child["status"] == "ok":
        try:
            payload = json.loads(child["stdout"])
            if not isinstance(payload, dict) or payload.get("status") != "ok":
                raise ValueError("invalid worker response")
            if kind == "pair":
                sample = dict(payload["sample"])
                sample.pop("correct", None)
                payload["sample"] = PairSample(**sample)
            result.update(payload)
        except (ValueError, TypeError, KeyError):
            result["status"] = "invalid_response"
    result["wall_ms"] = (perf_counter() - started) * 1000
    return result


def run_opportunity(query_id: str, horizon: int, cap_ms: float, tag: str,
                    journal_path: Path | None = None) -> dict:
    """Supervise one entire opportunity and charge startup and both cleanup checks."""
    started = perf_counter()
    if (not isinstance(tag, str) or not re.fullmatch(r"mqch_[0-9a-f]{24}", tag)
            or not isinstance(horizon, int) or isinstance(horizon, bool) or horizon < 1
            or not isinstance(cap_ms, (int, float)) or isinstance(cap_ms, bool)
            or not math.isfinite(cap_ms) or cap_ms < 1):
        return {"status": "invalid_request", "selected": None}
    request = {"query_id": query_id, "role": "shadow", "kind": "opportunity",
               "horizon": horizon, "cap_ms": cap_ms, "tag": tag}
    if journal_path is not None:
        journal_path = Path(journal_path)
        if journal_path.exists():
            raise FileExistsError("preserve existing evidence journal")
        request["journal_path"] = str(journal_path.resolve())
    child = run_process([sys.executable, "-m", "experiments.challenger.worker"],
                        cap_ms / 1000, input_text=json.dumps(request))
    clean_primary = session_quiescent("primary", tag)
    clean_shadow = session_quiescent("shadow", tag)
    total_ms = max(child["wall_ms"], (perf_counter() - started) * 1000)
    result = {"status": child["status"], "selected": None, "cost_ms": total_ms,
              "worker_wall_ms": child["wall_ms"]}

    def finish():
        result["cost_ms"] = max(child["wall_ms"], (perf_counter() - started) * 1000)
        if result["status"] == "accepted" and (
            result["cost_ms"] >= cap_ms
            or result["worker_result"]["decision"]["saving_ms"] * horizon <= result["cost_ms"]
        ):
            result["status"] = "nonpositive_full_cost"
            result["selected"] = None
        return result

    if journal_path is not None:
        try:
            result["journal"] = read_journal(journal_path)
        except (OSError, ValueError):
            result["journal_error"] = "unavailable_or_invalid"
    if not clean_primary or not clean_shadow:
        result["status"] = "cleanup_unverified"
        return finish()
    if child["status"] == "ok" and "journal_error" in result:
        result["status"] = "invalid_checkpoint"
        return finish()
    if child["status"] != "ok":
        return finish()
    try:
        payload = json.loads(child["stdout"])
        if not isinstance(payload, dict) or not isinstance(payload.get("status"), str):
            raise ValueError("invalid result")
        if journal_path is not None:
            records = result["journal"]
            if (not records or records[0]["event"] !=
                    {"kind": "opportunity_start", "query_id": query_id}
                    or records[-1]["event"] !=
                    {"kind": "opportunity_result", "result": payload}):
                result["status"] = "invalid_checkpoint"
                return finish()
            completed = [{k: v for k, v in r["event"].items() if k != "phase"}
                         for r in records[1:-1] if r["event"].get("phase") == "end"]
            if completed != payload.get("events", []):
                result["status"] = "invalid_checkpoint"
                return finish()
        result["worker_result"] = payload
        result["status"] = payload["status"]
        if payload["status"] == "accepted":
            saving = payload["decision"]["saving_ms"]
            if (not isinstance(saving, (int, float)) or isinstance(saving, bool)
                    or not math.isfinite(saving) or saving <= 0):
                raise ValueError("invalid saving")
            total_ms = max(child["wall_ms"], (perf_counter() - started) * 1000)
            if total_ms >= cap_ms or saving * horizon <= total_ms:
                result["status"] = "nonpositive_full_cost"
            else:
                result["selected"] = payload["selected"]
    except (ValueError, TypeError, KeyError):
        result["status"] = "invalid_response"
        result["selected"] = None
    return finish()
