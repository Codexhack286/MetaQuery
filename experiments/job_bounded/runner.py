"""Parent-owned durable supervision; never modifies production decision code."""
from __future__ import annotations

import argparse
import json
import os
import queue
import random
import re
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import psutil
import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

from adaptivedb.config import get_settings
from benchmarks.job.official import (
    DATABASES,
    QUERY_NAMES,
    REVISION,
    TABLES,
    check_disk_space,
    configured_dsn,
    validate_admin_route,
)

from .contracts import (
    VERSION,
    checkpoint,
    frozen_settings,
    reconcile_costs,
    validate_protocol,
    verify_frozen_inputs,
)

TAG = re.compile(r"mqjob_[0-9a-f]{12}_[0-9]+[a-z]_[a-z0-9]+\Z")


class Watchdog:
    def __init__(self, mode: str, query_id: str, start_ns: int, collection_end_ns: int):
        self.mode, self.query_id = mode, query_id
        self.start_ns, self.collection_end_ns = start_ns, collection_end_ns
        self.worker_end_ns = start_ns + (45 if mode == "admission" else 1800) * 10**9
        self.primary = None
        self.seq, self.stamp, self.terminal = 0, start_ns, False

    @property
    def deadline_ns(self):
        return min(self.collection_end_ns, self.worker_end_ns,
                   self.primary[1] + 45 * 10**9 if self.primary else self.worker_end_ns)

    def reason(self, now: int) -> str:
        if now >= self.collection_end_ns:
            return "collection_deadline"
        if self.primary and now >= self.primary[1] + 45 * 10**9:
            return "client_deadline"
        return "client_deadline" if self.mode == "admission" else "opportunity_deadline"

    def observe(self, event: dict):
        if (self.terminal or event["protocol_version"] != VERSION
                or event["seq"] != self.seq + 1 or event["query_id"] != self.query_id
                or event["monotonic_ns"] < self.stamp):
            raise ValueError("Invalid worker event identity/order")
        kind = event["kind"]
        if kind == "primary_start":
            if self.primary or not event.get("sample_id"):
                raise ValueError("Nested/unidentified primary arm")
        elif kind == "primary_end":
            if not self.primary or self.primary[0] != event.get("sample_id"):
                raise ValueError("Unmatched primary arm end")
        elif kind == "result" and self.primary:
            raise ValueError("Result before primary arm completed")
        if kind == "primary_start":
            self.primary = event["sample_id"], event["monotonic_ns"]
        elif kind == "primary_end":
            self.primary = None
        self.seq, self.stamp = event["seq"], event["monotonic_ns"]
        self.terminal = kind in ("fatal", "result")


def tagged_backends(prefix: str) -> list:
    rows = []
    for role in ("primary", "shadow"):
        dsn = configured_dsn(role)
        validate_admin_route(dsn, role)
        with psycopg.connect(make_conninfo(
            dsn, dbname="postgres", application_name="mqjob_cleanup", connect_timeout=5
        ), autocommit=True) as connection:
            with connection.transaction():
                connection.execute("SET TRANSACTION READ ONLY")
                connection.execute("SET LOCAL statement_timeout='5s'")
                rows += connection.execute(
                    "SELECT pid, datname, state FROM pg_stat_activity "
                    "WHERE application_name=%s AND datname IN (%s,%s)",
                    (prefix, DATABASES["primary"], DATABASES["shadow"]),
                ).fetchall()
    return rows


def ensure_quiescent(session_prefix: str, cleanup_seconds: float = 60) -> dict:
    if not TAG.fullmatch(session_prefix):
        raise ValueError("Unapproved session tag")
    started = time.monotonic()
    while True:
        try:
            remaining = tagged_backends(session_prefix)
        except Exception as exc:
            return {"status": "cleanup_unverified", "error_type": type(exc).__name__,
                    "elapsed_seconds": time.monotonic() - started}
        if not remaining:
            return {"status": "quiescent", "elapsed_seconds": time.monotonic() - started}
        if time.monotonic() - started >= cleanup_seconds:
            return {"status": "cleanup_unverified", "remaining": remaining,
                    "elapsed_seconds": time.monotonic() - started}
        time.sleep(min(1., cleanup_seconds - (time.monotonic() - started)))


