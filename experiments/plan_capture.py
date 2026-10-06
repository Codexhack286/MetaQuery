"""Shared plan-feature capture for sweep scripts (offline trace enrichment).

Uses the production PlanFeatureExtractor on EXPLAIN (FORMAT JSON) root
plans and flattens the result to JSON-serializable trace fields.
"""
from __future__ import annotations

from typing import Any

from adaptivedb.cost_model.feature_extractor import PlanFeatureExtractor

_EXTRACTOR = PlanFeatureExtractor()


def compact_plan_features(pattern_id: str, root: dict[str, Any]) -> dict[str, Any]:
    """Extract a compact JSON-serializable plan-shape dict from a plan root."""
    feats = _EXTRACTOR.extract(pattern_id, root)
    return {
        "plan_num_joins": feats.num_joins,
        "plan_has_hashjoin": feats.has_hash_join,
        "plan_has_mergejoin": feats.has_merge_join,
        "plan_has_nestloop": feats.has_nested_loop,
        "plan_num_aggs": feats.num_aggregations,
        "plan_num_sorts": feats.num_sorts,
        "plan_est_rows": feats.estimated_rows,
    }
