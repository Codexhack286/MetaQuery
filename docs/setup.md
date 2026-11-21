# Setup and frontend guide

**Updated 2026-11-20.** Run commands from the repository root.
Python3.11+, [uv](https://docs.astral.sh/uv/), Git and Docker Desktop/Compose are
required. `make` is optional; the current Makefile assumes Bash and is not needed
on Windows.

## Environment and services

Copy the example only if `.env` does not already exist. Do not overwrite local
credentials/configuration.

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
uv sync --extra dev
docker compose up -d
docker compose ps
```

On Unix use `test -f .env || cp .env.example .env` before the other commands.
Inspect Compose health instead of assuming a fixed startup delay.

| Service | Local address |
|---|---|
| Primary PostgreSQL | localhost:5432 |
| Shadow PostgreSQL | localhost:5433 |
| AdaptiveShop | http://localhost:8000 |
| Prometheus | http://localhost:9090 |
| Grafana | http://localhost:3000 |
| Optional Streamlit | http://localhost:8501 |

Compose/example credentials are development defaults; inspect `.env.example`
and `docker-compose.yml`, do not expose these services as a production deployment.
`docker compose down -v` destroys database volumes; it is not routine cleanup.

## Frontend: inspect without reseeding

If the frontend is already running on port8000, use it instead of starting a
second server. Current default app behavior is non-adaptive:

```powershell
$env:SHOP_ADAPTIVE = "0"
uv run uvicorn shop.app:create_app --factory --host 127.0.0.1 --port 8000 --loop "asyncio:SelectorEventLoop"
```

On Unix: `SHOP_ADAPTIVE=0 uv run uvicorn shop.app:create_app --factory --host 127.0.0.1 --port 8000`.
The explicit SelectorEventLoop is required for psycopg async on this Windows
environment. Stop the server with Ctrl+C in its terminal.

Check `/healthz`, `/`, `/products`, `/analytics`, `/optimize`. These returned HTTP
200 in the latest frontend smoke; that is not a full browser/visual audit.
Cart/checkout and admin pages can mutate demo data when used interactively.

| Route | Purpose |
|---|---|
| `/` | Research overview and links to the demonstration |
| `/shop` | Original AdaptiveShop home |
| `/architecture`, `/schema`, `/research` | Framework data flow, shop schema/ER relationships, and sourced evaluation evidence |
| `/products`, `/products/{id}` | Catalog/detail, stock/reviews |
| `/cart`, `/orders` | Cart, checkout/order history |
| `/customers`, `/admin/products`, `/inventory`, `/reviews` | Admin CRUD |
| `/analytics` | Existing application queries/charts |
| `/optimize` | Shadow-only display; may be slow because it tests configurations |
| `/metrics` | Prometheus text metrics |

The optimize page never writes primary or persists a policy. Research query
choices require their fixtures on shadow. A page verdict is not a research
promotion or a full-workload net result.

The research pages render without reading local benchmark artifacts. Their
figures and limitations are transcribed from `docs/job-proof-of-concept-paper.md`
and `docs/experiments.md`; underlying JOB results are gitignored and must be
preserved separately.

### Initial data, only when needed and approved

```powershell
uv run python -m shop.seed
```

**Destructive:** the seed drops/recreates and reloads the eleven shop tables on
primary and shadow. Existing demo orders/admin changes are lost. Shared names
such as `orders` conflict with the synthetic TPC-H fixture and dependent objects;
use separate databases or plan an explicit reload. Do not seed simply to browse
an already populated app.

Optional research fixture loaders also replace their own data:

```powershell
uv run python benchmarks/join_crossover/setup.py --preset medium --seed 42
uv run python benchmarks/scan_selectivity/setup.py --rows 1000000
```

These scripts load primary/shadow. Preserve current fixture/evidence state and
request permission before rerunning them. Product display names live in JSONB
`metadata`, not a `products.name` column.

## Optional controller and replay

To inspect opt-in trusted analytics execution:

```powershell
$env:SHOP_ADAPTIVE = "1"
uv run uvicorn shop.app:create_app --factory --host 127.0.0.1 --port 8000 --loop "asyncio:SelectorEventLoop"
```

See [architecture](architecture.md#known-telemetry-wiring-limitation): the
background query-registry mapping has a known limitation. This flag is not a
claim of learned/automatic optimization success.

```powershell
uv run python -m experiments.controller_replay --repetitions 20 --output experiments/results/controller-replay/my-new-run.json
uv run python -m adaptivedb run
```

Standalone controller registers no executable queries by default. It does not
replay arbitrary normalized telemetry SQL. Replay explicitly submits trusted
fixtures and is not a controlled native/adaptive performance comparison.
Do not use untrusted SQL/functions as fixtures.

In this working tree, importing `adaptivedb` selects
`WindowsSelectorEventLoopPolicy` on Windows (`adaptivedb/__init__.py`); the
standalone CLI relies on that package initialization. The frontend command
keeps its explicit loop flag. Do not assume plain `asyncio.run()` independently
selects the required Windows loop.

Optional dashboard:

```powershell
uv run streamlit run analysis/dashboard.py --server.port 8501
```

## Tests and lint

```powershell
uv run pytest tests/unit -q
uv run pytest tests/integration -q
```

Unit tests are Dockerless. Integration tests require running PostgreSQL and some
existing fixtures, but the added read-only checks do not reload datasets.
Latest combined unit/integration source verification:170 passed.

```powershell
uv run pytest tests/shop -q
```

**Shop tests reseed/reset demo and join fixtures on both databases.** Ask before
running them against valued local data. Last full run:30 passed. No need to run
them merely to inspect documentation or the frontend.

Repository lint:

```powershell
uv run ruff check adaptivedb/ shop/ tests/ experiments/ analysis/
```

There is inherited repository-wide lint debt; this is not claimed clean.
Experiment-scoped Ruff checks passed; commands/protocols are in
[experiments](experiments.md). Do not use blanket auto-fixes as a documentation task.

## Troubleshooting

- **Windows async/pool hangs:** use the explicit SelectorEventLoop startup
  command; do not run psycopg async with ProactorEventLoop.
- **Port8000 occupied:** use the existing server or choose a new port; do not kill
  an unidentified process.
- **Missing tables:** confirm the intended fixture/database before seeding.
- **pg_stat_statements missing:** inspect Compose preload/config/logs. Core
  telemetry needs the extension; direct fixture replay is a different path.
- **Shadow connection refused:** check health and SHADOW_POSTGRES settings/5433.
- **No opportunities:** default gate thresholds include500 ms and5 queries/min;
  cheap queries may be correctly skipped. The registration mismatch can also
  block background matching; do not lower safety thresholds to force a demo.
- **Hash mismatch with equal rows:** ordering may differ; preserve the failure.
  Use the separately versioned deterministic experiment fixtures, not a weakened
  checker.
- **Interrupted benchmark:** keep host/Docker awake and idle. Preserve partial
  output; do not remove outliers or silently restart a frozen experiment.
- **No local results after clone:** raw runs are intentionally gitignored.

No benchmark should run while browsing/writing demo data, seeding, testing or
running background adaptation. Keep experiment fixtures and cost boundaries
explicit.