def preflight(assets: Path, protocol: dict, output: Path) -> dict:
    if output.exists():
        raise FileExistsError("Preserve existing output")
    snapshot = verify_frozen_inputs(protocol, assets)
    snapshot["settings"] = frozen_settings(get_settings())
    check_disk_space()
    snapshot["host_memory"] = dict(psutil.virtual_memory()._asdict())
    snapshot["docker"] = json.loads(subprocess.check_output(
        ["docker", "info", "--format", '{"memory_bytes":{{.MemTotal}},"cpus":{{.NCPU}}}'],
        text=True, timeout=30,
    ))
    if snapshot["host_memory"]["available"] < 2 * 1024**3:
        raise RuntimeError("Less than 2 GiB host memory available; do not start")
    fixtures = {}
    for role in ("primary", "shadow"):
        dsn = configured_dsn(role)
        validate_admin_route(dsn, role)
        with psycopg.connect(make_conninfo(
            dsn, dbname=DATABASES[role], application_name="mqjob_preflight",
            connect_timeout=5,
        ), autocommit=True) as conn:
            with conn.transaction():
                conn.execute("SET TRANSACTION READ ONLY")
                marker = conn.execute(
                    "SELECT manifest_sha256, revision FROM metaquery_job_control.fixture"
                ).fetchall()
                if marker != [(protocol["asset_manifest_sha256"], REVISION)]:
                    raise ValueError("Isolated fixture marker mismatch")
                counts = {table: conn.execute(sql.SQL("SELECT count(*) FROM {}").format(
                    sql.Identifier(table)
                )).fetchone()[0] for table in TABLES}
                indexes = conn.execute(
                    "SELECT count(*), count(*) FILTER (WHERE NOT i.indisvalid) "
                    "FROM pg_index i JOIN pg_class c ON c.oid=i.indrelid "
                    "JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public'"
                ).fetchone()
                if indexes != (44, 0):
                    raise ValueError("Isolated index inventory changed")
                active = conn.execute(
                    "SELECT datname,backend_type FROM pg_stat_activity "
                    "WHERE pid<>pg_backend_pid() AND state='active'"
                ).fetchall()
                if active:
                    raise RuntimeError("Competing active queries/maintenance; do not start")
                settings = dict(conn.execute(
                    "SELECT name,setting FROM pg_settings WHERE name IN "
                    "('server_version','work_mem','shared_buffers','random_page_cost',"
                    "'effective_cache_size','max_parallel_workers_per_gather','jit',"
                    "'default_statistics_target','lc_collate','server_encoding')"
                ).fetchall())
            fixtures[role] = {"counts": counts, "indexes": indexes, "settings": settings}
    if fixtures["primary"]["counts"] != fixtures["shadow"]["counts"]:
        raise ValueError("Cross-instance exact table counts differ")
    snapshot["fixtures"] = fixtures
    return snapshot


def _reader(stream, messages):
    try:
        for line in stream:
            messages.put(line)
    finally:
        messages.put(None)


