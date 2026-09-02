"""
Feature extractor for the cost/benefit model.
Converts a query plan (JSON from EXPLAIN) + telemetry into a flat feature vector.

Reference: PRD §4.3 — Input = query pattern + current plan + runtime state + workload regime + candidate change
"""
from __future__ import annotations

import logging
from typing import Any

from adaptivedb.cost_model.models import PlanFeatures

logger = logging.getLogger(__name__)

# PostgreSQL plan node types that indicate complexity
_JOIN_NODES = {"Hash Join", "Merge Join", "Nested Loop"}
_AGG_NODES = {"Aggregate", "HashAggregate", "GroupAggregate"}
_SORT_NODES = {"Sort"}


def _walk_plan(node: dict[str, Any], features: PlanFeatures) -> None:
    """Recursively walk a EXPLAIN JSON plan node to extract features."""
    node_type = node.get("Node Type", "")

    if node_type in _JOIN_NODES:
        features.num_joins += 1
        if node_type == "Hash Join":
            features.has_hash_join = True
        elif node_type == "Merge Join":
            features.has_merge_join = True
        elif node_type == "Nested Loop":
            features.has_nested_loop = True

    if node_type in _AGG_NODES:
        features.num_aggregations += 1

    if node_type in _SORT_NODES:
        features.num_sorts += 1

    # Recurse into children
    for child in node.get("Plans", []):
        _walk_plan(child, features)


class PlanFeatureExtractor:
    """
    Extracts a PlanFeatures vector from:
      - a PostgreSQL EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) result
      - current system metrics
    """

    def extract(
        self,
        query_pattern_id: str,
        plan_json: dict[str, Any],
        cpu_percent: float = 0.0,
        memory_percent: float = 0.0,
    ) -> PlanFeatures:
        """Extract features from a plan JSON dict."""
        # EXPLAIN JSON wraps plan in a list with one element
        if isinstance(plan_json, list):
            plan_json = plan_json[0] if plan_json else {}

        root = plan_json.get("Plan", plan_json)
        node_type = root.get("Node Type", "Unknown")
        estimated_rows = float(root.get("Plan Rows", 0))
        estimated_cost = float(root.get("Total Cost", 0.0))
        actual_rows = float(root.get("Actual Rows", 0))
        actual_total_ms = float(root.get("Actual Total Time", 0.0))
        shared_hit = float(root.get("Shared Hit Blocks", 0))
        shared_read = float(root.get("Shared Read Blocks", 0))
        temp_written = float(root.get("Temp Written Blocks", 0))

        features = PlanFeatures(
            query_pattern_id=query_pattern_id,
            plan_type=node_type,
            estimated_rows=estimated_rows,
            estimated_cost=estimated_cost,
            actual_rows=actual_rows,
            actual_cost_ms=actual_total_ms,
            shared_blks_hit_ratio=shared_hit / max(shared_hit + shared_read, 1),
            temp_blks_used=temp_written > 0,
            cpu_percent_at_time=cpu_percent,
            memory_percent_at_time=memory_percent,
        )
        _walk_plan(root, features)
        return features

    def to_vector(self, features: PlanFeatures) -> list[float]:
        """Convert PlanFeatures to a numeric feature vector for model input."""
        return [
            features.estimated_rows,
            features.estimated_cost,
            features.actual_rows,
            features.actual_cost_ms,
            float(features.num_joins),
            float(features.num_aggregations),
            float(features.num_sorts),
            float(features.has_hash_join),
            float(features.has_merge_join),
            float(features.has_nested_loop),
            features.shared_blks_hit_ratio,
            float(features.temp_blks_used),
            features.cpu_percent_at_time,
            features.memory_percent_at_time,
        ]
