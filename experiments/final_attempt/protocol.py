"""Fixed protocol constants for the final exploratory attempt."""
import hashlib
import random
from pathlib import Path

from experiments.challenger.adapter import FIXTURES

QUERIES = {
    **FIXTURES,
    "join_range": (
        "SELECT count(*), sum(o.amount) FROM crossover_customers c JOIN "
        "crossover_orders o ON o.customer_id = c.customer_id "
        "WHERE c.segment = 'TARGET' AND c.customer_id <= 50000;"
    ),
}
HORIZONS = (20, 100)
SEEDS = (52, 53, 54)
OPPORTUNITY_MS = 5000
STATEMENT_MS = 3000
EVALUATION_MS = 120000
SMOKE_MS = 30000


def schedule(seed: int) -> list[tuple[str, int]]:
    """Shuffle each query/horizon identity once, without adaptive ordering."""
    if seed not in SEEDS:
        raise ValueError("seed is outside the registered protocol")
    order = [(query, horizon) for query in QUERIES for horizon in HORIZONS]
    random.Random(seed).shuffle(order)
    return order


def source_hashes(paths=None) -> dict[str, str]:
    if paths is None:
        paths = [
            *Path("experiments/final_attempt").glob("*.py"),
            *Path("experiments/challenger").glob("*.py"),
            Path("experiments/validation_budget/measurement.py"),
            Path("experiments/validation_budget/models.py"),
            Path("adaptivedb/candidate_search/catalogue.py"),
            Path("adaptivedb/candidate_search/models.py"),
            Path("adaptivedb/config.py"),
            Path("adaptivedb/validator/shadow_executor.py"),
        ]
    return {str(p).replace("\\", "/"): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(map(Path, paths))}
