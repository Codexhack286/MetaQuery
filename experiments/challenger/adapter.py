"""Read-only planning for the fixed crossover fixtures, not arbitrary SQL."""
from adaptivedb.candidate_search.models import HintSet
from adaptivedb.validator.shadow_executor import ShadowExecutor

FIXTURES = {
    "join_selective": (
        "SELECT count(*), sum(o.amount) FROM crossover_customers c JOIN "
        "crossover_orders o ON o.customer_id = c.customer_id "
        "WHERE c.segment = 'TARGET';"
    ),
    "join_broad": (
        "SELECT count(*), sum(o.amount) FROM crossover_customers c JOIN "
        "crossover_orders o ON o.customer_id = c.customer_id "
        "WHERE c.segment IN ('TARGET', 'GENERAL');"
    ),
}


def explain_fixture(conn, query_id: str, hints: HintSet | None, timeout_ms: int) -> dict:
    """Get a plan without executing the query; timeout is a server-side bound.

    Caller must additionally enforce a client deadline and clean up backend
    activity. Read-only transactions do not sandbox arbitrary external effects;
    only the fixed built-in SELECT fixtures are accepted here.
    """
    if query_id not in FIXTURES:
        raise ValueError("unknown trusted fixture")
    if isinstance(timeout_ms, bool) or not isinstance(timeout_ms, int) or timeout_ms < 1:
        raise ValueError("timeout must be a positive integer")
    with conn.transaction(force_rollback=True):
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        conn.execute("SELECT set_config('statement_timeout', %s, true)", (str(timeout_ms),))
        for command in hints.to_local_set_commands() if hints else ():
            conn.execute(command)
        root = conn.execute(f"EXPLAIN (FORMAT JSON) {FIXTURES[query_id]}").fetchone()[0][0]["Plan"]
        return {"cost": float(root["Total Cost"]), "plan": root,
                "plan_hash": ShadowExecutor._compute_plan_hash(root)}
