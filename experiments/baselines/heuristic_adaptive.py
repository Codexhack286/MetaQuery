"""Rule-based AdaptiveDB experiment with shadow validation and net-benefit gating."""
from __future__ import annotations

import hashlib
import json
import logging
import time
from pathlib import Path

import psycopg

from adaptivedb.candidate_search.models import HintSet

logger = logging.getLogger(__name__)

_HINT_TEMPLATES = (
    HintSet(),
    HintSet(enable_hashjoin=True, enable_nestloop=False, enable_mergejoin=False),
    HintSet(enable_hashjoin=False, enable_nestloop=False, enable_mergejoin=True),
    HintSet(enable_hashjoin=False, enable_nestloop=True, enable_mergejoin=False),
    HintSet(enable_seqscan=False, enable_indexscan=True),
    HintSet(enable_seqscan=False, enable_indexscan=False, enable_bitmapscan=True),
    HintSet(enable_seqscan=True, enable_indexscan=False, enable_bitmapscan=False),
)
_PLAN_COST_MARGIN = 0.99


def gate_for_validation(
    native_ms: float,
    runs: int,
    latency_threshold_ms: float,
    frequency_threshold: float,
    min_net_benefit_ratio: float,
    min_expected_savings_ms: float,
) -> tuple[bool, str | None]:
    """Decide whether expected future savings justify shadow validation."""
    frequency_per_min = runs * 60.0
    if native_ms < latency_threshold_ms:
        return False, "latency_below_threshold"
    if frequency_per_min < frequency_threshold:
        return False, "frequency_below_threshold"
    expected_savings = native_ms * runs * min_net_benefit_ratio
    if expected_savings < min_expected_savings_ms:
        return False, "expected_savings_below_validation_budget"
    return True, None


def _result_hash(rows) -> str:
    return hashlib.sha256(
        json.dumps(rows, default=str, separators=(",", ":")).encode()
    ).hexdigest()


def _estimate_plan_full(
    conn, sql: str, hint_set: HintSet | None = None
) -> tuple[float, str, dict]:
    """Estimated cost, plan hash, and raw root plan dict (for feature extraction)."""
    commands = hint_set.to_local_set_commands() if hint_set else []
    with conn.transaction():
        for command in commands:
            conn.execute(command)
        plan = conn.execute(f"EXPLAIN (FORMAT JSON) {sql}").fetchone()[0]
    root = plan[0].get("Plan", {})
    def plan_signature(node: dict) -> dict:
        signature = {
            key: node.get(key)
            for key in ("Node Type", "Join Type", "Strategy", "Index Name")
            if node.get(key) is not None
        }
        signature["Plans"] = [plan_signature(child) for child in node.get("Plans", [])]
        return signature

    signature = plan_signature(root)
    return (
        float(root.get("Total Cost", 0.0)),
        hashlib.sha256(json.dumps(signature, sort_keys=True).encode()).hexdigest()[:16],
        root,
    )


def _estimate_plan(conn, sql: str, hint_set: HintSet | None = None) -> tuple[float, str]:
    cost, plan_hash, _ = _estimate_plan_full(conn, sql, hint_set)
    return cost, plan_hash


def _run_query(conn, sql: str, hint_set: HintSet | None = None) -> tuple[float, int, str]:
    commands = hint_set.to_local_set_commands() if hint_set else []
    with conn.transaction():
        for command in commands:
            conn.execute(command)
        started = time.perf_counter()
        plan = conn.execute(f"EXPLAIN (ANALYZE, FORMAT JSON) {sql}").fetchone()[0]
        execution_ms = plan[0].get("Execution Time", (time.perf_counter() - started) * 1000.0)
        rows = conn.execute(sql).fetchall()
        return float(execution_ms), len(rows), _result_hash(rows)


