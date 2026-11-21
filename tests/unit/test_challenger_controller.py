from experiments.challenger.controller import optimize
from experiments.validation_budget.models import PairSample


class Backend:
    def __init__(self, clock):
        self.clock = clock
        self.calls = []

    def run(self, kind, name, remaining_ms):
        self.calls.append((kind, name))
        self.clock[0] += 10
        if kind == "admission":
            return {"status": "ok", "query_ms": 100.0, "rows": 1, "result_hash": "x"}
        if kind == "plan":
            return {"status": "ok", "plan_hash": "native" if name is None else "other",
                    "cost": 1.0}
        return {"status": "ok", "sample": PairSample(
            native_ms=100, candidate_ms=50, native_rows=1, candidate_rows=1,
            native_hash="x", candidate_hash="x")}


def test_one_challenger_and_full_cost_are_counted():
    clock = [0]
    backend = Backend(clock)
    result = optimize(backend.run, ["a", "b"], 20, 500, lambda: clock[0])
    assert result["status"] == "accepted"
    assert result["selected"] == "a"
    assert result["cost_ms"] == 70
    assert backend.calls == [("admission", None), ("plan", None), ("plan", "a"), ("plan", "b"),
                             ("pair", "a"), ("pair", "a"), ("pair", "a")]


def test_deadline_exhaustion_cannot_accept_late_sample():
    clock = [0]
    result = optimize(Backend(clock).run, ["a"], 20, 55, lambda: clock[0])
    assert result["status"] == "budget_exhausted"
    assert result["selected"] is None
    assert result["cost_ms"] == 60


def test_mismatched_admission_result_never_accepts():
    clock = [0]
    backend = Backend(clock)

    def mismatch(kind, name, remaining_ms):
        result = backend.run(kind, name, remaining_ms)
        if kind == "pair":
            result["sample"].native_hash = result["sample"].candidate_hash = "other"
        return result

    result = optimize(mismatch, ["a"], 20, 500, lambda: clock[0])
    assert result["status"] == "reference_mismatch"
    assert result["selected"] is None


def test_controller_emits_started_and_completed_operations():
    clock = [0]
    events = []
    result = optimize(Backend(clock).run, ["a"], 20, 500, lambda: clock[0],
                      observe=events.append)
    assert result["status"] == "accepted"
    assert events[0] == {"phase": "start", "kind": "admission", "name": None}
    assert events[1]["phase"] == "end"
    assert events[1]["status"] == "ok"
    assert len(events) == 12
