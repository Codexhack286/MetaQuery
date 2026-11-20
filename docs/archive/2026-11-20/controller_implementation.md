# Controller implementation — 2026-11-17

> Archived implementation note, consolidated 2026-11-20. Its pending-test status
> is historical. See [current architecture](../../architecture.md).

## Running the application integration

With primary and shadow loaded with matching fixtures, start the shop with
`SHOP_ADAPTIVE=1`. In PowerShell:

```powershell
$env:SHOP_ADAPTIVE = "1"
uv run uvicorn shop.app:create_app --factory --port 8000 --loop "asyncio:SelectorEventLoop"
```

This starts an in-process optimizer and registers only the six trusted analytics
queries. The analytics route executes through its promotion controller. Storefront,
checkout, and admin operations retain their existing path. The `/optimize` page
remains display-only. Leaving the flag unset retains the existing shop behavior.
The standalone controller has no registered queries by default and therefore
does not execute SQL taken directly from pg_stat_statements.

## Replay

```powershell
uv run python -m experiments.controller_replay --repetitions 20
```

The runner reads the existing shop analytics JSON; `--queries` accepts another
trusted fixture list with `query_id`, `sql`, and optional `parameters` fields.
Use psycopg `%s` placeholders with a parameters list. Do not supply untrusted SQL.
It runs native observations, submits each fixture to the actual controller's
screen/search/validation/promotion path, and records subsequent attributed
executions. Output defaults to
`experiments/results/controller-replay/results.json`. Each query checkpoints its
observations, candidate validation aggregates, decision cost, and policy evidence.
No dataset loading or promotion is forced. This runner explicitly submits
opportunities; it is not a production-telemetry gate benchmark or a statistically
controlled native/adaptive comparison.

## Implemented behavior

- Candidate search rotates families each round and configurations each complete
  family cycle. Tied heuristic predictions no longer permanently restrict the
  three-candidate validation budget to the first families.
- Screening includes the configured future repetition horizon. Positive predicted
  latency deltas cannot be treated as savings. Predictions remain heuristics.
- Confirmation requires repeated correctness, the existing measured speedup
  threshold, and positive amortized savings after elapsed search/ranking/validation
  wall time, including failed candidates. Persistence and future execution costs
  are outside that decision cost; report them separately in end-to-end experiments.
- Baseline and candidate validation share one repeatable-read, read-only shadow
  transaction. Results are counted from fetched rows; hashes must be nonempty and
  match exactly. Parameters bind in both EXPLAIN and result execution.
- Local planner settings and server statement timeouts are transaction-scoped.
  Results are order-sensitive, intentionally conservative for unordered queries.
- Promotion stores exact SQL/parameter identity, shadow evidence and expiry.
  Mismatched or expired policies execute natively. Default lifetime is 600 seconds,
  configured with `CONTROLLER_POLICY_TTL_SEC`.
- Attributed primary executions establish their own first-sample client latency
  reference, avoiding comparison against shadow EXPLAIN server timing. Three
  consecutive observations over 10% above that reference trigger rollback;
  healthy observations reset the counter. Configure the count with
  `CONTROLLER_ROLLBACK_CONSECUTIVE_OBSERVATIONS`. This is a regression heuristic,
  not proof that the selected policy beats native execution on primary.
- Drift expires active policies. Call `invalidate_all(reason)` after explicit
  schema, statistics, or dataset changes; automatic schema-change detection and
  restart recovery of active policies are not implemented. TTL bounds stale reuse.

## Validation status and remaining research

Targeted Ruff checks pass. Direct non-I/O coroutine checks verified rotation
coverage across all 26 configurations, recurrence economics and missing-hash
rejection.
Additional direct checks passed for policy expiry, parameter identity, healthy
counter reset, and consecutive rollback. The new controller regression functions
also passed when executed directly without an event loop. Full pytest and database-backed checks remain unverified in this
environment: asyncio-backed runs stall and the shadow port was unreachable.
No new performance numbers or promotions are claimed.

Before making research claims, run unit and integration suites, then repeat
the workload comparisons described in the project research plan. Preserve
negative results. Learned models, held-out policy evaluation, automated benchmark
comparison matrices, full per-trial raw-plan archives, primary/shadow synchronization,
confidence-based winner confirmation, and resource accounting remain later work.
Read-only execution is not a general sandbox for SQL functions or external effects;
only trusted fixtures are supported.
