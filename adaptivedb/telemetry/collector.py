"""Telemetry Collector — queries EXPLAIN ANALYZE + pg_stat_statements + OS metrics."""
from __future__ import annotations

import hashlib
import logging
import time
from typing import TYPE_CHECKING, Any

import psutil
import psycopg

from adaptivedb.telemetry.models import (
    QueryPatternStats,
    QueryRecord,
    SystemMetrics,
    TelemetrySnapshot,
)

if TYPE_CHECKING:
    from adaptivedb.config import Settings

logger = logging.getLogger(__name__)


def _normalize_query(query: str) -> str:
    """
    Lightweight query normalization: strip whitespace, lowercase keywords.
    Replace literal values with placeholders.
    In production, use a proper SQL parser (sqlparse).
    """
    import re
    import sqlparse

    parsed = sqlparse.format(query, strip_comments=True, strip_whitespace=True, keyword_case="upper")
    # Replace numeric/string literals with placeholders
    parsed = re.sub(r"'[^']*'", "'?'", parsed)
    parsed = re.sub(r"\b\d+\b", "?", parsed)
    return parsed.strip()


def _query_pattern_id(normalized: str) -> str:
    return hashlib.md5(normalized.encode()).hexdigest()[:16]


class TelemetryCollector:
    """
    Collects per-query execution telemetry from PostgreSQL and system metrics.

    Data sources:
      - pg_stat_statements: aggregate statistics per normalized query
      - EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON): per-execution plan details
      - psutil: CPU, memory, disk, network at collection time
    """

    def __init__(self, settings: "Settings") -> None:
        self.settings = settings
        self._last_pg_stat: dict[str, dict[str, Any]] = {}
        self._last_pg_stat_time: float | None = None

    async def collect(self) -> TelemetrySnapshot:
        """Return a fresh telemetry snapshot."""
        system_metrics = self._collect_system_metrics()
        pg_stats, pattern_stats = await self._collect_pg_stats()

        snapshot = TelemetrySnapshot(
            system_metrics=system_metrics,
            pg_stat_statements=pg_stats,
            pattern_stats=pattern_stats,
        )
        logger.debug(
            "Telemetry snapshot: %d patterns, cpu=%.1f%%",
            len(pattern_stats),
            system_metrics.cpu_percent if system_metrics else 0.0,
        )
        return snapshot

    def _collect_system_metrics(self) -> SystemMetrics:
        """Collect OS-level metrics via psutil."""
        try:
            cpu = psutil.cpu_percent(interval=None)
            mem = psutil.virtual_memory().percent
            disk = psutil.disk_io_counters()
            net = psutil.net_io_counters()
            return SystemMetrics(
                cpu_percent=cpu,
                memory_percent=mem,
                disk_read_mb=disk.read_bytes / 1e6 if disk else 0.0,
                disk_write_mb=disk.write_bytes / 1e6 if disk else 0.0,
                network_sent_mb=net.bytes_sent / 1e6 if net else 0.0,
                network_recv_mb=net.bytes_recv / 1e6 if net else 0.0,
            )
        except Exception:
            logger.exception("Failed to collect system metrics.")
            return SystemMetrics(
                cpu_percent=0.0, memory_percent=0.0,
                disk_read_mb=0.0, disk_write_mb=0.0,
                network_sent_mb=0.0, network_recv_mb=0.0,
            )

    async def _collect_pg_stats(self) -> tuple[list[dict], list[QueryPatternStats]]:
        """
        Query pg_stat_statements for aggregate telemetry.
        Returns raw rows + parsed QueryPatternStats.
        """
        try:
            async with await psycopg.AsyncConnection.connect(
                self.settings.postgres.dsn, autocommit=True
            ) as conn:
                rows = await conn.execute(
                    """
                    SELECT
                        queryid,
                        query,
                        calls,
                        mean_exec_time,
                        stddev_exec_time,
                        min_exec_time,
                        max_exec_time,
                        total_exec_time,
                        rows,
                        shared_blks_hit,
                        shared_blks_read,
                        temp_blks_written
                    FROM pg_stat_statements
                    WHERE calls > 0
                    ORDER BY total_exec_time DESC
                    LIMIT 200
                    """
                )
                raw = [dict(zip([d.name for d in rows.description], row)) async for row in rows]
        except Exception:
            logger.exception("Failed to query pg_stat_statements.")
            return [], []

        now = time.monotonic()
        elapsed_min = (
            (now - self._last_pg_stat_time) / 60.0
            if self._last_pg_stat_time is not None
            else 0.0
        )
        pattern_stats: list[QueryPatternStats] = []
        for row in raw:
            query_text = row.get("query", "") or ""
            normalized = _normalize_query(query_text)
            pid = _query_pattern_id(normalized)
            calls = row.get("calls", 0) or 0
            total_time = row.get("total_exec_time", 0.0) or 0.0
            previous = self._last_pg_stat.get(str(row.get("queryid")), {})
            previous_calls = previous.get("calls", 0) or 0
            calls_delta = max(calls - previous_calls, 0)

            # Estimate frequency: we don't have a wall-clock window here;
            # use total_exec_time as a cost proxy for now
            # TODO: track delta between snapshots for accurate frequency
            stats = QueryPatternStats(
                pattern_id=pid,
                normalized_query=normalized[:500],
                query_text=query_text,
                execution_count=calls,
                avg_latency_ms=row.get("mean_exec_time", 0.0) or 0.0,
                p95_latency_ms=row.get("max_exec_time", 0.0) or 0.0,  # proxy until proper percentile
                p99_latency_ms=row.get("max_exec_time", 0.0) or 0.0,
                total_cost_ms=total_time,
                frequency_per_min=(calls_delta / elapsed_min if elapsed_min > 0 else 0.0),
            )
            pattern_stats.append(stats)

        self._last_pg_stat = {
            str(row.get("queryid")): row for row in raw if row.get("queryid") is not None
        }
        self._last_pg_stat_time = now

        return raw, pattern_stats
