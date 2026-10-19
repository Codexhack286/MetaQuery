"""Full-loop optimize demo — shadow DB only, display-only verdict."""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from adaptivedb.candidate_search.models import Candidate, HintSet
from adaptivedb.config import Settings, get_settings
from adaptivedb.opportunity.models import Opportunity
from adaptivedb.validator.correctness_checker import CorrectnessChecker
from adaptivedb.validator.shadow_executor import ShadowExecutor
from shop import metrics as shop_metrics
from shop.db import get_conn
from shop.routers.analytics import QUERIES

router = APIRouter()
templates = Jinja2Templates(directory=Path(__file__).parent.parent / "templates")

SHOP_QUERIES = [{**q, "fixture": "adaptiveshop"} for q in QUERIES]


def _load_json_queries(rel_path: str, fixture_name: str) -> list[dict]:
    """Load a queries/sample.json file relative to the repo root."""
    path = Path(__file__).parent.parent.parent / rel_path
    try:
        import json
        raw = json.loads(path.read_text())
    except (OSError, ValueError):
        return []
    return [
        {"query_id": q["id"], "sql": q["sql"], "fixture": fixture_name}
        for q in raw
    ]


# Research fixture query sets — each has a distinct dominant optimization dimension
RESEARCH_QUERIES = (
    _load_json_queries("benchmarks/join_crossover/queries/sample.json",
                       "join_crossover (synthetic)")
    + _load_json_queries("benchmarks/scan_selectivity/queries/sample.json",
                         "scan_selectivity (synthetic)")
)

ALL_QUERIES = SHOP_QUERIES + RESEARCH_QUERIES

# ── Hint-set catalogue ─────────────────────────────────────────────────────
# Organised in groups matching the 8 optimization dimensions in HintSearcher
# so the /optimize page can demonstrate PROMOTE across all of them.
HINT_SETS: dict[str, HintSet] = {
    # Group 1 — Join strategy
    "default (native)":         HintSet(),
    "join:hash-only":           HintSet(enable_hashjoin=True,  enable_mergejoin=False, enable_nestloop=False),
    "join:merge-only":          HintSet(enable_hashjoin=False, enable_mergejoin=True,  enable_nestloop=False),
    "join:nestloop-only":       HintSet(enable_hashjoin=False, enable_mergejoin=False, enable_nestloop=True),
    # Group 2 — Scan strategy
    "scan:index-only":          HintSet(enable_seqscan=False, enable_indexscan=True,  enable_bitmapscan=False),
    "scan:seq-only":            HintSet(enable_seqscan=True,  enable_indexscan=False, enable_bitmapscan=False),
    "scan:bitmap-only":         HintSet(enable_seqscan=False, enable_indexscan=False, enable_bitmapscan=True),
    "scan:index-only-scan":     HintSet(enable_seqscan=False, enable_indexonlyscan=True, enable_bitmapscan=False),
    # Group 3 — Aggregation
    "agg:hash":                 HintSet(enable_hashagg=True,  enable_sort=False),
    "agg:sort-group":           HintSet(enable_hashagg=False, enable_sort=True),
    # Group 4 — Memory
    "mem:work-mem-64MB":        HintSet(work_mem_kb=65_536),
    "mem:work-mem-256MB":       HintSet(work_mem_kb=262_144),
    "mem:work-mem-512MB-hashagg": HintSet(work_mem_kb=524_288, enable_hashagg=True, enable_sort=False),
    # Group 5 — Parallelism
    "parallel:workers-4":       HintSet(max_parallel_workers_per_gather=4,  parallel_tuple_cost=0.1,  parallel_setup_cost=100.0),
    "parallel:workers-8":       HintSet(max_parallel_workers_per_gather=8,  parallel_tuple_cost=0.05, parallel_setup_cost=100.0),
    "parallel:disabled":        HintSet(max_parallel_workers_per_gather=0),
    # Group 6 — Cost model
    "cost:ssd-random-page":     HintSet(random_page_cost=1.1, seq_page_cost=1.0),
    "cost:hdd-random-page":     HintSet(random_page_cost=4.0, seq_page_cost=1.0),
    "cost:large-cache":         HintSet(effective_cache_size_kb=8_388_608),
    "cost:low-cpu-tuple":       HintSet(cpu_tuple_cost=0.005, cpu_index_tuple_cost=0.002),
    # Group 7 — Compound combos
    "compound:ssd-olap":        HintSet(random_page_cost=1.1, work_mem_kb=131_072, enable_hashjoin=True, enable_nestloop=False),
    "compound:parallel-analytics": HintSet(max_parallel_workers_per_gather=4, effective_cache_size_kb=4_194_304, enable_hashagg=True),
    "compound:oltp-index":      HintSet(enable_seqscan=False, enable_indexscan=True, random_page_cost=1.1, max_parallel_workers_per_gather=0),
    "compound:materialise":     HintSet(enable_material=True, work_mem_kb=65_536),
}


