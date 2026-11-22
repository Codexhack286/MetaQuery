"""AdaptiveShop FastAPI application factory."""

from __future__ import annotations

import asyncio as _asyncio
import sys as _sys

if _sys.platform == "win32" and hasattr(_asyncio, "WindowsSelectorEventLoopPolicy"):
    _asyncio.set_event_loop_policy(_asyncio.WindowsSelectorEventLoopPolicy())

import importlib.util
import os
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.sessions import SessionMiddleware

from shop import metrics as shop_metrics
from shop.routers import (
    analytics,
    customers,
    inventory,
    metrics,
    optimize,
    orders,
    products,
    reviews,
    storefront,
)

BASE = Path(__file__).parent


def _load_evidence_json(relative_path: str) -> dict | None:
    path = BASE.parent / relative_path
    if not path.exists():
        return None
    try:
        import json

        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


@lru_cache
def _workspace_renderer(module_name: str, function_name: str):
    spec = importlib.util.spec_from_file_location(module_name, BASE.parent / f"{module_name}.py")
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load {module_name}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return getattr(module, function_name)


class MetricsMiddleware(BaseHTTPMiddleware):
    """Count every request for GET /metrics."""

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        route = request.scope.get("route")
        template = getattr(route, "path", request.url.path) if route else request.url.path
        shop_metrics.http_requests_total.labels(
            request.method, template, response.status_code
        ).inc()
        return response


@asynccontextmanager
async def lifespan(app: FastAPI):
    from shop.db import close_pool, open_pool

    await open_pool(app)
    task = None
    if os.getenv("SHOP_ADAPTIVE", "0") == "1":
        from adaptivedb.config import get_settings
        from adaptivedb.orchestrator import Orchestrator
        app.state.optimizer = Orchestrator(get_settings())
        for query in analytics.QUERIES:
            app.state.optimizer.register_query(query["sql"])
        task = _asyncio.create_task(app.state.optimizer.run())
    try:
        yield
    finally:
        if task is not None:
            await app.state.optimizer.stop()
            task.cancel()
            try:
                await task
            except _asyncio.CancelledError:
                pass
        await close_pool(app)