def supervise(request: dict, worker_dir: Path, deadline_ns: int) -> dict:
    started = time.monotonic_ns()
    worker_dir.mkdir(parents=True, exist_ok=False)
    checkpoint(worker_dir / "request.json", request)
    watch = Watchdog(request["mode"], request["query_id"], started, deadline_ns)
    events, result, status = [], None, "ok"
    prefix = request["session_prefix"]
    with (worker_dir / "stderr.log").open("w", encoding="utf-8") as error_log:
        process = subprocess.Popen(
            [sys.executable, "-m", "experiments.job_bounded.worker",
             "--request", str((worker_dir / "request.json").resolve())],
            stdout=subprocess.PIPE, stderr=error_log, text=True, encoding="utf-8",
            env=dict(os.environ),
        )
        messages = queue.Queue()
        reader = threading.Thread(target=_reader, args=(process.stdout, messages), daemon=True)
        reader.start()
        try:
            while True:
                remaining = (watch.deadline_ns - time.monotonic_ns()) / 10**9
                if remaining <= 0:
                    status = watch.reason(time.monotonic_ns())
                    break
                try:
                    line = messages.get(timeout=remaining)
                except queue.Empty:
                    status = watch.reason(time.monotonic_ns())
                    break
                if line is None:
                    break
                event = json.loads(line)
                received = time.monotonic_ns()
                if received >= watch.deadline_ns:
                    status = watch.reason(received)
                    break
                if event["monotonic_ns"] > received:
                    raise ValueError("Worker timestamp is in the future")
                watch.observe(event)
                event["received_ns"] = received
                events.append(event)
                if event["kind"] == "result":
                    result = event["result"]
                if event["kind"] == "fatal":
                    status = event["status"]
                    break
        except (ValueError, KeyError, TypeError):
            status = "invalid_event"
        finally:
            if process.poll() is None and (status != "ok" or result is None):
                process.kill()
            try:
                code = process.wait(timeout=max(.001, min(5., (watch.deadline_ns - time.monotonic_ns()) / 10**9)))
            except subprocess.TimeoutExpired:
                process.kill()
                code = process.wait(timeout=5)
                status = "worker_failed" if status == "ok" else status
            reader.join(timeout=1)
            process.stdout.close()
    exited = time.monotonic_ns()
    if (code != 0 or result is None) and status == "ok":
        status = "worker_failed"
    sidecar = worker_dir / "sidecar.json"
    try:
        saved = json.loads(sidecar.read_text(encoding="utf-8"))["events"]
        durable_watch = Watchdog(request["mode"], request["query_id"], started, deadline_ns)
        for event in saved:
            durable_watch.observe(event)
            if event["monotonic_ns"] > exited:
                raise ValueError("Durable event after worker exit")
        received_raw = [{k: v for k, v in e.items() if k != "received_ns"} for e in events]
        if len(saved) < len(events) or saved[:len(events)] != received_raw:
            raise ValueError("Durable checkpoint differs from event stream")
        # Preserve unseen durable evidence, but never upgrade a failed worker.
        events += saved[len(events):]
        checkpoint(worker_dir / "retained-sidecar.json", {"events": saved})
    except (OSError, ValueError, KeyError, TypeError):
        if status == "ok":
            status = "invalid_checkpoint"
    cleanup = ensure_quiescent(prefix)
    if cleanup["status"] != "quiescent":
        status = "cleanup_unverified"
    return {"status": status, "result": result, "events": events,
            "started_ns": started, "ended_ns": exited if status != "ok" else time.monotonic_ns(),
            "process_exit_ns": exited, "cleanup": cleanup, "returncode": code}


def worker_intervals(query_id: str, mode: str, run: dict) -> list[dict]:
    start, end = run["started_ns"], run["ended_ns"]
    if mode == "admission":
        return [{"query_id": query_id, "bucket": "P", "start_ns": start, "end_ns": end}]
    starts = [e["monotonic_ns"] for e in run["events"] if e["kind"] == "evaluation_start"]
    ends = [e.get("received_ns", e["monotonic_ns"]) for e in run["events"]
            if e["kind"] == "evaluation_end"]
    if len(starts) > 1 or len(ends) > 1 or (ends and not starts):
        raise ValueError("Malformed evaluation phase boundaries")
    pieces = [(start, end, "S")]
    if starts:
        a, b = starts[0], ends[0] if ends else end
        if not start <= a <= b <= end:
            raise ValueError("Evaluation outside paid worker interval")
        pieces = [(start, a, "S"), (a, b, "E"), (b, end, "S")]
    return [{"query_id": query_id, "bucket": bucket, "start_ns": a, "end_ns": b}
            for a, b, bucket in pieces]


