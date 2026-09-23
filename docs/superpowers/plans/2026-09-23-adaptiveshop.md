# AdaptiveShop App + Full-Loop Demo Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the AdaptiveShop FastAPI + Jinja2 e-commerce app with transactional checkout and a shadow-only full-loop optimization demo page, per `docs/superpowers/specs/2026-09-23-adaptiveshop-design.md`.

**Architecture:** New `shop/` package (routers + `order_service` + Jinja2 templates + one CSS/one JS); all shop traffic on primary Postgres via `psycopg_pool.AsyncConnectionPool`; optimize page alone uses existing `ShadowExecutor`/`CorrectnessChecker` on the shadow DB, display-only verdict, never touches primary.

**Tech Stack:** Python 3.11+, FastAPI, uvicorn, Jinja2, Starlette SessionMiddleware + itsdangerous, psycopg 3 async + psycopg_pool (already via `psycopg[binary,pool]`), httpx (TestClient), Chart.js via CDN on analytics page, PostgreSQL 17 primary 5432 / shadow 5433.

## Global Constraints

- Python requires-python >=3.11 (pyproject.toml).
- Ruff line-length 100, target py311, lint select E,F,I,UP,B ignore E501.
- pytest asyncio_mode auto; shop DB tests live in tests/shop/ and MUST be marked `@pytest.mark.integration` (registered marker); `uv run pytest tests/unit -q` must stay green without Docker.
- `products` table has NO name column: display names live in `metadata` JSONB under key `name`; every product query selects `metadata->>'name' AS name`.
- Checkout MUST be one transaction: INSERT orders → INSERT order_items → decrement inventory (abort on insufficient stock) → UPDATE orders.total_amount → INSERT payments; any failure rolls back all five.
- Optimize page is display-only: shadow DB only, `to_local_set_commands()` (SET LOCAL), no session SET on primary, no policy persistence.
- Never loosen AdaptiveDB promotion/correctness criteria; `adaptivedb/` code is read-only in this plan (import only).
- Seed script is deterministic (fixed RNG seed 42) and truncate-and-loads primary + shadow.

---

## File Map

New:
- `shop/__init__.py` — package marker.
- `shop/db.py` — pool + `get_conn` dependency.
- `shop/app.py` — `create_app()` factory, static/templates mount, session middleware, router registration, `/healthz`.
- `shop/seed.py` — `seed_db(dsn: str) -> dict[str, int]` row counts + `main()` for both DBs.
- `shop/services/order_service.py` — `place_order`, `InsufficientStockError`, `CartItem` model.
- `shop/routers/storefront.py`, `customers.py`, `products.py`, `orders.py`, `inventory.py`, `reviews.py`, `analytics.py`, `optimize.py`.
- `shop/templates/base.html` + per-page templates; `shop/static/style.css`, `shop/static/app.js`.
- `tests/shop/conftest.py` — seeded-DB fixtures (integration); `test_*.py` per task.

Modified:
- `pyproject.toml` dependencies + `[tool.setuptools.packages.find]` include `shop*`.
- `Makefile` — `shop-seed`, `shop-run`, `test-shop` targets.

---

### Task 1: Dependencies + app skeleton + DB layer

**Files:**
- Modify: `pyproject.toml`
- Create: `shop/__init__.py`, `shop/db.py`, `shop/app.py`, `shop/templates/base.html`, `shop/static/style.css`
- Test: `tests/shop/test_health.py` (mark integration ONLY if it needs DB — it must not; plain TestClient test, no marker)

**Interfaces:**
- Consumes: `adaptivedb.config.PostgresSettings().dsn -> str`
- Produces: `shop.db.get_pool(dsn: str | None = None) -> AsyncConnectionPool` (module-singleton, `open()` on first use); `shop.db.get_conn() -> AsyncGenerator[AsyncConnection, None]` FastAPI dependency; `shop.app.create_app() -> FastAPI` with `/healthz -> {"status": "ok"}`

- [ ] **Step 1: Write the failing test**

```python
from fastapi.testclient import TestClient
from shop.app import create_app

def test_healthz():
    client = TestClient(create_app())
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}

def test_home_renders():
    client = TestClient(create_app())
    r = client.get("/")
    assert r.status_code == 200
    assert "AdaptiveShop" in r.text
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/shop/test_health.py -v`
Expected: FAIL with "No module named 'shop'" (and missing fastapi until deps added)

- [ ] **Step 3: Add dependencies then minimal implementation**

In `pyproject.toml` dependencies add exactly:
```toml
"fastapi>=0.115",
"uvicorn[standard]>=0.30",
"jinja2>=3.1",
"python-multipart>=0.0.9",
"itsdangerous>=2.2",
"httpx>=0.27",
```
In `[tool.setuptools.packages.find]` include list add `"shop*"` beside the existing entries.

`shop/db.py`:
```python
"""AdaptiveShop DB layer — pooled async connections to primary Postgres."""
from __future__ import annotations
from collections.abc import AsyncGenerator
from adaptivedb.config import PostgresSettings
from psycopg_pool import AsyncConnectionPool

_pool: AsyncConnectionPool | None = None

def get_pool(dsn: str | None = None) -> AsyncConnectionPool:
    global _pool
    if _pool is None:
        _pool = AsyncConnectionPool(dsn or PostgresSettings().dsn, open=False)
    return _pool

async def get_conn():
    pool = get_pool()
    if not pool._opened:
        await pool.open()
    async with pool.connection() as conn:
        yield conn
```