def create_app() -> FastAPI:
    app = FastAPI(title="AdaptiveShop", lifespan=lifespan)
    app.add_middleware(
        SessionMiddleware, secret_key=os.getenv("SHOP_SECRET", "dev-only-insecure-secret")
    )
    app.add_middleware(MetricsMiddleware)
    app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
    app.include_router(storefront.router)
    app.include_router(orders.router)
    app.include_router(customers.router)
    app.include_router(products.router)
    app.include_router(inventory.router)
    app.include_router(reviews.router)
    app.include_router(analytics.router)
    app.include_router(optimize.router)
    app.include_router(metrics.router)

    @app.get("/healthz")
    async def healthz():
        return {"status": "ok"}

    @app.get("/", response_class=HTMLResponse)
    async def home(request: Request):
        from fastapi.templating import Jinja2Templates

        templates = Jinja2Templates(directory=BASE / "templates")
        return templates.TemplateResponse(request, "dashboard.html", {})

    @app.get("/shop", response_class=HTMLResponse)
    async def shop_home(request: Request):
        from fastapi.templating import Jinja2Templates

        templates = Jinja2Templates(directory=BASE / "templates")
        return templates.TemplateResponse(request, "home.html", {})

    @app.get("/architecture", response_class=HTMLResponse)
    async def architecture(request: Request):
        from fastapi.templating import Jinja2Templates

        render_architecture = _workspace_renderer(
            "diagram_architecture", "render"
        )

        return Jinja2Templates(directory=BASE / "templates").TemplateResponse(
            request,
            "architecture.html",
            {"architecture_diagram": render_architecture()},
        )

    @app.get("/schema", response_class=HTMLResponse)
    async def schema(request: Request):
        from fastapi.templating import Jinja2Templates

        return Jinja2Templates(directory=BASE / "templates").TemplateResponse(
            request, "schema.html", {}
        )

    @app.get("/research", response_class=HTMLResponse)
    async def research(request: Request):
        from fastapi.templating import Jinja2Templates

        from experiments.final_attempt.protocol import HORIZONS, QUERIES, SEEDS

        render_coverage = _workspace_renderer("diagram_coverage", "render")
        render_results = _workspace_renderer("diagram_results", "render")

        evidence_root = os.getenv("FINAL_ATTEMPT_ROOT")
        root = Path(evidence_root) if evidence_root else None
        job_native = _load_evidence_json(
            "experiments/results/job-official/native-pilot-2026-11-22-r1/"
            "diagnostic-summary.json"
        ) or _load_evidence_json(
            "experiments/results/job-official/native-pilot-2026-11-21/"
            "diagnostic-summary.json"
        )
        job_bounded = _load_evidence_json(
            "experiments/results/job-official/bounded-2026-11-22-r1-analysis/"
            "summary.json"
        ) or _load_evidence_json(
            "experiments/results/job-official/bounded-2026-11-21-r2-analysis/"
            "summary.json"
        )
        join_matrix = _load_evidence_json(
            "experiments/results/join-crossover-matrix/summary.json"
        )
        job_complex_native = _load_evidence_json(
            "experiments/results/job-complex/native-pilot-2026-11-22-r2.json"
        )
        job_complex_candidates = _load_evidence_json(
            "experiments/results/job-complex/candidate-sweep-2026-11-22-r2.json"
        )
        job_complex_full = _load_evidence_json(
            "experiments/results/job-complex/"
            "candidate-sweep-2026-11-22-r3-analysis.json"
        )
        tpcds_heldout = _load_evidence_json(
            "experiments/results/tpcds/"
            "heldout-q95-hash-2026-11-22-r1.json"
        )
        evidence_report = None
        if root is not None:
            try:
                from experiments.final_attempt.analyze import summarize

                evidence_report = summarize(root)
            except Exception:
                evidence_report = {
                    "status": "invalid",
                    "censored": [{"reason": "evidence_failed_verification"}],
                    "results": [],
                    "claim": {"cost_complete_improvement": False},
                }
        benchmark_dashboard = {
            "comparisons": [
                {
                    "name": "TPC-DS 95",
                    "type": "Held-out candidate",
                    "status": "potential promotion",
                    "saving_ms": (
                        tpcds_heldout["median_saving_ms"]
                        if tpcds_heldout else None
                    ),
                    "detail": "5/5 correct + divergent pairs",
                },
                {
                    "name": "JOB-Complex 22",
                    "type": "Candidate sweep",
                    "status": "candidate only",
                    "saving_ms": 19122.372049998376,
                    "detail": "Single strongest arm/query observation",
                },
                {
                    "name": "JOB-Complex sweep",
                    "type": "Complete candidate sweep",
                    "status": "candidate only",
                    "saving_ms": None,
                    "detail": "64 positive correct arm/query pairs across 14 queries",
                },
                {
                    "name": "Official JOB",
                    "type": "Frozen full replay",
                    "status": "negative",
                    "saving_ms": None,
                    "detail": "0 promotions; 4,676.031 s paid action cost",
                },
                {
                    "name": "TPC-H compatible",
                    "type": "Synthetic negative control",
                    "status": "negative",
                    "saving_ms": 2553.2,
                    "detail": "0 divergent-correct wins",
                },
                {
                    "name": "A+B replay",
                    "type": "Full-cost replay",
                    "status": "negative",
                    "saving_ms": None,
                    "detail": "0 accepted configurations; native won all horizons",
                },
            ],
            "max_saving_ms": 19122.372049998376,
        }
        return Jinja2Templates(directory=BASE / "templates").TemplateResponse(
            request,
            "research.html",
            {
                "coverage_diagram": render_coverage(root),
                "results_diagram": render_results(root),
                "registered_identity_count": len(QUERIES) * len(HORIZONS),
                "registered_block_count": len(SEEDS),
                "registered_horizons": list(HORIZONS),
                "registered_queries": list(QUERIES),
                "evidence_report": evidence_report,
                "job_native": job_native,
                "job_bounded": job_bounded,
                "join_matrix": join_matrix,
                "job_complex_native": job_complex_native,
                "job_complex_candidates": job_complex_candidates,
                "job_complex_full": job_complex_full,
                "tpcds_heldout": tpcds_heldout,
                "benchmark_dashboard": benchmark_dashboard,
            },
        )

    @app.get("/research/paper")
    async def research_paper():
        return FileResponse(
            BASE.parent / "docs" / "job-proof-of-concept-paper.md",
            media_type="text/plain; charset=utf-8",
        )

    return app
