# AdaptiveShop Application + Full-Loop Demo — Design Spec

Date: 2026-09-23 | Status: approved by user (verbal "proceed", 2026-09-23 session)
Related: `docs/dbms_EL_idea.md` (EL proposal), `benchmarks/adaptiveshop/schema.sql` (11-table DDL), `benchmarks/adaptiveshop/queries/analytics.json` (6 analytics queries)

## 1. Goal

Build AdaptiveShop, a presentable full-depth e-commerce application on the existing normalized PostgreSQL schema, with a FastAPI + HTML/JS frontend and a full-loop AdaptiveDB demo page that runs shadow validation on a real shop analytics query and renders the promote/reject verdict. Research track stays untouched.

## 2. Decisions (user-approved)

- Frontend: FastAPI + server-rendered Jinja2 + light vanilla JS (not Streamlit, not SPA).
- Scope: full depth on all six modules (customers, catalog, ordering, inventory, reviews, analytics) + optimize page.
- Seed: deterministic `shop/seed.py` (~12 categories, ~120 products, ~200 customers, warehouses + inventory, ~1500 orders, ~400 reviews), truncate-and-load, primary + shadow.
- AdaptiveDB link: full loop demo — optimize page uses existing `ShadowExecutor` + `CorrectnessChecker` on shadow DB; production path never hinted or touched.

## 3. Architecture

New top-level package `shop/` mirroring `adaptivedb/` layout:

- `shop/db.py` — psycopg connection pool, FastAPI session dependency, settings reuse from `adaptivedb.config` (primary DSN 5432; shadow DSN 5433 only imported by optimize router).
- `shop/routers/storefront.py` — product grid, search, category filter, product detail.
- `shop/routers/customers.py`, `products.py`, `inventory.py`, `reviews.py` — CRUD pages.
- `shop/routers/orders.py` — cart (signed-cookie session), checkout, order list + detail.
- `shop/routers/analytics.py` — 6 existing analytics queries with Chart.js bar/line charts.
- `shop/routers/optimize.py` — full-loop demo (see §5).
- `shop/services/order_service.py` — `place_order(conn, customer_id, address_id, items) -> order_id`: INSERT order → INSERT items → decrement inventory (abort on insufficient stock) → INSERT payment, all in ONE transaction; `Order.total_amount` maintained as the documented denormalized field.
- `shop/templates/` — `base.html` layout + one template per page, shared theme.
- `shop/static/` — `style.css` (single theme), `app.js` (cart interactions, chart rendering helpers).
- `shop/seed.py` — deterministic seed entry point (`python -m shop.seed`), fixed RNG seed constant.

## 4. Data flow

- Storefront/browse/cart/orders/customers/products/inventory/reviews/analytics: HTTP → router → SQL on PRIMARY via pooled connection → Jinja2 HTML.
- Checkout POST: router → `order_service.place_order` in a single transaction → commit renders confirmation; any failure (stock CHECK, FK, payment) rolls back and renders 400 with message.
- Optimize page: router imports `ShadowExecutor`, `CorrectnessChecker`, and `HintSet` candidates from `adaptivedb`; runs baseline + candidate hint sets on SHADOW only; renders estimated cost vs measured time, plan-divergence flags, SHA-256 hash verdict, net-benefit math, and PROMOTE/REJECT verdict. Promotion is display-only: no session SET on primary, no policy persistence.

## 5. Full-loop demo semantics

For a chosen analytics query (default: revenue-by-category join-aggregate) and the bounded join hint sets (default, hash-only, merge-only, nested-only):
show per-candidate estimated cost, plan-divergence vs native, measured shadow time, correctness (row-count + hash), measured speedup, validation overhead, and the verdict a real promotion would take. The page must state it is a sandbox demonstration. Reuses `to_local_set_commands()` (SET LOCAL) so candidate evaluation cannot leak session state.

## 6. Error handling

- Missing entity → 404 page. Constraint violation (duplicate `Customer.email`, `CHECK rating 1-5`, `CHECK quantity > 0`, `CHECK stock >= 0`, over-selling stock) → 400 with human message; DB integrity errors are caught and translated, never raw tracebacks.
- Checkout failure → full rollback; cart preserved for retry.
- Shadow/optimize failure (timeout, connection) → optimize page renders degraded state with error, rest of shop unaffected.

## 7. Testing

`tests/shop/` (integration-marked, Docker Postgres required):
- `test_checkout_atomicity.py` — insufficient-stock checkout rolls back order, items, payment, and inventory (row counts unchanged).
- `test_constraints.py` — duplicate email, bad rating, oversell each yield 400 with message.
- `test_analytics.py` — all 6 queries return rows on seeded DB.
- `test_optimize_page.py` — GET optimize returns verdict block; asserts zero writes to primary (row-count comparison before/after).
- Seed determinism: two loads produce identical row counts and identical spot-check hashes.

## 8. Non-goals

No auth/payments integration, no SPA framework, no AdaptiveDB policy promotion from the shop, no ML, no migration of existing Streamlit monitoring dashboard.

## 9. Acceptance

`make`-style run: `docker compose up -d` → `python -m shop.seed` → `uvicorn shop.app:app` → browse catalog, place order, view analytics, run optimize verdict; `uv run pytest tests/shop -q` green.