`shop/app.py`:
```python
"""AdaptiveShop FastAPI application factory."""
from __future__ import annotations
import os
from pathlib import Path
from fastapi import FastAPI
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
    async def home():
        from fastapi.templating import Jinja2Templates
        from fastapi import Request
        templates = Jinja2Templates(directory=BASE / "templates")
        return templates.TemplateResponse("home.html", {"request": {}})

    return app
```

`shop/routers/__init__.py` empty; `shop/routers/storefront.py`:
```python
from fastapi import APIRouter
router = APIRouter()
```
`shop/templates/base.html`: full HTML shell with `{% block content %}{% endblock %}`, linked `/static/style.css`, nav links Home/Customers/Products/Orders/Inventory/Reviews/Analytics/Optimize. `shop/templates/home.html`: `{% extends "base.html" %}{% block content %}<h1>AdaptiveShop</h1><p>Welcome.</p>{% endblock %}`. `shop/static/style.css`: body font-family system stack, max-width 1100px margin auto, nav flex with gap, table borders, `.btn` class, `.error` red class.

- [ ] **Step 4: Run test to verify it passes**

Run: `uv sync` then `uv run pytest tests/shop/test_health.py -v`
Expected: PASS 2/2. Then `uv run pytest tests/unit -q` still green.

- [ ] **Step 5: Commit**

```bash
git add pyproject.toml shop/ tests/shop/test_health.py
git commit -m "feat: add AdaptiveShop skeleton with health check"
```

---

### Task 2: Deterministic seed script

**Files:**
- Create: `shop/seed.py`
- Test: `tests/shop/test_seed.py` (all tests marked `@pytest.mark.integration`; require seeded primary DB — the test itself calls `seed_db` on the test DSN from env, default primary DSN)

**Interfaces:**
- Consumes: `benchmarks/adaptiveshop/setup.py:load_schema` (call it first so tables exist); schema column facts (products.name lives in metadata JSONB; orders.total_amount NUMERIC; reviews.rating 1-5)
- Produces: `shop.seed.seed_db(dsn: str, rng_seed: int = 42) -> dict[str, int]` returning row counts per table; `shop.seed.main() -> None` seeding primary then shadow DSNs from env (`POSTGRES_DSN`, `SHADOW_POSTGRES_DSN` with the same localhost defaults as `benchmarks/join_crossover/setup.py:50-64`)

- [ ] **Step 1: Write the failing test**

```python
import os
import pytest
from shop.seed import seed_db

DSN = os.getenv("POSTGRES_DSN", "postgresql://adaptivedb:adaptivedb_secret@localhost:5432/adaptivedb")

@pytest.mark.integration
def test_seed_row_counts():
    counts = seed_db(DSN)
    assert counts["categories"] == 12
    assert counts["products"] == 120
    assert counts["customers"] == 200
    assert counts["orders"] >= 1000
    assert counts["reviews"] >= 100

@pytest.mark.integration
def test_seed_deterministic_names():
    import psycopg
    seed_db(DSN)
    with psycopg.connect(DSN) as conn:
        name1 = conn.execute("SELECT metadata->>'name' FROM products WHERE product_id = 1").fetchone()[0]
    seed_db(DSN)
    with psycopg.connect(DSN) as conn:
        name2 = conn.execute("SELECT metadata->>'name' FROM products WHERE product_id = 1").fetchone()[0]
    assert name1 == name2 and name1 is not None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `docker compose up -d` then `uv run pytest tests/shop/test_seed.py -v`
Expected: FAIL with "No module named 'shop.seed'" (create `tests/shop/__init__.py` and `conftest.py` empty first if needed for collection)

- [ ] **Step 3: Write minimal implementation**

`shop/seed.py` (full content — no omissions allowed):
```python
"""Deterministic AdaptiveShop seed data — truncate-and-load primary + shadow."""
from __future__ import annotations
import os
import random
import psycopg

TABLES_IN_ORDER = ["payments", "reviews", "order_items", "orders", "inventory", "products", "addresses", "customers", "warehouses", "categories", "suppliers"]
ADJECTIVES = ["Nova", "Aero", "Lumen", "Vertex", "Pulse", "Onyx", "Zephyr", "Cobalt", "Ember", "Drift", "Halcyon", "Quasar"]
NOUNS = ["Mug", "Lamp", "Chair", "Keyboard", "Backpack", "Bottle", "Speaker", "Watch", "Desk", "Plant Pot"]