def collect(assets: Path, output: Path, protocol_path: Path) -> dict:
    if output.exists():
        raise FileExistsError("Preserve existing collection root")
    protocol = json.loads(protocol_path.read_text(encoding="utf-8"))
    validate_protocol(protocol)
    snapshot = preflight(assets, protocol, output)
    output.mkdir(parents=True, exist_ok=False)
    order = [name[:-4] for name in QUERY_NAMES]
    random.Random(42).shuffle(order)
    run_id = uuid.uuid4().hex[:12]
    snapshot.update(protocol_version=VERSION, query_order=order, run_id=run_id)
    checkpoint(output / "manifest.json", snapshot)
    records = {
        qid: {"protocol_version": VERSION, "query_id": qid,
              "sql_sha256": snapshot["sql_hashes"][qid],
              "family_id": re.match(r"\d+", qid)[0], "admission": [], "gate": {},
              "search": {}, "evaluation": {"status": "not_applicable", "samples": []},
              "worker_runs": [], "intervals": [], "status": "not_attempted_budget",
              "costs": reconcile_costs([])}
        for qid in order
    }
    report = {"protocol_version": VERSION, "status": "incomplete", "queries": list(records.values())}
    checkpoint(output / "results.json", report)
    started = time.monotonic_ns()
    cursor = started
    deadline = started + 7200 * 10**9
    stopped = None
    last_work = None

    def execute(qid, mode, index=0):
        nonlocal cursor, last_work
        last_work = qid, mode
        record = records[qid]
        request = {
            "mode": mode, "query_id": qid, "assets": str(assets.resolve()),
            "run_dir": str((output / "state").resolve()), "snapshot": snapshot,
            "session_prefix": f"mqjob_{run_id}_{qid}_{'a'+str(index) if mode == 'admission' else 'o0'}",
            "sample_id": f"{qid}/admission/{index}", "admission": record["admission"],
        }
        run = supervise(request, output / "workers" / qid / f"{mode}-{index}", deadline)
        run["spawn_start_ns"] = run["started_ns"]
        run["started_ns"] = cursor  # Attribute parent scheduling/checkpoint gaps once.
        cursor = run["ended_ns"]
        record["worker_runs"].append({"mode": mode, **run})
        record["intervals"] += worker_intervals(qid, mode, run)
        record["costs"] = reconcile_costs(record["intervals"])
        if run["ended_ns"] > deadline and run["status"] == "ok":
            run["status"] = "collection_deadline"
        return run

    try:
        for qid in order:
            record = records[qid]
            for index in range(3):
                if time.monotonic_ns() >= deadline:
                    stopped = "collection_deadline"
                    break
                run = execute(qid, "admission", index)
                if run["status"] != "ok":
                    record["status"] = stopped = run["status"]
                    break
                sample = run["result"]
                if sample.get("sample_id") != f"{qid}/admission/{index}":
                    raise ValueError("Admission identity mismatch")
                record["admission"].append(sample)
                if sample["status"] == "statement_timeout":
                    record["status"] = "admission_timeout"
                    break
                if sample["status"] != "ok":
                    record["status"] = stopped = "worker_failed"
                    break
                identities = {(s["rows"], s["result_hash"]) for s in record["admission"]}
                if len(identities) != 1:
                    record["status"] = stopped = "integrity_stop"
                    break
                record["status"] = "search_not_attempted_budget"
                checkpoint(output / "results.json", report)
            if stopped:
                break
        if not stopped:
            for qid in order:
                record = records[qid]
                if record["status"] != "search_not_attempted_budget":
                    continue
                if time.monotonic_ns() >= deadline:
                    stopped = "collection_deadline"
                    break
                run = execute(qid, "opportunity")
                partial = next((e["record"] for e in reversed(run["events"]) if "record" in e), {})
                value = run["result"] if run["result"] else partial
                if value:
                    if value.get("query_id") != qid:
                        raise ValueError("Opportunity identity mismatch")
                    for key in ("gate", "search", "evaluation"):
                        record[key] = value.get(key, record[key])
                if run["status"] != "ok":
                    record["status"] = stopped = run["status"]
                    break
                if value.get("status") not in ("gate_skip", "heuristic_skip", "rejected", "promoted"):
                    raise ValueError("Invalid completed opportunity")
                record["status"] = value["status"]
                checkpoint(output / "results.json", report)
        if stopped and stopped != "collection_deadline":
            for record in records.values():
                if record["status"].endswith("_budget"):
                    record["status"] = record["status"].replace("_budget", "_abort")
        report["status"] = "incomplete" if stopped else "complete"
        report["stop_reason"] = stopped
    except BaseException as exc:
        report.update(status="incomplete", stop_reason=type(exc).__name__)
        raise
    finally:
        finished = time.monotonic_ns()
        if last_work and cursor < finished:
            qid, mode = last_work
            tail = {"query_id": qid, "bucket": "P" if mode == "admission" else "S",
                    "start_ns": cursor, "end_ns": finished}
            records[qid].setdefault("parent_intervals", []).append(tail)
            records[qid]["intervals"].append(tail)
            records[qid]["costs"] = reconcile_costs(records[qid]["intervals"])
        report["elapsed_seconds"] = (finished - started) / 10**9
        report["collection_start_ns"] = started
        report["collection_end_ns"] = finished
        report["cleanup_seconds"] = sum(
            run["cleanup"]["elapsed_seconds"] for record in records.values()
            for run in record["worker_runs"]
        )
        checkpoint(output / "results.json", report)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--protocol", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = collect(args.assets, args.output, args.protocol)
    if report["status"] != "complete":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
