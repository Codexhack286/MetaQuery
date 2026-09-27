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


def _load_research_queries() -> list[dict]:
    path = (
        Path(__file__).parent.parent.parent
        / "benchmarks"
        / "join_crossover"
        / "queries"
        / "sample.json"
    )
    try:
        import json

        raw = json.loads(path.read_text())
    except (OSError, ValueError):
        return []
    return [
        {"query_id": q["id"], "sql": q["sql"], "fixture": "join_crossover (synthetic)"}
        for q in raw
    ]


RESEARCH_QUERIES = _load_research_queries()
ALL_QUERIES = SHOP_QUERIES + RESEARCH_QUERIES

HINT_SETS = {
    "default (native)": HintSet(),
    "hash-only": HintSet(enable_hashjoin=True, enable_mergejoin=False, enable_nestloop=False),
    "merge-only": HintSet(enable_hashjoin=False, enable_mergejoin=True, enable_nestloop=False),
    "nested-only": HintSet(enable_hashjoin=False, enable_mergejoin=False, enable_nestloop=True),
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
            "If the query targets the research fixture, load it first: "
            "python benchmarks/join_crossover/setup.py --preset medium --seed 42"
        )
        contenders: list = []
    else:
        native = evaluated[0]
        contenders = [
            e for e in evaluated[1:] if e["correct"] and e["latency"] < native["latency"]
        ]
        verdict = (
            f"PROMOTE {max(contenders, key=lambda e: native['latency'] - e['latency'])['name']}"
            if contenders
            else "REJECT — no measured, correct improvement"
        )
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
                "native": evaluated[0],
                "evaluated": evaluated,
                "verdict": verdict,
            },
        },
    )
