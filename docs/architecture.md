# MetaQuery architecture

**Current working-tree implementation, 2026-11-20.**
Research conclusions: [research context](research_context.md).
Results: [experiments](experiments.md). Commands: [setup](setup.md).
Some implementation remains uncommitted; this describes inspected code, not a
released deployment.

## Layers and execution paths

```text
AdaptiveShop / trusted fixture SQL
    -> primary PostgreSQL 17
       -> native planner, normally no policy
       -> optional exact-query SET LOCAL policy through attributed analytics path

Telemetry -> workload/drift detector -> rule-based opportunity gate
    -> bounded rotating hint portfolio -> heuristic screening
    -> repeated read-only shadow validation -> correctness + effect + amortization
    -> in-memory policy and knowledge-base record / rejection
```

PostgreSQL still chooses/executes a plan under any supplied configuration.
There is no replacement optimizer, trained admission gate or evaluated multi-engine
system. The `gate.py` ML branch and model training methods remain unimplemented.

## Component map

| Location | Current responsibility |
|---|---|
| `adaptivedb/telemetry/` | pg_stat_statements snapshots, frequency deltas, psutil metrics |
| `adaptivedb/detector/` | Heuristic workload classification and drift signals |
| `adaptivedb/opportunity/` | Rule-based gate and recurrence-aware estimated net calculation |
| `adaptivedb/cost_model/` | Plan feature extraction; heuristic benefit predictor, not a trained model |
| `adaptivedb/candidate_search/catalogue.py` | Shared 26-entry catalogue: 25 configurations + native reference |
| `adaptivedb/candidate_search/hint_searcher.py` | Per-pattern rotation across families/configurations; bounded portfolio |
| `adaptivedb/validator/` | Read-only paired execution, exact counts, hashes and structural plan identity |
| `adaptivedb/controller/` | Exact-query expiring policies, attributed primary reads, regression heuristic |
| `adaptivedb/knowledge_base/` | SQLite records of outcomes/conditions; not automatic active-policy recovery |
| `adaptivedb/orchestrator.py` | Warm/deep loops, trusted registry, screening, repeated confirmation |
| `shop/` | FastAPI/Jinja2 application, transactions, analytics and display-only optimize page |
| `experiments/` | Historical sweeps, full-cost A+B and Plan D feasibility protocols |
| `analysis/` | Metrics/plots and optional Streamlit dashboard |

## Runtime loops

Default warm interval10 seconds and deep interval60 seconds are configurable.

The warm loop collects telemetry, classifies workload and detects drift. Drift
marks knowledge stale and expires active policies. It does not infer policy
regressions from unattributed aggregate averages.

The deep loop:

1. Collects telemetry and applies frequency/latency gating.
2. Resolves only explicitly registered executable SQL; never directly replays
   normalized pg_stat_statements text.
3. Generates a rotating family-diverse portfolio, default size8.
4. Screens with recurrence-aware **heuristic** predictions.
5. Confirms up to3 candidates, with3 paired repetitions each by default.
6. Requires every repetition to pass correctness and stable native evidence.
7. Picks the largest measured saving, charges elapsed search/ranking/all
   validations including failures, and tests positive projected net.
8. Promotes only with correctness and effect threshold, otherwise rejects.

Default production reference recurrence is20, distinct from experiments whose
frozen protocols use100. The predictor still assigns placeholder estimates;
portfolio rotation is not learned ranking or calibrated uncertainty.
Persistence/future application overhead is outside that decision timer and must
be reported separately in end-to-end economics.

### Known telemetry wiring limitation

Current registered SQL and pg_stat_statements pattern IDs do not consistently
normalize semicolons/literal placeholders the same way. A live check matched
none of the six shop analytics patterns; stripping semicolons restored four,
with two still differing in placeholders. Consequently the opt-in background
loop cannot be claimed to adapt automatically to those queries.