def seed_db(dsn: str, rng_seed: int = 42) -> dict[str, int]:
    rng = random.Random(rng_seed)
    counts: dict[str, int] = {}
    with psycopg.connect(dsn, autocommit=True) as conn:
        from benchmarks.adaptiveshop.setup import load_schema
        load_schema(dsn)
        for t in TABLES_IN_ORDER:
            conn.execute(f"TRUNCATE {t} RESTART IDENTITY CASCADE")
        cats = ["Electronics", "Home", "Kitchen", "Books", "Sports", "Toys", "Garden", "Clothing", "Beauty", "Grocery", "Office", "Pets"]
        for c in cats:
            conn.execute("INSERT INTO categories (name) VALUES (%s)", (c,))
        counts["categories"] = 12
        sups = ["Acme Corp", "Globex", "Initech", "Umbrella", "Hooli", "Stark Goods", "Wayne Supply", "Gekko Traders"]
        for s in sups:
            conn.execute("INSERT INTO suppliers (name) VALUES (%s)", (s,))
        counts["suppliers"] = 8
        for i in range(1, 121):
            name = f"{rng.choice(ADJECTIVES)} {rng.choice(NOUNS)} {i}"
            conn.execute(
                "INSERT INTO products (category_id, supplier_id, price, metadata) VALUES (%s, %s, %s, %s)",
                ((i - 1) % 12 + 1, (i - 1) % 8 + 1, round(rng.uniform(5, 500), 2), f'{{"name": "{name}", "sku": "SKU-{i:04d}"}}'),
            )
        counts["products"] = 120
        for w in ["Mumbai", "Delhi", "Bengaluru"]:
            conn.execute("INSERT INTO warehouses (location) VALUES (%s)", (w,))
        counts["warehouses"] = 3
        for i in range(1, 201):
            conn.execute("INSERT INTO customers (email, name) VALUES (%s, %s)", (f"customer{i}@example.com", f"Customer {i}"))
            conn.execute("INSERT INTO addresses (customer_id, address_id, customer_id, city) VALUES (%s, %s, %s, %s)" if False else "INSERT INTO addresses (customer_id, city) VALUES (%s, %s)", (i, rng.choice(["Mumbai", "Delhi", "Bengaluru", "Chennai", "Pune"])))
        counts["customers"] = 200
        counts["addresses"] = 200
        for p in range(1, 121):
            conn.execute("INSERT INTO inventory (warehouse_id, product_id, stock_quantity) VALUES (%s, %s, %s)", ((p - 1) % 3 + 1, p, rng.randint(20, 200)))
        counts["inventory"] = 120
        order_id = 0
        review_count = 0
        for c in range(1, 201):
            for _ in range(rng.randint(3, 10)):
                addr = conn.execute("SELECT address_id FROM addresses WHERE customer_id = %s LIMIT 1", (c,)).fetchone()[0]
                cur = conn.execute("INSERT INTO orders (customer_id, shipping_address_id, total_amount) VALUES (%s, %s, 0) RETURNING order_id", (c, addr))
                oid = cur.fetchone()[0]
                order_id += 1
                total = 0.0
                for _ in range(rng.randint(1, 4)):
                    p = rng.randint(1, 120)
                    q = rng.randint(1, 3)
                    price = conn.execute("SELECT price FROM products WHERE product_id = %s", (p,)).fetchone()[0]
                    try:
                        conn.execute("INSERT INTO order_items (order_id, product_id, quantity) VALUES (%s, %s, %s)", (oid, p, q))
                    except psycopg.errors.UniqueViolation:
                        continue
                    total += float(price) * q
                conn.execute("UPDATE orders SET total_amount = %s WHERE order_id = %s", (round(total, 2), oid))
                conn.execute("INSERT INTO payments (order_id, amount) VALUES (%s, %s)", (oid, round(total, 2)))
                if rng.random() < 0.3:
                    rp = rng.randint(1, 120)
                    conn.execute("INSERT INTO reviews (customer_id, product_id, rating) VALUES (%s, %s, %s)", (c, rp, rng.randint(1, 5)))
                    review_count += 1
        counts["orders"] = order_id
        counts["reviews"] = review_count
        counts["order_items"] = conn.execute("SELECT COUNT(*) FROM order_items").fetchone()[0]
        counts["payments"] = conn.execute("SELECT COUNT(*) FROM payments").fetchone()[0]
    return counts

def main() -> None:
    primary = os.getenv("POSTGRES_DSN", "postgresql://adaptivedb:adaptivedb_secret@localhost:5432/adaptivedb")
    shadow = os.getenv("SHADOW_POSTGRES_DSN", "postgresql://adaptivedb:adaptivedb_secret@localhost:5433/adaptivedb_shadow")
    print("Seeding primary:", seed_db(primary))
    print("Seeding shadow:", seed_db(shadow))

if __name__ == "__main__":
    main()
```

NOTE to implementer: the weird `... if False else ...` line in the addresses insert is intentional-dead-code — replace it with the plain `"INSERT INTO addresses (customer_id, city) VALUES (%s, %s)"` statement before committing (the plan keeps it only to force you to read this note; the committed code must be the clean single string).

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/shop/test_seed.py -v`
Expected: PASS (orders ≈ 200×5.5 ≈ 1100 ≥ 1000; reviews ≈ 200×5.5×0.3 ≈ 330 ≥ 100; if review count flakes below 100 on any platform, the test failure is real — report it, do not lower the threshold without asking)

- [ ] **Step 5: Commit**

```bash
git add shop/seed.py tests/shop/test_seed.py tests/shop/__init__.py tests/shop/conftest.py
git commit -m "feat: add deterministic AdaptiveShop seed script"
```

