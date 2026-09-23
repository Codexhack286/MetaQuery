from pathlib import Path

import psycopg
from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from shop.db import get_conn

router = APIRouter()
templates = Jinja2Templates(directory=Path(__file__).parent.parent / "templates")


@router.get("/inventory", response_class=HTMLResponse)
async def list_inventory(request: Request, conn=Depends(get_conn)):  # noqa: B008
    rows = await (
        await conn.execute(
            "SELECT i.warehouse_id, w.location, i.product_id, p.metadata->>'name' AS name, "
            "i.stock_quantity FROM inventory i "
            "JOIN warehouses w ON w.warehouse_id = i.warehouse_id "
            "JOIN products p ON p.product_id = i.product_id "
            "ORDER BY i.warehouse_id, i.product_id LIMIT 200"
        )
    ).fetchall()
    return templates.TemplateResponse(request, "inventory.html", {"rows": rows, "error": None})


@router.post("/inventory/adjust", response_class=HTMLResponse)
async def adjust_inventory(request: Request, conn=Depends(get_conn)):  # noqa: B008
    form = await request.form()

    async def _render_error(message, status):
        rows = await (
            await conn.execute(
                "SELECT i.warehouse_id, w.location, i.product_id, p.metadata->>'name' AS name, "
                "i.stock_quantity FROM inventory i "
                "JOIN warehouses w ON w.warehouse_id = i.warehouse_id "
                "JOIN products p ON p.product_id = i.product_id "
                "ORDER BY i.warehouse_id, i.product_id LIMIT 200"
            )
        ).fetchall()
        return templates.TemplateResponse(
            request, "inventory.html", {"rows": rows, "error": message}, status_code=status
        )

    try:
        warehouse_id = int(form["warehouse_id"])
        product_id = int(form["product_id"])
        delta = int(form["delta"])
    except (KeyError, ValueError, TypeError):
        return await _render_error("Invalid adjustment", 400)
    try:
        cur = await conn.execute(
            "SELECT stock_quantity FROM inventory WHERE warehouse_id = %s AND product_id = %s",
            (warehouse_id, product_id),
        )
        current = await cur.fetchone()
        if current is None:
            return await _render_error("Inventory row not found", 400)
        if current[0] + delta < 0:
            return await _render_error("Stock cannot go below zero", 400)
        await conn.execute(
            "UPDATE inventory SET stock_quantity = stock_quantity + %s "
            "WHERE warehouse_id = %s AND product_id = %s",
            (delta, warehouse_id, product_id),
        )
        await conn.commit()
    except psycopg.errors.CheckViolation:
        await conn.rollback()
        return await _render_error("Stock cannot go below zero", 400)
    return await list_inventory(request, conn)
