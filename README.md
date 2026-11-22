# MetaQuery

**A PostgreSQL optimization-economics research prototype with a working shop demo.**

- **AdaptiveDB** (`adaptivedb/`) observes workloads, explores bounded PostgreSQL
  configurations and validates candidates on a shadow database.
- **AdaptiveShop** (`shop/`) is a FastAPI/Jinja2 e-commerce application with
  transactional checkout, admin operations, analytics and a shadow-only demo.

PostgreSQL remains the planner/executor. The research question is **when recurring
savings justify the cost of finding and validating an improvement**.

## Current result

Candidate-level latency improvements are real on selected controlled workloads.
**Broad end-to-end superiority over native PostgreSQL is not demonstrated.**

- A+B: five independent process blocks, 62,500 correct fresh executions; searching
  methods lost against native in the equal-query mixture at every declared horizon.
- Plan D ordered v2: eleven queries, 11,000 correct fresh executions; no profitable
  accepted groups at H=100, so the learned-gate stage stopped before fitting.
- Official JOB native diagnostic: 112 of 113 queries completed, one timed out
  at 30 seconds. No candidate comparison has run on JOB yet.
- The controller estimator is heuristic and its ML gate is a stub. No trained
  model benefit, official JOB optimization gain or production-ready autonomy is claimed.

See [experiment evidence](docs/experiments.md) and
[research context](docs/research_context.md) for cost boundaries and limitations.

## Open the frontend

From the repository root with Docker/uv installed and existing shop data:

```powershell
uv sync --extra dev
docker compose up -d
$env:SHOP_ADAPTIVE = "0"
uv run uvicorn shop.app:create_app --factory --host 127.0.0.1 --port 8000 --loop "asyncio:SelectorEventLoop"
```

Open **http://localhost:8000**. On Unix, omit the PowerShell environment line
and use `SHOP_ADAPTIVE=0` before `uv run uvicorn`; the custom Windows loop flag is
not required there. See [setup](docs/setup.md) for `.env`, initialization and
platform instructions.

Do not seed an already populated database to inspect the frontend.
`uv run python -m shop.seed` drops/reloads demo tables on primary/shadow and
can conflict with other fixtures. Use it only when initializing/resetting data
is intended.

Main pages: `/products`, `/cart`, `/orders`, admin CRUD, `/analytics`,
`/optimize`, `/metrics`. `/optimize` is display-only, not persisted promotion.
The optional background controller is disabled for ordinary frontend inspection.

## Documentation

Start at [docs/README.md](docs/README.md):

| Canonical guide | Contents |
|---|---|
| [Setup](docs/setup.md) | Frontend, Docker, tests, optional controller, destructive-operation warnings |
| [Architecture](docs/architecture.md) | Actual implementation and unresolved runtime limitations |
| [Research context](docs/research_context.md) | Claims, cost model, prior art and optional backlog |
| [Experiments](docs/experiments.md) | Results, protocol distinctions, commands and artifacts |
| [Research log](docs/research_log.md) | Preserved session history |
| [Architecture, evidence, and future opportunity](docs/MetaQuery_Architecture_Evidence_and_Future_Opportunity.md) | Detailed system architecture, benchmark interpretation and future-project opportunities |

Overlapping old guides now point to these canonical documents.
[Archived sources](docs/archive/README.md), dated plans and original proposals
are history, not current implementation claims.

## Repository areas

`adaptivedb/` research runtime; `shop/` application; `benchmarks/` fixtures/loaders;
`experiments/` runners and gitignored local results; `analysis/` reports/dashboard;
`monitoring/` services; `tests/` unit/integration/shop; `docs/` guidance/history.
This documentation consolidation does not restructure the source folders.

## Verification and evidence

```powershell
uv run pytest tests/unit -q
uv run pytest tests/integration -q
```

Latest combined unit/integration source gate: **170 passed**. Prior full shop
suite:30 passed; it reseeds data and needs care. New experiment-scoped Ruff is
clean; repository-wide lint has inherited debt.

Raw evidence under `experiments/results/` is local/gitignored. Historical sweeps
and synthetic TPC-H-compatible data are not official benchmark compliance.
The final Plan D result is a feasibility stop, not a trained-model failure.

License declaration: MIT in `pyproject.toml`. No energy/resource savings or
publication novelty follows from the current elapsed-time experiments.
