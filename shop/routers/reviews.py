from pathlib import Path

import psycopg
from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from shop.db import get_conn

router = APIRouter()
templates = Jinja2Templates(directory=Path(__file__).parent.parent / "templates")


@router.get("/reviews", response_class=HTMLResponse)
async def list_reviews(request: Request, conn=Depends(get_conn)):  # noqa: B008
    rows = await (
        await conn.execute(
            "SELECT r.review_id, r.customer_id, r.product_id, r.rating FROM reviews r "
            "ORDER BY r.review_id DESC LIMIT 100"
        )
    ).fetchall()
    return templates.TemplateResponse(request, "reviews.html", {"rows": rows, "error": None})


@router.post("/reviews", response_class=HTMLResponse)
async def create_review(request: Request, conn=Depends(get_conn)):  # noqa: B008
    form = await request.form()

    async def _render_error(message, status):
        rows = await (
            await conn.execute(
                "SELECT r.review_id, r.customer_id, r.product_id, r.rating FROM reviews r "
                "ORDER BY r.review_id DESC LIMIT 100"
            )
        ).fetchall()
        return templates.TemplateResponse(
            request, "reviews.html", {"rows": rows, "error": message}, status_code=status
        )

    try:
        rating = int(form["rating"])
    except (KeyError, ValueError, TypeError):
        return await _render_error("Rating must be between 1 and 5", 400)
    if not 1 <= rating <= 5:
        return await _render_error("Rating must be between 1 and 5", 400)
    try:
        await conn.execute(
            "INSERT INTO reviews (customer_id, product_id, rating) VALUES (%s, %s, %s)",
            (int(form["customer_id"]), int(form["product_id"]), rating),
        )
        await conn.commit()
    except psycopg.errors.CheckViolation:
        await conn.rollback()
        return await _render_error("Rating must be between 1 and 5", 400)
    except (psycopg.Error, ValueError, KeyError):
        await conn.rollback()
        return await _render_error("Could not create review", 400)
    return await list_reviews(request, conn)