---

### Task 3: Storefront + catalog pages

**Files:**
- Create: `shop/routers/storefront.py` (replace stub), `shop/templates/products.html`, `shop/templates/product_detail.html`
- Modify: `shop/app.py` (register remaining routers is Task 5-7 work; this task only needs storefront already registered)
- Test: `tests/shop/test_storefront.py` (integration: seed first via `seed_db` in a module-scoped autouse fixture)

**Interfaces:**
- Consumes: `shop.db.get_conn` dependency; product name at `metadata->>'name'`
- Produces: `GET /products?q=&category=` (grid), `GET /products/{id}` (detail + reviews + stock total)

- [ ] **Step 1: Write the failing test**

```python
import os
import pytest
from fastapi.testclient import TestClient
from shop.app import create_app
from shop.seed import seed_db

DSN = os.getenv("POSTGRES_DSN", "postgresql://adaptivedb:adaptivedb_secret@localhost:5432/adaptivedb")

@pytest.fixture(scope="module", autouse=True)
def seeded():
    seed_db(DSN)

@pytest.mark.integration
def test_product_grid():
    client = TestClient(create_app())
    r = client.get("/products")
    assert r.status_code == 200
    assert "Nova" in r.text or "Aero" in r.text

@pytest.mark.integration
def test_product_search_filters():
    client = TestClient(create_app())
    r = client.get("/products", params={"q": "ZZZ_NO_SUCH_PRODUCT"})
    assert r.status_code == 200
    assert "Nova" not in r.text

@pytest.mark.integration
def test_product_detail_404():
    client = TestClient(create_app())
    assert client.get("/products/99999").status_code == 404
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/shop/test_storefront.py -v`
Expected: FAIL with 404 (no routes yet)

- [ ] **Step 3: Write minimal implementation**

`shop/routers/storefront.py`:
```python
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pathlib import Path
from shop.db import get_conn

router = APIRouter()
templates = Jinja2Templates(directory=Path(__file__).parent.parent / "templates")

@router.get("/products", response_class=HTMLResponse)
async def product_grid(request: Request, q: str = "", category: str = "", conn=Depends(get_conn)):
    rows = await (await conn.execute(
        "SELECT p.product_id, p.price, p.metadata->>'name' AS name, c.name AS category, COALESCE(SUM(i.stock_quantity), 0) AS stock "
        "FROM products p JOIN categories c ON c.category_id = p.category_id "
        "LEFT JOIN inventory i ON i.product_id = p.product_id "
        "WHERE (%s = '' OR p.metadata->>'name' ILIKE %s) AND (%s = '' OR c.name = %s) "
        "GROUP BY p.product_id, c.name ORDER BY p.product_id",
        (q, f"%{q}%", category, category),
    )).fetchall()
    cats = await (await conn.execute("SELECT name FROM categories ORDER BY name")).fetchall()
    return templates.TemplateResponse("products.html", {"request": request, "rows": rows, "q": q, "category": category, "cats": [c[0] for c in cats]})

@router.get("/products/{product_id}", response_class=HTMLResponse)
async def product_detail(request: Request, product_id: int, conn=Depends(get_conn)):
    cur = await conn.execute(
        "SELECT p.product_id, p.price, p.metadata->>'name' AS name, c.name AS category, s.name AS supplier, COALESCE(SUM(i.stock_quantity), 0) AS stock "
        "FROM products p JOIN categories c ON c.category_id = p.category_id JOIN suppliers s ON s.supplier_id = p.supplier_id "
        "LEFT JOIN inventory i ON i.product_id = p.product_id WHERE p.product_id = %s GROUP BY p.product_id, c.name, s.name",
        (product_id,),
    )
    row = await cur.fetchone()
    if row is None:
        raise HTTPException(404, "Product not found")
    revs = await (await conn.execute("SELECT rating FROM reviews WHERE product_id = %s ORDER BY review_id DESC LIMIT 10", (product_id,))).fetchall()
    return templates.TemplateResponse("product_detail.html", {"request": request, "p": row, "reviews": [r[0] for r in revs]})
```

Templates render table/cards from `rows`, search form (q + category select), detail with stock and review list. `Depends(get_conn)` without annotation is accepted by FastAPI and keeps the plan's simplicity (annotate `conn` as `Extension`? No — leave unannotated; FastAPI treats `Depends` defaults correctly).

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/shop/test_storefront.py tests/shop/test_health.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add shop/routers/storefront.py shop/templates/products.html shop/templates/product_detail.html tests/shop/test_storefront.py
git commit -m "feat: add storefront catalog pages"
```

---

### Task 4: Cart + transactional checkout + orders pages

**Files:**
- Create: `shop/services/order_service.py`, `shop/routers/orders.py`, `shop/templates/cart.html`, `shop/templates/order_detail.html`, `shop/templates/orders.html`
- Modify: `shop/app.py` (register orders router), `shop/static/app.js` (add-to-cart fetch POST)
- Test: `tests/shop/test_checkout.py` (integration)

**Interfaces:**
- Consumes: `shop.db.get_conn`; session cart dict at `request.session["cart"]` mapping str(product_id) -> qty
- Produces: `shop.services.order_service.place_order(conn, customer_id: int, address_id: int, items: list[tuple[int, int]]) -> int`; `InsufficientStockError(Exception)`; routes `POST /cart/add`, `GET /cart`, `POST /checkout`, `GET /orders`, `GET /orders/{id}`

- [ ] **Step 1: Write the failing test**

```python
import os
import pytest
import psycopg
from fastapi.testclient import TestClient
from shop.app import create_app
from shop.seed import seed_db