Replay directly submits trusted opportunities and bypasses this mapping.
Its success is not evidence that production telemetry-driven promotion works.

## Validation and correctness

Production shadow validation uses one repeatable-read read-only transaction
for native/candidate evidence, bound parameters for both EXPLAIN and result
execution, statement/async timeouts and transaction-local settings.
Actual fetched result length, not only EXPLAIN root Actual Rows, supplies counts.
The checker requires exact counts and nonempty matching SHA-256 hashes.

Hashing is order-sensitive. Unordered GROUP BY output can be semantically equal
as a multiset yet fail conservatively. The Plan D v2 **experiment** orders
fixtures and breaks LIMIT ties; the checker and live shop SQL were not relaxed.
Read-only SQL is not a security sandbox for arbitrary functions/external effects.

Structural hashes include node/join/strategy/index/relation/alias, sort/group
keys, parallel awareness/workers planned, predicates, subplans and child trees.
Equal hashes still do not prove identical memory use or execution time.

## Promotion, execution and rollback

- Policies carry exact executable SQL/bound-parameter identity. Pattern-level
  normalization alone cannot authorize applying a different query's policy.
- Primary attributed reads use a read-only transaction and `SET LOCAL`, not
  ALTER SYSTEM, ALTER ROLE or globally persistent settings.
- Policies expire after default600 seconds (`CONTROLLER_POLICY_TTL_SEC`).
  Mismatched/expired policies execute natively.
- Explicit `invalidate_all(reason)` expires policies after schema/data/statistics
  changes. Automatic schema-change detection and restart recovery are absent.
- Runtime observations retain policy IDs; the first hinted primary client
  execution establishes its reference latency.
- Three consecutive observations >10% above that reference trigger rollback;
  a healthy observation resets the counter. Count is configurable with
  `CONTROLLER_ROLLBACK_CONSECUTIVE_OBSERVATIONS`.

This rollback rule detects later regression against the policy's own first
sample. It does **not** prove an initial advantage over an unhinted primary
control, provide confidence/SLA guarantees, or price resource contention.

## AdaptiveShop frontend

Default: no background optimizer. Pool lifecycle is managed through FastAPI
lifespan; Windows uses SelectorEventLoop.

- Catalog, search, product details, stock/reviews and session cart.
- Checkout remains one atomic transaction across orders, order items, inventory,
  totals and payments. Insufficient stock aborts the transaction.
- Admin routes manage customers/products/inventory/reviews.
- `/analytics` uses the six existing app queries; optional `SHOP_ADAPTIVE=1`
  routes these trusted reads through the attributed policy controller.
- `/optimize` uses shared candidate configurations on **shadow only**.
  Repeated medians, an effect/noise heuristic and candidate-local net/break-even
  are shown as `DISPLAY CANDIDATE`, never persisted promotion.
- `/metrics` exposes request/order/checkout/optimization metrics.

The optimize page is not an end-to-end benchmark: it charges per-candidate
validation rather than full catalogue acquisition in its displayed candidate net.
Its native/candidate pairing order and plan filtering also differ from the
controlled A+B/Plan D experiments.

Opt-in analytics does not change storefront, checkout or admin write paths.
The shop schema/ER model is unchanged. Shared-host shadow execution can compete
for CPU/RAM/I/O; "shadow-only" does not mean zero production resource impact.

## Verification and limitations

Latest experiment-related source gate: 131 unit/integration tests passed.
Prior full Docker-backed shop run: 30 passed, with one Starlette/httpx deprecation
warning. An opt-in smoke verified startup, six analytics observations, page HTTP
200s and clean shutdown—not automatic promotion.

No full synchronization service, trained model, uncertainty-certified selection,
cross-engine optimizer, formal semantic equivalence proof, host-wide work_mem
budget or production resource-cost model is implemented. `work_mem` applies per
operator/worker, not as a global process memory cap.

The known registration mismatch, heuristic estimator and single-sample rollback
reference must remain visible in any demo or report.
