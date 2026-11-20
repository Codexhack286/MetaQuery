# Setup Guide

> Pre-consolidation setup snapshot, preserved 2026-11-20. Use
> [current setup](../../setup.md), especially for Windows and destructive seed warnings.

## Prerequisites

| Tool | Version | Install |
|---|---|---|
| Python | 3.11+ | https://python.org |
| Docker Desktop | Latest | https://docker.com |
| Git | Any | https://git-scm.com |

## Step 1: Configure Environment

```bash
cp .env.example .env
# Edit .env if needed (defaults work for local development)
```

## Step 2: Start Infrastructure

```bash
docker compose up -d
```

Wait ~10s for PostgreSQL to initialize. Verify:

```bash
docker compose ps
# All services should show "healthy" or "running"
```

Access:
- **Grafana**: http://localhost:3000 (admin/admin)
- **Prometheus**: http://localhost:9090

## Step 3: Install Python Package

```bash
pip install -e ".[dev]"
```

Verify:
```bash
python -c "import adaptivedb; print(adaptivedb.__version__)"
```

## Step 4: Initialize Data Directories

```bash
make init-dirs
```

## Step 5: Load a Benchmark

### JOB / IMDB
```bash
# Download and load the canonical JOB/IMDB data as described in docs/benchmark_guide.md
uv run python benchmarks/job/setup.py --check
```

### TPC-H (scale factor 1)
```bash
python benchmarks/tpch/setup.py --scale 1
```

## Step 6: Run Unit Tests

```bash
make test-unit
```

All unit tests should pass without Docker services.

## Step 7: Start AdaptiveDB

```bash
make run
```

The controller starts both the warm loop (10s) and deep loop (60s).

## Step 8: Open the Dashboard

```bash
make dashboard
```

Open http://localhost:8501

## Step 9: Run AdaptiveShop (optional demo app)

```bash
make shop-seed    # Deterministic demo data into primary + shadow (12 categories, 120 products, 200 customers, ~1300 orders)
make shop-run     # Web app on http://localhost:8000
make test-shop    # Shop test suite (requires Docker services)
```

Pages: `/products` catalog, product detail, `/cart` + checkout, `/orders`, admin CRUD (`/customers`, `/admin/products`, `/inventory`, `/reviews`), `/analytics` charts, `/optimize` shadow-only optimization demo.

Notes:
- Seeding truncate-and-loads the 11 shop tables on both databases; re-run it for a clean demo (placed demo orders are wiped). It displaces a TPC-H `orders` table if one is loaded — reload TPC-H afterwards if needed.
- Product display names live in the `metadata` JSONB column (`products` has no name column).

---

## Troubleshooting

### pg_stat_statements not found
Ensure PostgreSQL started with `shared_preload_libraries=pg_stat_statements`.
Check `docker compose logs postgres`.

### Shadow DB connection refused
Shadow DB runs on port 5433. Check `.env` for `SHADOW_POSTGRES_PORT`.

### Shop pages return 500 on Windows
`psycopg` async requires `SelectorEventLoop`; Windows defaults to `ProactorEventLoop`. Always start the shop via `make shop-run` (passes `--loop "asyncio:SelectorEventLoop"`). The symptom in server logs is `Psycopg cannot use the 'ProactorEventLoop'` followed by `PoolTimeout`.

### No opportunities detected
The rule-based gate requires queries above `GATE_LATENCY_THRESHOLD_MS` (default 500ms)
and `GATE_FREQUENCY_THRESHOLD` (default 5 q/min). Load a benchmark workload first.