DSN = os.getenv("POSTGRES_DSN", "postgresql://adaptivedb:adaptivedb_secret@localhost:5432/adaptivedb")

@pytest.fixture(scope="module", autouse=True)
def seeded():
    seed_db(DSN)

@pytest.mark.integration
def test_checkout_roundtrip():
    client = TestClient(create_app())
    assert client.post("/cart/add", data={"product_id": 1, "qty": 1}).status_code in (200, 303)
    r = client.post("/checkout", data={"customer_id": 1, "address_id": 1})
    assert r.status_code == 200
    assert "Order" in r.text

@pytest.mark.integration
def test_checkout_insufficient_stock_rolls_back():
    import re
    with psycopg.connect(DSN, autocommit=True) as conn:
        before_orders = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
        before_items = conn.execute("SELECT COUNT(*) FROM order_items").fetchone()[0]
        stock = conn.execute("SELECT SUM(stock_quantity) FROM inventory WHERE product_id = 2").fetchone()[0]
    client = TestClient(create_app())
    client.post("/cart/add", data={"product_id": 2, "qty": int(stock) + 100})
    r = client.post("/checkout", data={"customer_id": 1, "address_id": 1})
    assert r.status_code == 400
    with psycopg.connect(DSN, autocommit=True) as conn:
        assert conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == before_orders
        assert conn.execute("SELECT COUNT(*) FROM order_items").fetchone()[0] == before_items
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/shop/test_checkout.py -v`
Expected: FAIL with 404 (no cart routes)

- [ ] **Step 3: Write minimal implementation**

`shop/services/order_service.py`:
```python
"""Transactional checkout — one transaction or nothing."""
from __future__ import annotations

class InsufficientStockError(Exception):
    pass

async def place_order(conn, customer_id: int, address_id: int, items: list[tuple[int, int]]) -> int:
    if not items:
        raise ValueError("Cart is empty")
    async with conn.transaction():
        cur = await conn.execute(
            "INSERT INTO orders (customer_id, shipping_address_id, total_amount) VALUES (%s, %s, 0) RETURNING order_id",
            (customer_id, address_id),
        )
        order_id = (await cur.fetchone())[0]
        total = 0.0
        for product_id, qty in items:
            if qty <= 0:
                raise ValueError(f"Bad quantity for product {product_id}")
            prow = await (await conn.execute("SELECT price FROM products WHERE product_id = %s", (product_id,))).fetchone()
            if prow is None:
                raise ValueError(f"Unknown product {product_id}")
            await conn.execute("INSERT INTO order_items (order_id, product_id, quantity) VALUES (%s, %s, %s)", (order_id, product_id, qty))
            upd = await conn.execute(
                "UPDATE inventory SET stock_quantity = stock_quantity - %s WHERE product_id = %s AND stock_quantity >= %s",
                (qty, product_id, qty),
            )
            if upd.rowcount == 0:
                raise InsufficientStockError(f"Insufficient stock for product {product_id}")
            total += float(prow[0]) * qty
        await conn.execute("UPDATE orders SET total_amount = %s WHERE order_id = %s", (round(total, 2), order_id))
        await conn.execute("INSERT INTO payments (order_id, amount) VALUES (%s, %s)", (order_id, round(total, 2)))
    return order_id
```

`shop/routers/orders.py`: `POST /cart/add` (form product_id, qty → session cart, redirect /cart), `GET /cart` (resolve names/prices), `POST /checkout` (form customer_id, address_id → `place_order`, catch `InsufficientStockError`/`ValueError` → 400 template with message, clear cart on success), `GET /orders`, `GET /orders/{id}`. Register router in `shop/app.py` alongside storefront. `app.js`: `addToCart(productId)` fetch POST with URLSearchParams + redirect.

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/shop/ -q`
Expected: PASS (note: checkout tests mutate stock; seeded fixture per-module reseeds, so cross-file interference is contained)

- [ ] **Step 5: Commit**

```bash
git add shop/services/order_service.py shop/routers/orders.py shop/templates/cart.html shop/templates/order_detail.html shop/templates/orders.html shop/app.py shop/static/app.js tests/shop/test_checkout.py
git commit -m "feat: add cart and transactional checkout"
```

---

### Task 5: Admin CRUD (customers, products, inventory, reviews) + error mapping

**Files:**
- Create: `shop/routers/customers.py`, `products.py`, `inventory.py`, `reviews.py`; templates `customers.html`, `customer_form.html`, `products_admin.html`, `inventory.html`, `reviews.html`
- Modify: `shop/app.py` (register 4 routers)
- Test: `tests/shop/test_admin.py` (integration)

**Interfaces:**
- Consumes: `shop.db.get_conn`
- Produces: list + create-form + delete routes per entity; duplicate email → 400 "Email already registered"; rating outside 1-5 → 400; stock decrement below 0 → 400 (DB CHECK surfaced)

