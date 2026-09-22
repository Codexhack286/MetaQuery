"""Unit tests for the Optimization Opportunity Gate."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from adaptivedb.opportunity.gate import OpportunityGate
from adaptivedb.telemetry.models import QueryPatternStats, TelemetrySnapshot


@pytest.fixture
def settings():
    from adaptivedb.config import get_settings
    return get_settings()


@pytest.fixture
def gate(settings):
    return OpportunityGate(settings)


def _make_snapshot(patterns: list[dict]) -> TelemetrySnapshot:
    stats = [
        QueryPatternStats(
            pattern_id=p["id"],
            normalized_query=p.get("query", "SELECT 1"),
            execution_count=p.get("count", 10),
            avg_latency_ms=p["latency"],
            p95_latency_ms=p["latency"] * 1.2,
            p99_latency_ms=p["latency"] * 1.5,
            total_cost_ms=p["latency"] * p.get("count", 10),
            frequency_per_min=p["freq"],
        )
        for p in patterns
    ]
    return TelemetrySnapshot(pattern_stats=stats)


def test_no_opportunities_for_fast_queries(gate):
    """Queries below latency threshold should not be flagged."""
    snapshot = _make_snapshot([
        {"id": "q1", "latency": 10.0, "freq": 100.0},
        {"id": "q2", "latency": 50.0, "freq": 50.0},
    ])
    opps = gate._rule_based_gate(snapshot)
    assert len(opps) == 0


def test_no_opportunities_for_infrequent_slow_queries(gate):
    """Slow but rare queries should not be flagged (low expected value)."""
    snapshot = _make_snapshot([
        {"id": "q1", "latency": 2000.0, "freq": 0.1},  # below freq threshold
    ])
    opps = gate._rule_based_gate(snapshot)
    assert len(opps) == 0


def test_opportunity_detected_for_frequent_slow_query(gate):
    """Frequent + slow query should be flagged as an opportunity."""
    snapshot = _make_snapshot([
        {"id": "q1", "latency": 1500.0, "freq": 20.0},
    ])
    opps = gate._rule_based_gate(snapshot)
    assert len(opps) == 1
    assert opps[0].query_pattern_id == "q1"
    assert opps[0].avg_latency_ms == 1500.0


def test_multiple_opportunities_ranked_correctly(gate):
    """Multiple patterns above threshold should all be returned."""
    snapshot = _make_snapshot([
        {"id": "q1", "latency": 1000.0, "freq": 10.0},
        {"id": "q2", "latency": 2000.0, "freq": 15.0},
        {"id": "q3", "latency": 50.0,   "freq": 200.0},  # fast, excluded
    ])
    opps = gate._rule_based_gate(snapshot)
    assert len(opps) == 2
    pattern_ids = {o.query_pattern_id for o in opps}
    assert "q1" in pattern_ids
    assert "q2" in pattern_ids
    assert "q3" not in pattern_ids


def test_opportunity_fields_populated(gate):
    """Opportunity objects should have all required fields set."""
    snapshot = _make_snapshot([{"id": "q1", "latency": 800.0, "freq": 10.0}])
    opps = gate._rule_based_gate(snapshot)
    opp = opps[0]
    assert opp.opportunity_id != ""
    assert opp.query_pattern_id == "q1"
    assert opp.estimated_savings_ms > 0
    assert opp.estimated_optimization_cost_ms > 0


def test_opportunity_keeps_executable_query_text(gate):
    """The gate should forward original SQL to the shadow executor."""
    snapshot = _make_snapshot([{"id": "q1", "latency": 800.0, "freq": 10.0}])
    snapshot.pattern_stats[0].query_text = "SELECT * FROM accounts WHERE id = 42"

    opp = gate._rule_based_gate(snapshot)[0]

    assert opp.normalized_query == "SELECT * FROM accounts WHERE id = 42"


def test_analytics_json_has_six_queries():
    data = json.loads(Path("benchmarks/adaptiveshop/queries/analytics.json").read_text())
    assert len(data) == 6
    assert any("JOIN" in q["sql"].upper() for q in data)
    assert any("GROUP BY" in q["sql"].upper() for q in data)