def run_heuristic_adaptive(
    dsn: str,
    shadow_dsn: str,
    query_file: Path,
    output_file: Path,
    runs: int = 3,
    latency_threshold_ms: float = 500.0,
    frequency_threshold: float = 5.0,
    min_net_benefit_ratio: float = 0.05,
    min_expected_savings_ms: float = 50.0,
    warmup_runs: int = 0,
) -> None:
    """Evaluate and promote bounded hint candidates only when net benefit is positive."""
    queries = json.loads(query_file.read_text())
    results = []
    total_overhead_ms = 0.0

    with psycopg.connect(dsn, autocommit=True) as primary, psycopg.connect(
        shadow_dsn, autocommit=False
    ) as shadow:
        for entry in queries:
            query_id = entry["id"]
            sql = entry["sql"]
            for _ in range(warmup_runs):
                _run_query(primary, sql)
            native_ms, native_rows, native_hash = _run_query(primary, sql)
            gated, gate_skip_reason = gate_for_validation(
                native_ms,
                runs,
                latency_threshold_ms,
                frequency_threshold,
                min_net_benefit_ratio,
                min_expected_savings_ms,
            )
            best = None
            candidate_evaluations = []
            validation_started = time.perf_counter()

            if gated:
                baseline_plan_cost, baseline_plan_hash = _estimate_plan(shadow, sql)
                for hint_set in _HINT_TEMPLATES:
                    candidate_plan_cost, candidate_plan_hash = _estimate_plan(shadow, sql, hint_set)
                    evaluation = {
                        "hint_commands": hint_set.to_set_commands(),
                        "plan_hash": candidate_plan_hash,
                        "estimated_cost": candidate_plan_cost,
                        "plan_divergence": candidate_plan_hash != baseline_plan_hash,
                        "estimated_improvement": (
                            baseline_plan_cost > 0
                            and candidate_plan_cost < baseline_plan_cost
                        ),
                        "measured_improvement": None,
                        "net_improvement": None,
                    }
                    if candidate_plan_hash == baseline_plan_hash:
                        evaluation["skip_reason"] = "same_plan"
                        candidate_evaluations.append(evaluation)
                        continue
                    if (
                        baseline_plan_cost > 0
                        and candidate_plan_cost >= baseline_plan_cost * _PLAN_COST_MARGIN
                        and candidate_plan_hash == baseline_plan_hash
                    ):
                        evaluation["skip_reason"] = "estimated_cost_not_lower"
                        candidate_evaluations.append(evaluation)
                        continue
                    candidate_ms, candidate_rows, candidate_hash = _run_query(shadow, sql, hint_set)
                    if candidate_rows != native_rows or candidate_hash != native_hash:
                        evaluation["skip_reason"] = "result_mismatch"
                        candidate_evaluations.append(evaluation)
                        continue
                    speedup = (native_ms - candidate_ms) / max(native_ms, 1.0)
                    savings_ms = max(native_ms - candidate_ms, 0.0) * runs
                    net_benefit_ms = savings_ms - (time.perf_counter() - validation_started) * 1000.0
                    evaluation.update({
                        "measured_ms": candidate_ms,
                        "speedup": speedup,
                        "net_benefit_ms": net_benefit_ms,
                        "measured_improvement": candidate_ms < native_ms,
                        "net_improvement": net_benefit_ms > 0,
                        "validated": True,
                    })
                    candidate_evaluations.append(evaluation)
                    if best is None or net_benefit_ms > best["net_benefit_ms"]:
                        best = {
                            "hint_commands": hint_set.to_set_commands(),
                            "candidate_ms": candidate_ms,
                            "candidate_plan_cost": candidate_plan_cost,
                            "speedup": speedup,
                            "net_benefit_ms": net_benefit_ms,
                            "result_hash": candidate_hash,
                        }

            validation_overhead_ms = (time.perf_counter() - validation_started) * 1000.0
            total_overhead_ms += validation_overhead_ms
            promoted = bool(
                best
                and best["net_benefit_ms"] > 0
                and best["speedup"] >= min_net_benefit_ratio
            )
            active_hint_set = None
            if promoted:
                active_hint_set = HintSet()
                for hint_set in _HINT_TEMPLATES:
                    if hint_set.to_set_commands() == best["hint_commands"]:
                        active_hint_set = hint_set
                        break

            latencies = [_run_query(primary, sql, active_hint_set)[0] for _ in range(runs)]
            avg_ms = sum(latencies) / len(latencies)
            results.append({
                "query_id": query_id,
                "method": "heuristic_adaptive",
                "gated": gated,
                "gate_skip_reason": gate_skip_reason,
                "promoted": promoted,
                "native_avg_ms": native_ms,
                "latencies_ms": latencies,
                "avg_ms": avg_ms,
                "validation_overhead_ms": validation_overhead_ms,
                "candidate": best,
                "baseline_plan_hash": baseline_plan_hash if gated else None,
                "candidate_evaluations": candidate_evaluations,
            })
            logger.info(
                "Query %s: avg=%.3fms gated=%s promoted=%s overhead=%.1fms",
                query_id,
                avg_ms,
                gated,
                promoted,
                validation_overhead_ms,
            )

    output_file.parent.mkdir(parents=True, exist_ok=True)
    output_file.write_text(json.dumps({
        "queries": results,
        "total_validation_overhead_ms": total_overhead_ms,
    }, indent=2))
    logger.info("Heuristic AdaptiveDB results written to %s", output_file)