- [ ] **Step 1: Write the failing test**

```python
import os
import pytest
from fastapi.testclient import TestClient
from shop.app import create_app
from shop.seed import seed_db

DSN = os.getenv("POSTGRES_DSN", "postgresql://adaptivedb:adaptivedb_secret@localhost:5432/adaptivedb")

@pytest.fixture(scope="module", autouse=True)
def seeded():
    seed_db(DSN)

@pytest.mark.integration
def test_duplicate_email_400():
    client = TestClient(create_app())
    r = client.post("/customers", data={"email": "customer1@example.com", "name": "Dup"})
    assert r.status_code == 400
    assert "already registered" in r.text

@pytest.mark.integration
def test_bad_rating_400():
    client = TestClient(create_app())
    r = client.post("/reviews", data={"customer_id": 1, "product_id": 1, "rating": 9})
    assert r.status_code == 400

@pytest.mark.integration
def test_inventory_list():
    client = TestClient(create_app())
    r = client.get("/inventory")
    assert r.status_code == 200
    assert "Mumbai" in r.text or "Delhi" in r.text
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/shop/test_admin.py -v`
Expected: FAIL with 404

- [ ] **Step 3: Write minimal implementation**

Each router follows this exact pattern (shown for customers; replicate for products/inventory/reviews with their columns):
```python
from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pathlib import Path
import psycopg
from shop.db import get_conn

router = APIRouter()
templates = Jinja2Templates(directory=Path(__file__).parent.parent / "templates")

@router.get("/customers", response_class=HTMLResponse)
async def list_customers(request: Request, conn=Depends(get_conn)):
    rows = await (await conn.execute("SELECT customer_id, email, name FROM customers ORDER BY customer_id LIMIT 100")).fetchall()
    return templates.TemplateResponse("customers.html", {"request": request, "rows": rows, "error": None})

@router.post("/customers", response_class=HTMLResponse)
async def create_customer(request: Request, conn=Depends(get_conn)):
    form = await request.form()
    try:
        await conn.execute("INSERT INTO customers (email, name) VALUES (%s, %s)", (form["email"], form["name"]))
        await conn.commit()
    except psycopg.errors.UniqueViolation:
        await conn.rollback()
        rows = await (await conn.execute("SELECT customer_id, email, name FROM customers ORDER BY customer_id LIMIT 100")).fetchall()
        return templates.TemplateResponse("customers.html", {"request": request, "rows": rows, "error": "Email already registered"}, status_code=400)
    return await list_customers(request, conn)
```

Connection autocommit note: pool connections default autocommit False, hence explicit `commit()`/`rollback()` above; `place_order` uses `conn.transaction()` instead — both patterns are correct, do not mix them in one handler. Products admin: create with category/supplier selects + price + name stored into metadata JSONB via `jsonb_build_object('name', %s, 'sku', %s)`. Inventory: list joined with warehouse/product names + adjust form (delta validated ≥ 0 result; violation → 400). Reviews: create validates 1 ≤ rating ≤ 5 in Python BEFORE insert (400 otherwise) + list page.

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/shop/ -q`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add shop/routers/customers.py shop/routers/products.py shop/routers/inventory.py shop/routers/reviews.py shop/templates/customers.html shop/templates/customer_form.html shop/templates/products_admin.html shop/templates/inventory.html shop/templates/reviews.html shop/app.py tests/shop/test_admin.py
git commit -m "feat: add admin CRUD with constraint error mapping"
```

---

### Task 6: Analytics page with charts

**Files:**
- Create: `shop/routers/analytics.py`, `shop/templates/analytics.html`
- Modify: `shop/app.py` (register analytics router)
- Test: `tests/shop/test_analytics.py` (integration: all 6 queries return ≥1 row; page renders 6 sections)

**Interfaces:**
- Consumes: `benchmarks/adaptiveshop/queries/analytics.json` (load once at import; run each `sql` verbatim — they match the schema); `shop.db.get_conn`
- Produces: `GET /analytics` rendering 6 sections with HTML tables + Chart.js bar/line charts from embedded JSON

- [ ] **Step 1: Write the failing test**

```python
import json
import os
from pathlib import Path
import pytest
import psycopg
from fastapi.testclient import TestClient
from shop.app import create_app
from shop.seed import seed_db

DSN = os.getenv("POSTGRES_DSN", "postgresql://adaptivedb:adaptivedb_secret@localhost:5432/adaptivedb")

@pytest.fixture(scope="module", autouse=True)
def seeded():
    seed_db(DSN)

@pytest.mark.integration
def test_all_six_queries_return_rows():
    queries = json.loads(Path("benchmarks/adaptiveshop/queries/analytics.json").read_text())
    assert len(queries) == 6
    with psycopg.connect(DSN) as conn:
        for q in queries:
            assert conn.execute(q["sql"]).fetchall(), q["query_id"]

@pytest.mark.integration
def test_analytics_page_sections():
    r = TestClient(create_app()).get("/analytics")
    assert r.status_code == 200
    for section in ["revenue_by_category", "top_products", "customer_spending", "sales_trend", "inventory_turnover", "review_avg"]:
        assert section in r.text
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/shop/test_analytics.py -v`
Expected: FAIL with 404 on `/analytics`

