"""Full-loop optimize demo — shadow DB only, display-only verdict."""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from adaptivedb.candidate_search.catalogue import CANDIDATE_GROUPS, HINT_SETS
from adaptivedb.candidate_search.models import Candidate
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

    # 1. Execute baseline (native) first — fail fast if shadow DB or fixture is unavailable
    native_hs = HINT_SETS.get("baseline:native", HINT_SETS.get("default (native)"))
    native_cand = Candidate(
        candidate_id="shop-native",
        opportunity_id=base_opp.opportunity_id,
        hint_set=native_hs,
        description="baseline:native",
    )
    native_res = await shadow.validate(base_opp, native_cand)
    await checker.check(native_res)

    if native_res.status.value != "passed":
        verdict = (
            f"ERROR — baseline execution failed on shadow DB "
            f"({native_res.status.value}: {native_res.error_message or 'unknown error'}). "
            "Ensure the required fixture is loaded into the shadow database: "
            "python benchmarks/join_crossover/setup.py --preset medium --seed 42 "
            "(or) python benchmarks/scan_selectivity/setup.py"
        )
        shop_metrics.optimize_runs_total.labels("error").inc()
        return templates.TemplateResponse(
            request,
            "optimize.html",
            {
                "queries": SHOP_QUERIES,
                "research_queries": RESEARCH_QUERIES,
                "result": {
                    "query_id": picked["query_id"],
                    "fixture": picked["fixture"],
                    "native": {"latency": 0.0, "overhead": native_res.validation_overhead_ms},
                    "evaluated": [],
                    "contenders": [],
                    "verdict": verdict,
                },
            },
        )

    # Record native baseline evaluation
    native_entry = {
        "name": "baseline:native",
        "group": "baseline",
        "cost_cmds": [],
        "latency": native_res.baseline_latency_ms or native_res.shadow_latency_ms,
        "rows": native_res.baseline_rows or native_res.shadow_rows,
        "correct": True,
        "speedup": 0.0,
        "delta_pct": 0.0,
        "overhead": native_res.validation_overhead_ms,
        "status": native_res.status.value,
        "error": None,
        "plan_hash": native_res.baseline_plan_hash or native_res.shadow_plan_hash,
        "is_same_plan": False,
    }
    evaluated = [native_entry]

    # 2. Evaluate candidate hint sets
    candidate_items = [
        (name, hs) for name, hs in HINT_SETS.items()
        if name not in ("baseline:native", "default (native)")
    ]

    for i, (name, hs) in enumerate(candidate_items):
        cand = Candidate(
            candidate_id=f"shop-{i}",
            opportunity_id=base_opp.opportunity_id,
            hint_set=hs,
            description=name,
        )
        res = await shadow.validate(base_opp, cand)
        await checker.check(res)

        cand_latency = res.shadow_latency_ms
        native_lat = native_entry["latency"]
        if native_lat > 0:
            delta_pct = ((native_lat - cand_latency) / native_lat) * 100.0
        else:
            delta_pct = 0.0

        evaluated.append(
            {
                "name": name,
                "group": CANDIDATE_GROUPS.get(name, name.split(":")[0]),
                "cost_cmds": hs.to_set_commands(),
                "latency": cand_latency,
                "rows": res.shadow_rows,
                "correct": res.is_correct,
                "speedup": res.measured_speedup,
                "delta_pct": delta_pct,
                "overhead": res.validation_overhead_ms,
                "status": res.status.value,
                "error": res.error_message,
                "plan_hash": res.shadow_plan_hash,
                "is_same_plan": res.is_same_plan,
            }
        )

    # 3. Filter real contenders: must be correct, have a DIFFERENT plan, and be strictly faster
    native = native_entry
    contenders = [
        e for e in evaluated[1:]
        if e["correct"]
        and not e["is_same_plan"]
        and e["latency"] < native["latency"]
    ]
    same_plan_count = sum(1 for e in evaluated[1:] if e["is_same_plan"])

    if contenders:
        best = max(contenders, key=lambda e: native["latency"] - e["latency"])
        saving_pct = ((native["latency"] - best["latency"]) / native["latency"]) * 100.0 if native["latency"] > 0 else 0.0
        same_plan_note = f"; {same_plan_count} produce identical plans" if same_plan_count else ""
        verdict = (
            f"PROMOTE {best['name']}  "
            f"(−{saving_pct:.1f}% latency vs native, "
            f"{len(contenders)} distinct plan(s) outperform native{same_plan_note})"
        )
    else:
        same_plan_note = f" ({same_plan_count} hint sets generated identical plans)" if same_plan_count else ""
        verdict = f"REJECT — no distinct plan outperformed native PostgreSQL{same_plan_note}"

    shop_metrics.optimize_runs_total.labels(
        "promote" if contenders else "reject"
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
                "native": native,
                "evaluated": evaluated,
                "contenders": contenders,
                "verdict": verdict,
                "same_plan_count": same_plan_count,
            },
        },
    )

