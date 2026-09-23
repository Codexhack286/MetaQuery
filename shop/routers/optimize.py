"""Full-loop optimize demo — shadow DB only, display-only verdict."""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, Request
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

HINT_SETS = {
    "default (native)": HintSet(),
    "hash-only": HintSet(enable_hashjoin=True, enable_mergejoin=False, enable_nestloop=False),
    "merge-only": HintSet(enable_hashjoin=False, enable_mergejoin=True, enable_nestloop=False),
    "nested-only": HintSet(enable_hashjoin=False, enable_mergejoin=False, enable_nestloop=True),
}


@router.get("/optimize", response_class=HTMLResponse)
async def optimize_form(request: Request):
    return templates.TemplateResponse(
        request, "optimize.html", {"queries": QUERIES, "result": None}
    )


@router.post("/optimize/run", response_class=HTMLResponse)
async def optimize_run(request: Request, conn=Depends(get_conn)):  # noqa: B008
    form = await request.form()
    sql = next(q["sql"] for q in QUERIES if q["query_id"] == form["query_id"])
    settings: Settings = get_settings()
    base_opp = Opportunity(
        opportunity_id=str(uuid.uuid4()),
        query_pattern_id=f"shop:{form['query_id']}",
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
            }
        )
    native = evaluated[0]
    contenders = [e for e in evaluated[1:] if e["correct"] and e["latency"] < native["latency"]]
    verdict = (
        f"PROMOTE {max(contenders, key=lambda e: native['latency'] - e['latency'])['name']}"
        if contenders
        else "REJECT — no measured, correct improvement"
    )
    shop_metrics.optimize_runs_total.labels(
        "promote" if contenders else "reject"
    ).inc()
    return templates.TemplateResponse(
        request,
        "optimize.html",
        {
            "queries": QUERIES,
            "result": {
                "query_id": form["query_id"],
                "native": native,
                "evaluated": evaluated,
                "verdict": verdict,
            },
        },
    )