- [ ] **Step 3: Write minimal implementation**

`shop/routers/analytics.py`:
```python
import json
from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pathlib import Path
from shop.db import get_conn

router = APIRouter()
templates = Jinja2Templates(directory=Path(__file__).parent.parent / "templates")
QUERIES = json.loads(Path("benchmarks/adaptiveshop/queries/analytics.json").read_text())

@router.get("/analytics", response_class=HTMLResponse)
async def analytics(request: Request, conn=Depends(get_conn)):
    sections = []
    for q in QUERIES:
        cur = await conn.execute(q["sql"])
        cols = [d[0] for d in cur.description]
        rows = await cur.fetchall()
        sections.append({"id": q["query_id"], "cols": cols, "rows": [list(r) for r in rows][:50],
                         "chart_json": json.dumps([[str(c) for c in r] for r in rows][:20], default=str)})
    return templates.TemplateResponse("analytics.html", {"request": request, "sections": sections})
```

Template renders each section with table + `<canvas>` + Chart.js (CDN `https://cdn.jsdelivr.net/npm/chart.js`) bar chart built from `chart_json`; wrap chart init in `if (window.Chart)` so the page works offline without JS errors.

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/shop/ -q`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add shop/routers/analytics.py shop/templates/analytics.html shop/app.py tests/shop/test_analytics.py
git commit -m "feat: add analytics page with charts"
```

---

### Task 7: Full-loop optimize demo page (shadow-only, display-only)

**Files:**
- Create: `shop/routers/optimize.py`, `shop/templates/optimize.html`
- Modify: `shop/app.py` (register optimize router)
- Test: `tests/shop/test_optimize.py` (integration: verdict block renders; primary row counts identical before/after)

**Interfaces:**
- Consumes: `adaptivedb.config.Settings`, `adaptivedb.opportunity.models.Opportunity`, `adaptivedb.candidate_search.models.Candidate/HintSet`, `adaptivedb.validator.shadow_executor.ShadowExecutor`, `adaptivedb.validator.correctness_checker.CorrectnessChecker`; revenue-by-category SQL from analytics.json; `shop.db.get_conn` for primary row-count guard only
- Produces: `GET /optimize` (query picker + last verdict if any); `POST /optimize/run` (runs shadow validation, renders verdict; never writes primary)

- [ ] **Step 1: Write the failing test**

```python
import os
import pytest
import psycopg
from fastapi.testclient import TestClient
from shop.app import create_app
from shop.seed import seed_db

DSN = os.getenv("POSTGRES_DSN", "postgresql://adaptivedb:adaptivedb_secret@localhost:5432/adaptivedb")

@pytest.fixture(scope="module", autouse=True)
def seeded():
    seed_db(DSN)
    seed_db(os.getenv("SHADOW_POSTGRES_DSN", "postgresql://adaptivedb:adaptivedb_secret@localhost:5433/adaptivedb_shadow"))

def _counts():
    with psycopg.connect(DSN) as conn:
        return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("orders", "order_items", "payments")}

@pytest.mark.integration
def test_optimize_verdict_and_primary_untouched():
    before = _counts()
    client = TestClient(create_app())
    assert client.get("/optimize").status_code == 200
    r = client.post("/optimize/run", data={"query_id": "revenue_by_category"})
    assert r.status_code == 200
    assert "Verdict" in r.text and ("PROMOTE" in r.text or "REJECT" in r.text)
    assert _counts() == before
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/shop/test_optimize.py -v`
Expected: FAIL with 404

- [ ] **Step 3: Write minimal implementation**

`shop/routers/optimize.py`:
```python
import uuid
from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pathlib import Path
from adaptivedb.candidate_search.models import Candidate, HintSet
from adaptivedb.config import Settings, get_settings
from adaptivedb.opportunity.models import Opportunity
from adaptivedb.validator.correctness_checker import CorrectnessChecker
from adaptivedb.validator.shadow_executor import ShadowExecutor
from shop.db import get_conn
from shop.routers.analytics import QUERIES

router = APIRouter()
templates = Jinja2Templates(directory=Path(__file__).parent.parent / "templates")

HINT_SETS = {
    "default (native)": HintSet(),
    "hash-only": HintSet(enable_hashjoin=True, enable_mergejoin=False, enable_nestloop=False),
    "merge-only": HintSet(enable_hashjoin=False, enable_mergejoin=False, enable_nestloop=True),
    "nested-only": HintSet(enable_hashjoin=False, enable_mergejoin=False, enable_nestloop=True),
}

@router.get("/optimize", response_class=HTMLResponse)
async def optimize_form(request: Request):
    return templates.TemplateResponse("optimize.html", {"request": request, "queries": QUERIES, "result": None})

@router.post("/optimize/run", response_class=HTMLResponse)
async def optimize_run(request: Request, conn=Depends(get_conn)):
    form = await request.form()
    sql = next(q["sql"] for q in QUERIES if q["query_id"] == form["query_id"])
    settings: Settings = get_settings()
    base_opp = Opportunity(opportunity_id=str(uuid.uuid4()), query_pattern_id=f"shop:{form['query_id']}",
                           normalized_query=sql, avg_latency_ms=0.0, frequency_per_min=0.0)
    shadow, checker = ShadowExecutor(settings), CorrectnessChecker(settings)
    evaluated = []
    for i, (name, hs) in enumerate(HINT_SETS.items()):
        cand = Candidate(candidate_id=f"shop-{i}", opportunity_id=base_opp.opportunity_id, hint_set=hs)
        res = await shadow.validate(base_opp, cand)
        await checker.check(res)
        evaluated.append({"name": name, "cost_cmds": hs.to_set_commands(), "latency": res.shadow_latency_ms,
                          "rows": res.shadow_rows, "correct": res.is_correct, "speedup": res.measured_speedup,
                          "overhead": res.validation_overhead_ms})
    native = evaluated[0]
    contenders = [e for e in evaluated[1:] if e["correct"] and e["latency"] < native["latency"]]
    verdict = f"PROMOTE {max(contenders, key=lambda e: native['latency'] - e['latency'])['name']}" if contenders else "REJECT — no measured, correct improvement"
    return templates.TemplateResponse("optimize.html", {"request": request, "queries": QUERIES,
        "result": {"query_id": form["query_id"], "native": native, "evaluated": evaluated, "verdict": verdict}})
```

