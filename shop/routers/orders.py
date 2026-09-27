import time
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from shop import metrics as shop_metrics
from shop.db import get_conn
from shop.services.order_service import InsufficientStockError, place_order

router = APIRouter()
templates = Jinja2Templates(directory=Path(__file__).parent.parent / "templates")


def _get_cart(request: Request) -> dict[str, int]:
    cart = request.session.get("cart")
    if not isinstance(cart, dict):
        return {}
    return {str(k): int(v) for k, v in cart.items()}


async def _checkout_form_context(conn):
    customers = await (
        await conn.execute("SELECT customer_id, name FROM customers ORDER BY customer_id LIMIT 200")
    ).fetchall()
    addresses = await (
        await conn.execute(
            "SELECT a.address_id, a.city, c.name FROM addresses a "
            "JOIN customers c ON c.customer_id = a.customer_id "
            "ORDER BY a.address_id LIMIT 200"
        )
    ).fetchall()
    return customers, addresses


async def _resolve_cart(conn, cart: dict[str, int]):
    if not cart:
        return [], 0.0
    ids = [int(pid) for pid in cart]
    rows = await (
        await conn.execute(
            "SELECT product_id, metadata->>'name' AS name, price FROM products WHERE product_id = ANY(%s)",
            (ids,),
        )
    ).fetchall()
    by_id = {r[0]: r for r in rows}
    lines = []
    total = 0.0
    for pid_str, qty in cart.items():
        r = by_id.get(int(pid_str))
        if r is None:
            continue
        line_total = float(r[2]) * qty
        total += line_total
        lines.append({"product_id": r[0], "name": r[1], "price": r[2], "qty": qty, "line_total": round(line_total, 2)})
    return lines, round(total, 2)


@router.post("/cart/add")
async def cart_add(request: Request):
    form = await request.form()
    product_id = int(form["product_id"])
    qty = int(form.get("qty", 1))
    if qty <= 0:
        raise HTTPException(400, "Quantity must be positive")
    cart = _get_cart(request)
    cart[str(product_id)] = cart.get(str(product_id), 0) + qty
    request.session["cart"] = cart
    return RedirectResponse(url="/cart", status_code=303)


@router.post("/cart/update")
async def cart_update(request: Request):
    form = await request.form()
    product_id = str(int(form["product_id"]))
    qty = int(form.get("qty", 1))
    cart = _get_cart(request)
    if qty <= 0:
        cart.pop(product_id, None)
    else:
        cart[product_id] = qty
    request.session["cart"] = cart
    return RedirectResponse(url="/cart", status_code=303)


@router.post("/cart/remove")
async def cart_remove(request: Request):
    form = await request.form()
    cart = _get_cart(request)
    cart.pop(str(int(form["product_id"])), None)
    request.session["cart"] = cart
    return RedirectResponse(url="/cart", status_code=303)


@router.get("/cart", response_class=HTMLResponse)
async def cart_view(request: Request, conn=Depends(get_conn)):  # noqa: B008
    cart = _get_cart(request)
    lines, total = await _resolve_cart(conn, cart)
    customers, addresses = await _checkout_form_context(conn)
    return templates.TemplateResponse(
        request,
        "cart.html",
        {"lines": lines, "total": total, "error": None, "customers": customers, "addresses": addresses},
    )


@router.post("/checkout", response_class=HTMLResponse)
async def checkout(request: Request, conn=Depends(get_conn)):  # noqa: B008
    form = await request.form()
    cart = _get_cart(request)
    items = [(int(pid), int(qty)) for pid, qty in cart.items()]
    started = time.perf_counter()
    try:
        order_id = await place_order(conn, int(form["customer_id"]), int(form["address_id"]), items)
    except InsufficientStockError as e:
        shop_metrics.checkout_failures_total.labels("insufficient_stock").inc()
        lines, total = await _resolve_cart(conn, cart)
        customers, addresses = await _checkout_form_context(conn)
        return templates.TemplateResponse(
            request,
            "cart.html",
            {"lines": lines, "total": total, "error": str(e), "customers": customers, "addresses": addresses},
            status_code=400,
        )
    except ValueError as e:
        shop_metrics.checkout_failures_total.labels("bad_request").inc()
        lines, total = await _resolve_cart(conn, cart)
        customers, addresses = await _checkout_form_context(conn)
        return templates.TemplateResponse(
            request,
            "cart.html",
            {"lines": lines, "total": total, "error": str(e), "customers": customers, "addresses": addresses},
            status_code=400,
        )
    shop_metrics.checkout_duration_seconds.observe(time.perf_counter() - started)
    shop_metrics.orders_placed_total.inc()
    request.session["cart"] = {}
    cur = await conn.execute(
        "SELECT order_id, customer_id, total_amount FROM orders WHERE order_id = %s", (order_id,)
    )
    order = await cur.fetchone()
    item_rows = await (
        await conn.execute(
            "SELECT oi.product_id, p.metadata->>'name' AS name, oi.quantity "
            "FROM order_items oi JOIN products p ON p.product_id = oi.product_id "
            "WHERE oi.order_id = %s ORDER BY oi.product_id",
            (order_id,),
        )
    ).fetchall()
    return templates.TemplateResponse(request, "order_detail.html", {"order": order, "items": item_rows})


@router.get("/orders", response_class=HTMLResponse)
async def list_orders(request: Request, conn=Depends(get_conn)):  # noqa: B008
    rows = await (
        await conn.execute(
            "SELECT order_id, customer_id, total_amount FROM orders ORDER BY order_id DESC LIMIT 100"
        )
    ).fetchall()
    return templates.TemplateResponse(request, "orders.html", {"rows": rows})


@router.get("/orders/{order_id}", response_class=HTMLResponse)
async def order_detail(request: Request, order_id: int, conn=Depends(get_conn)):  # noqa: B008
    cur = await conn.execute(
        "SELECT order_id, customer_id, total_amount FROM orders WHERE order_id = %s", (order_id,)
    )
    order = await cur.fetchone()
    if order is None:
        raise HTTPException(404, "Order not found")
    items = await (
        await conn.execute(
            "SELECT oi.product_id, p.metadata->>'name' AS name, oi.quantity "
            "FROM order_items oi JOIN products p ON p.product_id = oi.product_id "
            "WHERE oi.order_id = %s ORDER BY oi.product_id",
            (order_id,),
        )
    ).fetchall()
    return templates.TemplateResponse(request, "order_detail.html", {"order": order, "items": items})
