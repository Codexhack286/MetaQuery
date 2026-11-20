# MetaQuery 🧠⚡

> Pre-consolidation README preserved 2026-11-20. Some ML/support/novelty claims
> below were design intent. Use the [current project README](../../../README.md).

> **Risk-aware autonomous optimization of data infrastructure, demonstrated on a live store**

MetaQuery has two layers:

- **AdaptiveDB** (research module, `adaptivedb/`) — an ML-driven, risk-aware meta-optimizer that operates as an **asynchronous control loop** alongside a standard DBMS. It does **not** replace the native query optimizer. Instead, it learns *when* optimization is worth performing, *which* optimization layer to target, validates candidates in a shadow path, and promotes only changes whose net downstream benefit exceeds their optimization overhead.
- **AdaptiveShop** (application layer, `shop/`) — a full-featured e-commerce web app on normalized PostgreSQL that gives the optimizer realistic transactional and analytical workloads to observe (see [AdaptiveShop](#adaptiveshop)).

```
Application SQL
       │
       ▼
┌─────────────────────┐
│  Native DBMS Path   │  ← Fast path: always runs natively
│  (PostgreSQL 17)   │
└────────┬────────────┘
         │ Telemetry
         ▼
┌────────────────────────────────────────────┐
│        Adaptive Intelligence Plane         │
│  1. Workload / Drift Detector              │
│  2. Optimization Opportunity Gate          │  ← Core novelty
│  3. Learned Cost / Benefit Estimator       │
│  4. Candidate Search (hints / config)      │
│  5. Constraint & Safety Checker            │
│  6. Shadow / Sandbox Validator             │
│  7. Promotion / Rollback Controller        │
└────────────────────┬───────────────────────┘
                     │ Validated policy changes
                     ▼
         Optimization Knowledge Base
```

---

## Research Hypothesis

**H1**: An adaptive meta-optimizer can achieve higher *net* end-to-end performance than a static or always-on learned optimizer by selecting only high-value optimization opportunities and accounting explicitly for optimization overhead, workload drift, and uncertainty.

**Core decision chain**:
```
Optimize now? → Which layer? → What candidate? → Is it safe? → Net benefit positive? → Promote / Reject
```

---

## Quick Start

For the optional in-process analytics controller, policy lifecycle, and replay
command, see [controller implementation](docs/controller_implementation.md).

### Prerequisites
- Docker & Docker Compose
- Python 3.11+
- `make`

### 1. Clone and configure
```bash
cp .env.example .env
# Edit .env for your settings
```

### 2. Start the infrastructure
```bash
make up
```
This brings up PostgreSQL (primary), PostgreSQL (shadow), Prometheus, and Grafana.

### 3. Install Python dependencies
```bash
make install
```

### 4. Load a benchmark workload
```bash
make load-tpch       # TPC-H scale factor 1
make check-job       # Check externally downloaded Join Order Benchmark data
```

### 5. Run the AdaptiveDB controller
```bash
make run
```

### 6. Open the dashboard
```bash
make dashboard       # Streamlit on http://localhost:8501
```

### 7. Run experiments
```bash
make experiment CONFIG=experiments/configs/baseline.yaml
```

---

## AdaptiveShop

AdaptiveShop is a demo e-commerce web app (FastAPI + Jinja2) that runs against the primary PostgreSQL database and showcases the AdaptiveDB full-loop optimization on a shadow-only demo page. Design spec: [`docs/superpowers/specs/2026-09-23-adaptiveshop-design.md`](docs/superpowers/specs/2026-09-23-adaptiveshop-design.md).

```bash
make shop-seed   # Seed deterministic demo data into primary + shadow
make shop-run    # Run the web app on http://localhost:8000
```

(On Windows the run target forces `asyncio:SelectorEventLoop` via `--loop`, which psycopg async requires; without it startup hangs.)

Pages: `/products` catalog with search + category filter, `/products/{id}` detail with stock and reviews, `/cart` + transactional checkout, `/orders` history, `/customers` / `/admin/products` / `/inventory` / `/reviews` admin CRUD, `/analytics` (6 analytics queries with Chart.js charts), `/optimize` full-loop demo.

The `/optimize` page is display-only: it runs candidate hint sets through `ShadowExecutor`/`CorrectnessChecker` on the shadow DB with `SET LOCAL` and renders a display-only candidate verdict without writing to primary or persisting any policy. Besides the shop queries it also offers the `join_selective`/`join_broad` research-fixture queries (load them with `uv run python benchmarks/join_crossover/setup.py --preset medium --seed 42` on both DBs).

`/metrics` exposes Prometheus counters (`shop_orders_placed_total`, `shop_checkout_failures_total`, `shop_optimize_runs_total`, request counts/latency) — the existing `monitoring/prometheus.yml` job already scrapes `:8000/metrics`.

---

## Project Structure

```
MetaQuery/
├── adaptivedb/              # Core Python package
│   ├── telemetry/           # Query + system telemetry collection
│   ├── detector/            # Workload classification & drift detection
│   ├── opportunity/         # Optimization opportunity gate
│   ├── cost_model/          # Learned relative benefit estimator
│   ├── candidate_search/    # Hint / config candidate search
│   ├── validator/           # Shadow execution & correctness checks
│   ├── controller/          # Promotion & rollback management
│   ├── knowledge_base/      # Policy / condition store
│   └── orchestrator.py      # Async main control loop
├── benchmarks/              # JOB, TPC-H, TPC-DS, dynamic traces (+ adaptiveshop schema/queries)
├── experiments/             # Reproducible experiment runner + baselines
├── analysis/                # Metrics, plots, Streamlit dashboard
├── scripts/                 # Setup & utility scripts
├── shop/                    # AdaptiveShop FastAPI app (routers, services, templates, seed)
├── tests/                   # Unit, integration, and shop tests
└── docs/                    # Architecture, setup, experiments
```

---

## Benchmarks Supported

| Benchmark | Use |
|---|---|
| JOB / IMDB | Classic join-order benchmark |
| JOB-Complex | Realistic SQL complexity (AIDB@VLDB 2025) |
| TPC-H | Controlled analytical workloads |
| TPC-DS | Broad decision-support workloads |
| Dynamic traces | Custom workload drift & skew injection |

### Reproducible wrap-up benchmark

JOB/IMDB is the primary official benchmark because it directly exercises the
join-order and plan-divergence hypothesis. JOB data is external and is not
committed to this repository. After loading the canonical dataset into the
shadow database, run:

```bash
uv run python benchmarks/job/setup.py --check
uv run python experiments/job_sweep.py --trials 5 --seed 42
```

The sweep interleaves native and candidate arms, uses transaction-local
settings, records plan hashes and medians, and rejects any arm whose rows or
result hash differs from native. Results are written under the gitignored
`experiments/results/job-sweep/` directory.

AdaptiveShop remains the application demonstration. Its schema and ER mapping
are unchanged; use `make shop-seed`, `make shop-run`, and the existing
`experiments/shop_sweep.py` workflow. Promotion diversity must be reported
from observed data; the benchmark does not force or fabricate multiple
promotion types.

---

## Key Metrics

- **Net speedup** — speedup *after* counting all optimization overhead
- **Optimization overhead** — CPU/time used by controller, model, search, validation
- **Optimization hit rate** — fraction of promoted changes yielding positive gain
- **Regret** — gap between chosen action and best available action
- **Adaptation time** — queries/time to recover after workload shift
- **Regression severity** — worst-case slowdown from a bad decision

---

## References

See [`prd.md`](prd.md) for the full project review, literature landscape, and publication strategy.

---

## SDG Alignment

AdaptiveDB targets **SDG 9.4** — improving digital infrastructure to be more resource-efficient:
*Same workload → lower CPU/memory/network → higher throughput per unit infrastructure*

---

## License

MIT — see `LICENSE` for details.
