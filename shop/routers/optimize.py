"""Full-loop optimize demo — shadow DB only, display-only verdict."""

from __future__ import annotations

import os
import random
import uuid
from pathlib import Path
from statistics import median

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
DEMO_REPETITIONS = max(1, int(os.getenv("OPTIMIZE_REPETITIONS", "3")))
MIN_EFFECT_PCT = 5.0
NOISE_MAD_MULTIPLIER = 2.0
EXPECTED_REPETITIONS = 20


def _median_absolute_deviation(samples: list[float]) -> float:
    """Return the median absolute deviation for a non-empty sample."""
    center = median(samples)
    return median([abs(sample - center) for sample in samples])


def _native_reference(samples: list[float]) -> tuple[float, float]:
    """Return the median native latency and its MAD as a percentage."""
    if not samples or any(sample <= 0 for sample in samples):
        raise ValueError("native latency samples must all be positive")
    reference = median(samples)
    mad_pct = _median_absolute_deviation(samples) / reference * 100.0
    return reference, mad_pct


def _load_json_queries(rel_path: str, fixture_name: str) -> list[dict]:
    """Load a queries/sample.json file relative to the repo root."""
    path = Path(__file__).parent.parent.parent / rel_path
    try:
        import json

        raw = json.loads(path.read_text())
    except (OSError, ValueError):
        return []
    return [{"query_id": q["id"], "sql": q["sql"], "fixture": fixture_name} for q in raw]


# Research fixture query sets — each has a distinct dominant optimization dimension
RESEARCH_QUERIES = _load_json_queries(
    "benchmarks/join_crossover/queries/sample.json", "join_crossover (synthetic)"
) + _load_json_queries(
    "benchmarks/scan_selectivity/queries/sample.json", "scan_selectivity (synthetic)"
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
    native_hs = HINT_SETS["baseline:native"]
    native_cand = Candidate(
        candidate_id="shop-native",
        opportunity_id=base_opp.opportunity_id,
        hint_set=native_hs,
        description="baseline:native",
    )
    native_res = await shadow.validate(base_opp, native_cand)
    await checker.check(native_res)

    if native_res.status.value != "passed" or not native_res.is_correct:
        verdict = (
            f"ERROR — baseline execution failed on shadow DB "
            f"({native_res.status.value}: "
            f"{native_res.error_message or native_res.correctness_notes or 'incorrect baseline'}). "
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

    native_samples = [
        native_res.baseline_latency_ms,
        native_res.shadow_latency_ms,
    ]
    candidate_items = [(name, hs) for name, hs in HINT_SETS.items() if name != "baseline:native"]
    samples: dict[str, list[float]] = {name: [] for name, _ in candidate_items}
    latest: dict[str, dict] = {}
    rng = random.Random(42)
    for repetition in range(DEMO_REPETITIONS):
        ordered_items = list(candidate_items)
        rng.shuffle(ordered_items)
        for i, (name, hs) in enumerate(ordered_items):
            cand = Candidate(
                candidate_id=f"shop-{repetition}-{i}",
                opportunity_id=base_opp.opportunity_id,
                hint_set=hs,
                description=name,
            )
            res = await shadow.validate(base_opp, cand)
            await checker.check(res)
            if res.baseline_latency_ms > 0:
                native_samples.append(res.baseline_latency_ms)
            if res.shadow_latency_ms > 0:
                samples[name].append(res.shadow_latency_ms)
            latest[name] = {
                "name": name,
                "group": CANDIDATE_GROUPS.get(name, name.split(":")[0]),
                "cost_cmds": hs.to_set_commands(),
                "rows": res.shadow_rows,
                "correct": res.is_correct,
                "speedup": res.measured_speedup,
                "overhead": latest.get(name, {}).get("overhead", 0.0) + res.validation_overhead_ms,
                "status": res.status.value,
                "error": res.error_message or res.correctness_notes,
                "plan_hash": res.shadow_plan_hash,
                "is_same_plan": res.is_same_plan,
                "failed": latest.get(name, {}).get("failed", False)
                or res.status.value != "passed"
                or not res.is_correct,
            }

    native_lat, native_mad_pct = _native_reference(native_samples)
    native_entry = {
        "name": "baseline:native",
        "group": "baseline",
        "cost_cmds": [],
        "latency": native_lat,
        "rows": native_res.baseline_rows,
        "correct": native_res.is_correct,
        "speedup": 0.0,
        "delta_pct": 0.0,
        "overhead": native_res.validation_overhead_ms,
        "status": native_res.status.value,
        "error": native_res.error_message or native_res.correctness_notes,
        "plan_hash": native_res.baseline_plan_hash,
        "is_same_plan": False,
        "sample_count": len(native_samples),
        "mad_pct": native_mad_pct,
    }
    evaluated = [native_entry]
    for name, _ in candidate_items:
        entry = latest[name]
        latencies = samples[name]
        entry["sample_count"] = len(latencies)
        entry["latency"] = median(latencies) if latencies else 0.0
        entry["delta_pct"] = (
            ((native_lat - entry["latency"]) / native_lat) * 100.0
            if latencies and native_lat > 0 and not entry["failed"]
            else 0.0
        )
        saving_per_rep = max(native_lat - entry["latency"], 0.0)
        entry["net_benefit_ms"] = (
            saving_per_rep * EXPECTED_REPETITIONS - entry["overhead"]
            if not entry["failed"]
            else 0.0
        )
        entry["break_even_repetitions"] = (
            int(entry["overhead"] / saving_per_rep) + 1 if saving_per_rep > 0 else None
        )
        evaluated.append(entry)

    noise_threshold_pct = max(MIN_EFFECT_PCT, NOISE_MAD_MULTIPLIER * native_mad_pct)
    # 3. Filter real contenders: correctness, divergent plan, effect/noise margin
    native = native_entry
    contenders = [
        e
        for e in evaluated[1:]
        if e["correct"]
        and not e["is_same_plan"]
        and e["sample_count"] == DEMO_REPETITIONS
        and e["delta_pct"] > noise_threshold_pct
        and e["net_benefit_ms"] > 0
    ]
    unique_plan_count = len({e["plan_hash"] for e in evaluated[1:] if e["plan_hash"]})
    same_plan_count = sum(1 for e in evaluated[1:] if e["is_same_plan"])

    if contenders:
        best = max(contenders, key=lambda e: e["net_benefit_ms"])
        verdict = (
            f"DISPLAY CANDIDATE {best['name']}  "
            f"(−{best['delta_pct']:.1f}% median latency, "
            f"net {best['net_benefit_ms']:.1f} ms/{EXPECTED_REPETITIONS} reps, "
            f"break-even {best['break_even_repetitions']} reps; "
            f"{unique_plan_count} unique candidate plan(s), threshold {noise_threshold_pct:.1f}%)"
        )
    else:
        verdict = (
            "REJECT — no candidate exceeded the effect/noise threshold "
            f"({noise_threshold_pct:.1f}%) with positive net benefit; "
            f"{unique_plan_count} unique candidate plan(s)"
        )

    shop_metrics.optimize_runs_total.labels("candidate" if contenders else "reject").inc()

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
                "unique_plan_count": unique_plan_count,
                "native_sample_count": len(native_samples),
                "repetitions": DEMO_REPETITIONS,
                "noise_threshold_pct": noise_threshold_pct,
            },
        },
    )
