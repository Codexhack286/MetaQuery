"""
Knowledge Base Store — SQLite-backed persistent store for optimization policies.

Tracks workload conditions → policy → outcome mappings to enable:
  - Fast lookup of cached policies for known patterns
  - History for model training
  - Staleness invalidation after drift detection
"""
from __future__ import annotations

import json
import logging
import sqlite3
import uuid
from pathlib import Path
from typing import TYPE_CHECKING

from adaptivedb.knowledge_base.models import KBEntry

if TYPE_CHECKING:
    from adaptivedb.config import Settings
    from adaptivedb.controller.models import PromotedPolicy
    from adaptivedb.detector.models import DriftSignal
    from adaptivedb.opportunity.models import Opportunity
    from adaptivedb.validator.models import ValidationResult

logger = logging.getLogger(__name__)

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS kb_entries (
    entry_id        TEXT PRIMARY KEY,
    query_pattern_id TEXT NOT NULL,
    workload_regime TEXT NOT NULL,
    policy_id       TEXT NOT NULL,
    hint_set_commands TEXT NOT NULL,   -- JSON array
    config_overrides  TEXT NOT NULL,   -- JSON object
    observed_speedup  REAL NOT NULL,
    confidence        REAL NOT NULL,
    times_applied     INTEGER DEFAULT 0,
    times_regressed   INTEGER DEFAULT 0,
    is_stale          INTEGER DEFAULT 0,
    stale_reason      TEXT,
    created_at        TEXT NOT NULL,
    last_applied_at   TEXT,
    invalidated_at    TEXT
);
CREATE INDEX IF NOT EXISTS idx_kb_pattern ON kb_entries(query_pattern_id);
CREATE INDEX IF NOT EXISTS idx_kb_stale   ON kb_entries(is_stale);
"""


class KnowledgeBaseStore:
    """
    SQLite-backed knowledge base for optimization policy persistence.
    Thread-safe within a single process (uses check_same_thread=False for asyncio).
    """

    def __init__(self, settings: "Settings") -> None:
        self.settings = settings
        self._db_path = settings.knowledge_base_path
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn: sqlite3.Connection | None = None
        self._init_db()

    def _init_db(self) -> None:
        self._conn = sqlite3.connect(str(self._db_path), check_same_thread=False)
        self._conn.executescript(_SCHEMA_SQL)
        self._conn.commit()
        logger.info("Knowledge base initialized at %s", self._db_path)

    async def record_promotion(
        self,
        opportunity: "Opportunity",
        candidate,
        validation_result: "ValidationResult",
    ) -> KBEntry:
        """Persist a promoted policy to the knowledge base."""
        hint_cmds = candidate.hint_set.to_set_commands() if candidate.hint_set else []
        entry = KBEntry(
            entry_id=str(uuid.uuid4()),
            query_pattern_id=opportunity.query_pattern_id,
            workload_regime="unknown",  # TODO: pass in current regime
            policy_id=candidate.candidate_id,
            hint_set_commands=hint_cmds,
            config_overrides={},
            observed_speedup=validation_result.measured_speedup,
            confidence=0.5,  # TODO: from cost model
        )
        self._upsert_entry(entry)
        logger.debug("KB: recorded promotion for pattern=%s", opportunity.query_pattern_id)
        return entry

    async def mark_stale(self, drift_signal: "DriftSignal") -> int:
        """Mark all active KB entries as stale after a drift event."""
        from datetime import datetime, timezone

        assert self._conn is not None
        cur = self._conn.execute(
            "UPDATE kb_entries SET is_stale = 1, stale_reason = ?, invalidated_at = ? "
            "WHERE is_stale = 0",
            (
                f"drift: {drift_signal.previous_regime.value} → {drift_signal.new_regime.value}",
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        self._conn.commit()
        count = cur.rowcount
        logger.info("KB: marked %d entries as stale after drift.", count)
        return count

    def lookup(self, query_pattern_id: str) -> KBEntry | None:
        """Look up a non-stale KB entry for a query pattern."""
        assert self._conn is not None
        row = self._conn.execute(
            "SELECT * FROM kb_entries WHERE query_pattern_id = ? AND is_stale = 0 "
            "ORDER BY observed_speedup DESC LIMIT 1",
            (query_pattern_id,),
        ).fetchone()
        if row:
            return self._row_to_entry(row)
        return None

    def _upsert_entry(self, entry: KBEntry) -> None:
        assert self._conn is not None
        from datetime import datetime

        self._conn.execute(
            """
            INSERT OR REPLACE INTO kb_entries VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
            )
            """,
            (
                entry.entry_id,
                entry.query_pattern_id,
                entry.workload_regime,
                entry.policy_id,
                json.dumps(entry.hint_set_commands),
                json.dumps(entry.config_overrides),
                entry.observed_speedup,
                entry.confidence,
                entry.times_applied,
                entry.times_regressed,
                int(entry.is_stale),
                entry.stale_reason,
                entry.created_at.isoformat(),
                entry.last_applied_at.isoformat() if entry.last_applied_at else None,
                entry.invalidated_at.isoformat() if entry.invalidated_at else None,
            ),
        )
        self._conn.commit()

    def _row_to_entry(self, row: tuple) -> KBEntry:
        cols = [
            "entry_id", "query_pattern_id", "workload_regime", "policy_id",
            "hint_set_commands", "config_overrides", "observed_speedup", "confidence",
            "times_applied", "times_regressed", "is_stale", "stale_reason",
            "created_at", "last_applied_at", "invalidated_at",
        ]
        d = dict(zip(cols, row))
        d["hint_set_commands"] = json.loads(d["hint_set_commands"])
        d["config_overrides"] = json.loads(d["config_overrides"])
        d["is_stale"] = bool(d["is_stale"])
        return KBEntry(**d)
