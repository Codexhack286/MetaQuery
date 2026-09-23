from pathlib import Path

import psycopg
from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from shop.db import get_conn

router = APIRouter()
templates = Jinja2Templates(directory=Path(__file__).parent.parent / "templates")


@router.get("/admin/products", response_class=HTMLResponse)
async def list_products_admin(request: Request, conn=Depends(get_conn)):  # noqa: B008
    rows = await (
        await conn.execute(
            "SELECT p.product_id, p.metadata->>'name' AS name, p.price, c.name AS category, "
            "s.name AS supplier FROM products p "
            "JOIN categories c ON c.category_id = p.category_id "
            "JOIN suppliers s ON s.supplier_id = p.supplier_id "
            "ORDER BY p.product_id LIMIT 100"
        )
    ).fetchall()
    cats = await (
        await conn.execute("SELECT category_id, name FROM categories ORDER BY name")
    ).fetchall()
    sups = await (
        await conn.execute("SELECT supplier_id, name FROM suppliers ORDER BY name")
    ).fetchall()
    return templates.TemplateResponse(
        request, "products_admin.html", {"rows": rows, "cats": cats, "sups": sups, "error": None}
    )


@router.post("/admin/products", response_class=HTMLResponse)
async def create_product(request: Request, conn=Depends(get_conn)):  # noqa: B008
    form = await request.form()
    try:
        price = float(form["price"])
    except (KeyError, ValueError, TypeError):
        return await _render_error(request, conn, "Invalid price", 400)
    try:
        await conn.execute(
            "INSERT INTO products (category_id, supplier_id, price, metadata) VALUES (%s, %s, %s, "
            "jsonb_build_object('name', %s, 'sku', %s))",
            (int(form["category_id"]), int(form["supplier_id"]), price, form["name"], form["sku"]),
        )
        await conn.commit()
    except psycopg.errors.ForeignKeyViolation:
        await conn.rollback()
        return await _render_error(request, conn, "Unknown category or supplier", 400)
    except (psycopg.Error, ValueError, KeyError):
        await conn.rollback()
        return await _render_error(request, conn, "Could not create product", 400)
    return await list_products_admin(request, conn)


async def _render_error(request, conn, message, status):
    rows = await (
        await conn.execute(
            "SELECT p.product_id, p.metadata->>'name' AS name, p.price, c.name AS category, "
            "s.name AS supplier FROM products p "
            "JOIN categories c ON c.category_id = p.category_id "
            "JOIN suppliers s ON s.supplier_id = p.supplier_id "
            "ORDER BY p.product_id LIMIT 100"
        )
    ).fetchall()
    cats = await (
        await conn.execute("SELECT category_id, name FROM categories ORDER BY name")
    ).fetchall()
    sups = await (
        await conn.execute("SELECT supplier_id, name FROM suppliers ORDER BY name")
    ).fetchall()
    return templates.TemplateResponse(
        request,
        "products_admin.html",
        {"rows": rows, "cats": cats, "sups": sups, "error": message},
        status_code=status,
    )
