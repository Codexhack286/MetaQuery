"""Dynamic workload generator for drift injection experiments."""
from __future__ import annotations

import argparse
import json
import random
import time
from datetime import datetime
from pathlib import Path


def generate_tpch_like_queries(n: int, seed: int = 42) -> list[dict]:
    """
    Generate n synthetic TPC-H-like query stubs for workload simulation.
    In Phase 1 these are simplified; replace with real TPC-H queries for publication.
    """
    random.seed(seed)
    templates = [
        "SELECT l_returnflag, l_linestatus, SUM(l_quantity) AS sum_qty FROM lineitem WHERE l_shipdate <= DATE '1998-12-01' - INTERVAL '{days}' DAY GROUP BY l_returnflag, l_linestatus ORDER BY l_returnflag, l_linestatus",
        "SELECT o_orderpriority, COUNT(*) AS order_count FROM orders WHERE o_orderdate >= DATE '1993-07-01' AND o_orderdate < DATE '1993-10-01' GROUP BY o_orderpriority ORDER BY o_orderpriority",
        "SELECT n_name, SUM(l_extendedprice * (1 - l_discount)) AS revenue FROM customer JOIN orders ON c_custkey = o_custkey JOIN lineitem ON l_orderkey = o_orderkey JOIN supplier ON l_suppkey = s_suppkey JOIN nation ON s_nationkey = n_nationkey JOIN region ON n_regionkey = r_regionkey WHERE r_name = 'ASIA' GROUP BY n_name ORDER BY revenue DESC",
    ]
    queries = []
    for i in range(n):
        tpl = random.choice(templates)
        days = random.randint(60, 120)
        sql = tpl.format(days=days)
        queries.append({"id": f"q{i:04d}", "sql": sql, "template_idx": templates.index(tpl)})
    return queries


def inject_drift(queries: list[dict], after: int, drift_type: str = "latency") -> list[dict]:
    """
    Inject a workload drift after `after` queries.
    Marks queries after drift point with a drift flag.
    """
    for i, q in enumerate(queries):
        q["phase"] = "pre_drift" if i < after else "post_drift"
        q["drift_type"] = drift_type if i >= after else None
    return queries


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate dynamic workload traces")
    parser.add_argument("--n", type=int, default=100)
    parser.add_argument("--drift-after", type=int, default=50)
    parser.add_argument("--output", type=Path, default=Path("benchmarks/dynamic/workload.json"))
    args = parser.parse_args()

    queries = generate_tpch_like_queries(args.n)
    queries = inject_drift(queries, args.drift_after)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(queries, indent=2))
    print(f"Generated {len(queries)} queries with drift at query {args.drift_after}. Saved to {args.output}")