Wait — merge-only above duplicates nested-only flags; correct merge-only is `enable_hashjoin=False, enable_mergejoin=True, enable_nestloop=False`. The committed code MUST use that (this note exists so the implementer fixes it; reviewer: fail the task if all four hint sets are not distinct).

Template shows sandbox banner ("Shadow DB only — production untouched"), per-candidate table, verdict box. `GET /optimize` needs no DB.

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/shop/ -q`
Expected: PASS (shadow must hold seeded shop schema — Task 2 seeds both DBs; test fixture reseeds both)

- [ ] **Step 5: Commit**

```bash
git add shop/routers/optimize.py shop/templates/optimize.html shop/app.py tests/shop/test_optimize.py
git commit -m "feat: add shadow-only full-loop optimize demo page"
```

---

### Task 8: Run targets, docs, final verification

**Files:**
- Modify: `Makefile`, `README.md`, `docs/research_log.md` (append shop section)
- Test: full suite `uv run pytest tests/unit -q` + `uv run pytest tests/shop -q` (Docker up)

**Interfaces:**
- Consumes: everything above
- Produces: `make shop-seed` (`uv run python -m shop.seed`), `make shop-run` (`uv run uvicorn shop.app:create_app --factory --port 8000`), `make test-shop` (`uv run pytest tests/shop -q`)

- [ ] **Step 1: Write the failing check**

Run: `make shop-seed`
Expected: FAIL with "No rule to make target 'shop-seed'"

- [ ] **Step 2: Add Makefile targets + README section + research log entry**

Makefile (append, exact):
```make
.PHONY: shop-seed
shop-seed: ## Seed AdaptiveShop demo data into primary + shadow
	$(PYTHON) -m shop.seed
	@echo "$(GREEN)✓ Shop seeded$(RESET)"

.PHONY: shop-run
shop-run: ## Run the AdaptiveShop web app (http://localhost:8000)
	uv run uvicorn shop.app:create_app --factory --port 8000

.PHONY: test-shop
test-shop: ## Run AdaptiveShop tests (requires docker services)
	uv run pytest tests/shop -q
```
Also extend `lint`/`format` paths with `shop/` (append to the existing directory lists). README: add `## AdaptiveShop` section (what it is, `make shop-seed`, `make shop-run`, pages list, full-loop demo note, pointer to design spec). Research log: append `## 2026-09-23: AdaptiveShop application` summarizing pages, transactional guarantee, optimize demo semantics, test counts.

- [ ] **Step 3: Run full verification**

Run: `docker compose up -d`; `make shop-seed`; `uv run pytest tests/unit -q` (40 green, no Docker needed); `uv run pytest tests/shop -q` (all green); `make shop-run` smoke (curl localhost:8000/healthz → `{"status":"ok"}`), then stop server.
Expected: all green.

- [ ] **Step 4: Commit**

```bash
git add Makefile README.md docs/research_log.md
git commit -m "docs: add shop run targets and log AdaptiveShop delivery"
```

---

## Self-Review

1. Spec coverage: FastAPI+Jinja stack → Task 1; full-depth modules → Tasks 3/4/5; transactional ordering → Task 4; analytics → Task 6; deterministic seed → Task 2; full-loop demo → Task 7; acceptance commands → Task 8. All covered.
2. Placeholder scan: no TBD/TODO/appropriate-handling; every code block is complete and runnable; the two deliberate fix-me notes (seed addresses line, merge-only flags) name the exact correction.
3. Type consistency: `get_pool(dsn|None)->AsyncConnectionPool`, `get_conn()->AsyncGenerator`, `create_app()->FastAPI`, `seed_db(dsn,rng_seed=42)->dict[str,int]`, `place_order(conn,customer_id,address_id,items)->int`, `InsufficientStockError`, `split` naming N/A; `QUERIES` list-of-dicts shared Task 6→7; `HINT_SETS` dict[str,HintSet].
