from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from shop.db import get_conn

router = APIRouter()
templates = Jinja2Templates(directory=Path(__file__).parent.parent / "templates")

CATEGORY_EMOJI = {
    "Electronics": "🔌",
    "Home": "🛋️",
    "Kitchen": "🍳",
    "Books": "📚",
    "Sports": "⚽",
    "Toys": "🧸",
    "Garden": "🌱",
    "Clothing": "👕",
    "Beauty": "💄",
    "Grocery": "🛒",
    "Office": "📎",
    "Pets": "🐾",
}
DEFAULT_EMOJI = "📦"


@router.get("/products", response_class=HTMLResponse)
async def product_grid(request: Request, q: str = "", category: str = "", conn=Depends(get_conn)):  # noqa: B008
    rows = await (
        await conn.execute(
            "SELECT p.product_id, p.price, p.metadata->>'name' AS name, c.name AS category, COALESCE(SUM(i.stock_quantity), 0) AS stock "
            "FROM products p JOIN categories c ON c.category_id = p.category_id "
            "LEFT JOIN inventory i ON i.product_id = p.product_id "
            "WHERE (%s = '' OR p.metadata->>'name' ILIKE %s) AND (%s = '' OR c.name = %s) "
            "GROUP BY p.product_id, c.name ORDER BY p.product_id",
            (q, f"%{q}%", category, category),
        )
    ).fetchall()
    cats = await (await conn.execute("SELECT name FROM categories ORDER BY name")).fetchall()
    return templates.TemplateResponse(
        request,
        "products.html",
        {
            "rows": rows,
            "q": q,
            "category": category,
            "cats": [c[0] for c in cats],
            "emoji": CATEGORY_EMOJI,
            "default_emoji": DEFAULT_EMOJI,
        },
    )


@router.get("/products/{product_id}", response_class=HTMLResponse)
async def product_detail(request: Request, product_id: int, conn=Depends(get_conn)):  # noqa: B008
    cur = await conn.execute(
        "SELECT p.product_id, p.price, p.metadata->>'name' AS name, c.name AS category, s.name AS supplier, COALESCE(SUM(i.stock_quantity), 0) AS stock "
        "FROM products p JOIN categories c ON c.category_id = p.category_id JOIN suppliers s ON s.supplier_id = p.supplier_id "
        "LEFT JOIN inventory i ON i.product_id = p.product_id WHERE p.product_id = %s GROUP BY p.product_id, c.name, s.name",
        (product_id,),
    )
    row = await cur.fetchone()
    if row is None:
        raise HTTPException(404, "Product not found")
    revs = await (
        await conn.execute(
            "SELECT rating FROM reviews WHERE product_id = %s ORDER BY review_id DESC LIMIT 10",
            (product_id,),
        )
    ).fetchall()
    return templates.TemplateResponse(
        request,
        "product_detail.html",
        {
            "p": row,
            "reviews": [r[0] for r in revs],
            "emoji": CATEGORY_EMOJI.get(row[3], DEFAULT_EMOJI),
        },
    )
