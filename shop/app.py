"""AdaptiveShop FastAPI application factory."""

from __future__ import annotations

import asyncio as _asyncio
import sys as _sys

if _sys.platform == "win32" and hasattr(_asyncio, "WindowsSelectorEventLoopPolicy"):
    _asyncio.set_event_loop_policy(_asyncio.WindowsSelectorEventLoopPolicy())

import os
from contextlib import asynccontextmanager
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

        return Jinja2Templates(directory=BASE / "templates").TemplateResponse(
            request, "architecture.html", {}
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

        return Jinja2Templates(directory=BASE / "templates").TemplateResponse(
            request, "research.html", {}
        )

    @app.get("/research/paper")
    async def research_paper():
        return FileResponse(
            BASE.parent / "docs" / "job-proof-of-concept-paper.md",
            media_type="text/plain; charset=utf-8",
        )

    return app
