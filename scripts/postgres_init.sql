-- PostgreSQL initialization script
-- Runs on first container start for both primary and shadow instances

-- Enable pg_stat_statements extension
CREATE EXTENSION IF NOT EXISTS pg_stat_statements;

-- Create a dedicated schema for AdaptiveDB metadata tables
CREATE SCHEMA IF NOT EXISTS adaptivedb_meta;

-- Query execution log (populated by the telemetry collector)
CREATE TABLE IF NOT EXISTS adaptivedb_meta.query_log (
    id              BIGSERIAL PRIMARY KEY,
    query_hash      TEXT NOT NULL,
    normalized_query TEXT NOT NULL,
    execution_time_ms DOUBLE PRECISION NOT NULL,
    planning_time_ms  DOUBLE PRECISION NOT NULL,
    rows_returned   INTEGER NOT NULL,
    plan_json       JSONB,
    hint_set        TEXT,
    recorded_at     TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_query_log_hash ON adaptivedb_meta.query_log(query_hash);
CREATE INDEX IF NOT EXISTS idx_query_log_time ON adaptivedb_meta.query_log(recorded_at);

-- Active policy overrides (fast-path hint lookup)
CREATE TABLE IF NOT EXISTS adaptivedb_meta.active_policies (
    pattern_id      TEXT PRIMARY KEY,
    policy_id       TEXT NOT NULL,
    hint_commands   JSONB NOT NULL DEFAULT '[]',
    speedup         DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    promoted_at     TIMESTAMPTZ DEFAULT NOW(),
    expires_at      TIMESTAMPTZ
);
