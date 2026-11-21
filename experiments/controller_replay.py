"""Replay trusted query fixtures through the production controller.

Does not load or modify fixture data. Native and adaptive phases run on primary;
candidate validation runs on shadow. No promotion is manufactured.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from statistics import median

from adaptivedb.config import get_settings
from adaptivedb.opportunity.models import Opportunity
from adaptivedb.orchestrator import Orchestrator


async def replay(query_file: Path, repetitions: int, output: Path) -> None:
    controller = Orchestrator(get_settings())
    results = []
    for fixture in json.loads(query_file.read_text(encoding="utf-8")):
        sql = fixture["sql"]
        parameters = fixture.get("parameters")
        pattern = controller.register_query(sql)
        runtime = controller.promotion_controller
        runtime.invalidate_all("new replay fixture")
        samples = []
        for _ in range(repetitions):
            _, _, observation = await runtime.execute_rows(sql, pattern, parameters)
            samples.append(observation)
        opportunity = Opportunity(
            opportunity_id=f"replay:{fixture['query_id']}", query_pattern_id=pattern,
            normalized_query=sql, parameters=parameters,
            avg_latency_ms=median(sample["latency_ms"] for sample in samples),
            frequency_per_min=60.0, estimated_optimization_cost_ms=100.0)
        # Explicit replay submission exercises screening/validation/promotion;
        # it does not claim to reproduce pg_stat_statements opportunity gating.
        await controller._process_opportunity(opportunity)
        adaptive = []
        for _ in range(repetitions):
            _, _, observation = await runtime.execute_rows(sql, pattern, parameters)
            adaptive.append(observation)
        results.append({"query_id": fixture["query_id"], "native": samples,
                        "adaptive": adaptive,
                        "decision": controller.last_decision,
                        "policies": [p.model_dump(mode="json") for p in runtime.active_policies]})
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(results, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queries", type=Path,
                        default=Path("benchmarks/adaptiveshop/queries/analytics.json"))
    parser.add_argument("--repetitions", type=int, default=20)
    parser.add_argument("--output", type=Path,
                        default=Path("experiments/results/controller-replay/results.json"))
    args = parser.parse_args()
    if args.repetitions < 1:
        parser.error("--repetitions must be positive")
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(replay(args.queries, args.repetitions, args.output))


if __name__ == "__main__":
    main()
