"""Versioned deterministic fixtures must not alter the frozen v1 protocol."""
import json
from pathlib import Path

import pytest


def test_v2_changes_only_fixture_path_and_protocol_identity():
    from experiments.learned_admission.collect import default_protocol, validate_protocol

    old = default_protocol()
    new = default_protocol("ordered-analytics-v2")
    assert new["protocol_version"] == "ordered-analytics-v2"
    assert new["fixture_paths"][:2] == old["fixture_paths"][:2]
    assert new["fixture_paths"][2] != old["fixture_paths"][2]
    comparable = {k: v for k, v in new.items() if k != "protocol_version"}
    comparable["fixture_paths"] = old["fixture_paths"]
    assert comparable == old
    validate_protocol(old)
    validate_protocol(new)
    with pytest.raises(ValueError):
        validate_protocol({**new, "discovery_budget_ms": 4000})
    with pytest.raises(ValueError):
        default_protocol("unknown-version")


def test_ordered_fixtures_keep_query_identity_and_sales_trend():
    from experiments.learned_admission.collect import default_protocol

    old = json.loads(Path("benchmarks/adaptiveshop/queries/analytics.json").read_text())
    new = json.loads(Path(default_protocol("ordered-analytics-v2")["fixture_paths"][2]).read_text())
    assert [q["query_id"] for q in new] == [q["query_id"] for q in old]
    assert new[3]["sql"] == old[3]["sql"]  # Already orders by its unique grouping key.


def test_v1_cannot_be_silently_mislabeled_as_v2():
    from experiments.learned_admission.collect import default_protocol, validate_protocol

    with pytest.raises(ValueError):
        validate_protocol({**default_protocol(), "protocol_version": "ordered-analytics-v2"})
