from experiments.challenger import backend


def test_backend_routes_admission_and_pairs_and_balances_order(monkeypatch):
    calls = []

    def fake(query, role, kind, name, remaining, first, tag):
        calls.append((query, role, kind, name, remaining, first, tag))
        return {"status": "ok"}

    monkeypatch.setattr(backend, "run_operation", fake)
    run = backend.Backend("join_selective")
    run("admission", None, 100)
    run("plan", None, 90)
    run("pair", "join:nestloop-only", 80)
    run("pair", "join:nestloop-only", 70)
    assert [c[1] for c in calls] == ["primary", "shadow", "shadow", "shadow"]
    assert [c[5] for c in calls] == [False, False, False, True]
    assert len({c[6] for c in calls}) == 4
