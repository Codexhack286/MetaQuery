from pathlib import Path

import psycopg
from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from shop.db import get_conn

router = APIRouter()
templates = Jinja2Templates(directory=Path(__file__).parent.parent / "templates")


@router.get("/customers", response_class=HTMLResponse)
async def list_customers(request: Request, conn=Depends(get_conn)):  # noqa: B008
    rows = await (
        await conn.execute(
            "SELECT customer_id, email, name FROM customers ORDER BY customer_id LIMIT 100"
        )
    ).fetchall()
    return templates.TemplateResponse(request, "customers.html", {"rows": rows, "error": None})


@router.get("/customers/new", response_class=HTMLResponse)
async def new_customer_form(request: Request):
    return templates.TemplateResponse(request, "customer_form.html", {"error": None})


@router.post("/customers", response_class=HTMLResponse)
async def create_customer(request: Request, conn=Depends(get_conn)):  # noqa: B008
    form = await request.form()
    try:
        await conn.execute(
            "INSERT INTO customers (email, name) VALUES (%s, %s)", (form["email"], form["name"])
        )
        await conn.commit()
    except psycopg.errors.UniqueViolation:
        await conn.rollback()
        rows = await (
            await conn.execute(
                "SELECT customer_id, email, name FROM customers ORDER BY customer_id LIMIT 100"
            )
        ).fetchall()
        return templates.TemplateResponse(
            request,
            "customers.html",
            {"rows": rows, "error": "Email already registered"},
            status_code=400,
        )
    return await list_customers(request, conn)