@router.get("/optimize", response_class=HTMLResponse)
async def optimize_form(request: Request):
    return templates.TemplateResponse(
        request,
        "optimize.html",
        {"queries": SHOP_QUERIES, "research_queries": RESEARCH_QUERIES, "result": None},
    )


@router.post("/optimize/run", response_class=HTMLResponse)
async def optimize_run(request: Request, conn=Depends(get_conn)):  # noqa: B008
    form = await request.form()
    try:
        picked = next(q for q in ALL_QUERIES if q["query_id"] == form["query_id"])
    except StopIteration:
        raise HTTPException(404, "Unknown query") from None
    sql = picked["sql"]
    settings: Settings = get_settings()
    base_opp = Opportunity(
        opportunity_id=str(uuid.uuid4()),
        query_pattern_id=f"{picked['fixture']}:{picked['query_id']}",
        normalized_query=sql,
        avg_latency_ms=0.0,
        frequency_per_min=0.0,
    )
    shadow, checker = ShadowExecutor(settings), CorrectnessChecker(settings)
    evaluated = []
    for i, (name, hs) in enumerate(HINT_SETS.items()):
        cand = Candidate(
            candidate_id=f"shop-{i}",
            opportunity_id=base_opp.opportunity_id,
            hint_set=hs,
        )
        res = await shadow.validate(base_opp, cand)
        await checker.check(res)
        evaluated.append(
            {
                "name": name,
                "group": name.split(":")[0],       # e.g. "join", "scan", "agg", …
                "cost_cmds": hs.to_set_commands(),
                "latency": res.shadow_latency_ms,
                "rows": res.shadow_rows,
                "correct": res.is_correct,
                "speedup": res.measured_speedup,
                "overhead": res.validation_overhead_ms,
                "status": res.status.value,
                "error": res.error_message,
            }
        )

    failed = [e for e in evaluated if e["status"] not in ("passed",)]
    if failed and not any(e["correct"] for e in evaluated):
        verdict = (
            "ERROR — shadow validation did not complete "
            f"({failed[0]['status']}: {failed[0]['error']}). "
            "If the query targets a research fixture, load it first: "
            "python benchmarks/join_crossover/setup.py --preset medium --seed 42"
            "  (or)  python benchmarks/scan_selectivity/setup.py"
        )
        contenders: list = []
    else:
        native = evaluated[0]   # "default (native)" is always index 0
        # All candidates that are correct AND faster than native
        contenders = [
            e for e in evaluated[1:] if e["correct"] and e["latency"] < native["latency"]
        ]
        if contenders:
            best = max(contenders, key=lambda e: native["latency"] - e["latency"])
            saving_pct = (native["latency"] - best["latency"]) / max(native["latency"], 1) * 100
            verdict = (
                f"PROMOTE {best['name']}  "
                f"(−{saving_pct:.1f}% latency vs native, "
                f"{len(contenders)} technique(s) outperform native)"
            )
        else:
            verdict = "REJECT — no measured, correct improvement over native optimizer"

    shop_metrics.optimize_runs_total.labels(
        "promote" if contenders else "reject" if not failed else "error"
    ).inc()
    return templates.TemplateResponse(
        request,
        "optimize.html",
        {
            "queries": SHOP_QUERIES,
            "research_queries": RESEARCH_QUERIES,
            "result": {
                "query_id": picked["query_id"],
                "fixture": picked["fixture"],
                "native": evaluated[0],
                "evaluated": evaluated,
                "contenders": contenders,
                "verdict": verdict,
            },
        },
    )
