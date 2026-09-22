"""AdaptiveShop FastAPI application factory."""
from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from shop.routers import storefront

BASE = Path(__file__).parent


def create_app() -> FastAPI:
    app = FastAPI(title="AdaptiveShop")
    app.add_middleware(SessionMiddleware, secret_key=os.getenv("SHOP_SECRET", "dev-only-insecure-secret"))
    app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
    app.include_router(storefront.router)

    @app.get("/healthz")
    async def healthz():
        return {"status": "ok"}

    @app.get("/", response_class=HTMLResponse)
    async def home(request: Request):
        from fastapi.templating import Jinja2Templates

        templates = Jinja2Templates(directory=BASE / "templates")
        return templates.TemplateResponse(request, "home.html", {})

    return app
