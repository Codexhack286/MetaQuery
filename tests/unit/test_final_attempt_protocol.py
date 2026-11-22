from experiments.final_attempt import protocol


def test_fixed_protocol_inventory_and_limits():
    assert set(protocol.QUERIES) == {"join_selective", "join_broad", "join_range"}
    assert "c.customer_id <= 50000" in protocol.QUERIES["join_range"]
    assert protocol.HORIZONS == (20, 100)
    assert protocol.SEEDS == (52, 53, 54)
    assert (protocol.OPPORTUNITY_MS, protocol.STATEMENT_MS, protocol.EVALUATION_MS) == (
        5000, 3000, 120000
    )


def test_order_is_deterministic_and_retains_all_decision_identities():
    a = protocol.schedule(52)
    assert a == protocol.schedule(52)
    assert len(a) == 6
    assert set(a) == {(q, h) for q in protocol.QUERIES for h in protocol.HORIZONS}


def test_source_snapshot_detects_content_change(tmp_path):
    file = tmp_path / "module.py"
    file.write_text("old", encoding="utf-8")
    before = protocol.source_hashes([file])
    file.write_text("new", encoding="utf-8")
    assert protocol.source_hashes([file]) != before
