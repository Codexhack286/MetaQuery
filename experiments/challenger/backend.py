"""Experimental controller backend: fresh tagged workers, never production policies."""
from uuid import uuid4

from .supervisor import run_operation


class Backend:
    def __init__(self, query_id: str):
        self.query_id = query_id
        self.pair_index = 0

    def __call__(self, kind: str, name: str | None, remaining_ms: float) -> dict:
        role = "primary" if kind == "admission" else "shadow"
        candidate_first = bool(self.pair_index % 2) if kind == "pair" else False
        if kind == "pair":
            self.pair_index += 1
        return run_operation(self.query_id, role, kind, name, remaining_ms,
                             candidate_first, "mqch_" + uuid4().hex[:24])
