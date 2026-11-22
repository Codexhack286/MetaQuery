# MetaQuery / AdaptiveDB Research Log

> Historical session record: earlier "current", readiness and pending-work
> statements apply to their dated session, not the final system.
> Canonical current guides: [research context](research_context.md),
> [experiments](experiments.md), [architecture](architecture.md), [setup](setup.md).
> Final Plan D v2 stopped before fitting; older gross-speedup flags do not
> authorize profitability-model training. Source snapshots are preserved in
> [the documentation archive](archive/README.md).

This document records implementation decisions, environments, experimental methodology, measured results, and limitations for future research-paper writing. It is intentionally chronological and evidence-oriented. Update it after each substantive experiment or architecture change.

## 2026-11-22: JOB-Complex candidate pilot

The public JOB-Complex repository was pinned locally at revision
`3c02814a0374072825caba67c8cd909c80c4a5e4`. Its SQL file contained exactly
30 unique statements. A native three-repetition pilot against the isolated
official JOB primary completed 28 queries; native PostgreSQL hit the 30-second
statement timeout on queries `5` and `12`.

A bounded seven-arm candidate sweep evaluated native timeouts `5` and `12`
plus slow native query `23`, with three repetitions per arm. Query `23`
native median was 14.785 ms. Correctness-matching candidates were:

- merge-only: 9.434 ms, 5.351 ms saving;
- index-only: 2.074 ms, 12.710 ms saving;
- seq-only: 1.514 ms, 13.270 ms saving;
- work_mem 256 MB: 1.453 ms, 13.332 ms saving;
- random_page_cost 1.1: 1.426 ms, 13.359 ms saving.

Candidate row counts and result hashes matched native for these arms. Query
`12` had no native median because all native trials timed out, so its candidate
times cannot be presented as native-vs-candidate savings. Hash-only and
nested-only did not establish a win in this subset.

This is a 3-query candidate pilot, not a promotion or whole-workload result.
It identifies JOB-Complex as a promising next benchmark for a frozen,
held-out candidate/profitability protocol.

The complete r3 candidate sweep then covered all 30 queries and seven arms
with three repetitions. It produced 210 arm evaluations and 192
correctness-verified arms. Sixty-four correct positive arm/query pairs occurred
across 14 queries. Native trials had at least one timeout for queries `11`,
`12`, and `22`.

Hash-only had the largest positive-query count (13). The strongest single
observation was `22 + hash-only`: native median 20.092 s, candidate median
0.970 s, paired saving 19.122 s. This is candidate-only evidence without
process replication, held-out confirmation, or complete search-cost accounting.

## 2026-11-22: TPC-DS scale-1 held-out confirmation

TPC-DS scale 1 was generated with DuckDB and loaded identically into isolated
PostgreSQL primary and shadow databases. Ten official-query templates and
seven candidate arms were measured in a candidate pilot. Query 95 hash-only
showed 9.092 s median paired saving.

Five fresh balanced held-out pairs were then run. Savings were 9.137 s,
8.918 s, 9.015 s, 9.110 s and 9.181 s; median saving was 9.110 s. All five
pairs matched exact row counts and result hashes and changed the structural
plan hash.

This establishes a strong candidate promotion opportunity, not an accepted
policy. Full three-repetition confirmation, search/validation overhead,
amortization and process replication remain required.

## 2026-11-22: TPC-H-compatible negative control

The existing synthetic TPC-H-compatible generator was loaded at scale 10
(30,000 orders and 150,000 lineitems). It is not an official TPC-H dbgen
dataset. Three queries were run with five trials per arm on the shadow database.
All candidates matched native rows and result hashes.

For `revenue_by_nation`, default and hash-only were 2.553 ms and 2.074 ms
faster but retained the native plan hash. `customer_orders` hash-only saved
0.940 ms without plan divergence, and `part_supplier` seq-only saved 0.158 ms
without plan divergence. Merge-only, nested-only, index-only, and bitmap-only
diverged where tested but were slower.

There were no divergent-correct candidate wins. This run is a negative control
for promotion diversity, not evidence of a TPC-H full-workload MetaQuery win.

## 2026-11-08: Wrap-up benchmark pass

The repository was cleaned without changing the AdaptiveShop schema or ER
mapping. A new randomized JOB/IMDB sweep was added, but the canonical external
dataset was not present locally, so no JOB numbers were fabricated.

The existing AdaptiveShop sweep was run with five interleaved trials per arm
after reseeding both databases. All six queries and candidate arms passed row
and result-hash checks. Candidate-level examples included `hash_only` on
`customer_spending` (0.324 ms median versus 0.369 ms native) and
`inventory_turnover` (0.655 ms versus 0.780 ms native). These are not
promotions because `shop_sweep.py` is a candidate measurement tool.

The scale-1 TPC-H-compatible fixture was run through the existing three-query
runner: native total 48.376 ms, heuristic total 47.524 ms, 1.76% net
speedup, zero gated queries, and zero promotions. The fixture is synthetic and
must not be described as the official TPC-H distribution. Official JOB/IMDB
execution is the remaining benchmark step after external data loading.

## 2026-11-01: Family-aware confirmation architecture

The production deep loop was changed from “estimate all, validate one” to a
bounded family-aware portfolio. Search now returns at most eight catalogue
entries and caps each planner family at one entry, while retaining the native
baseline arm. The orchestrator estimates that portfolio, repeatedly validates
the top three candidates (three repetitions by default), aggregates native and
candidate latency by median, and requires every repetition to pass the existing
correctness checker.

Promotion still uses the existing measured-speedup gate and now also requires
positive net benefit after summed validation overhead over a configurable
20-repetition horizon. Native baseline row counts and result hashes must remain
stable across repetitions. No AdaptiveDB correctness or promotion threshold was
loosened, and the historical seven-arm experiment templates were not changed.
This is an architectural control change, not a claim of a new positive
benchmark result; production outcomes require a fresh tagged workload run.

## 2026-09-02 to 2026-09-03: Initial Stabilization

### Project objective

AdaptiveDB is an external, asynchronous meta-optimizer for PostgreSQL. PostgreSQL remains the authority on the normal query fast path. AdaptiveDB observes workload behavior, decides whether optimization effort is worthwhile, searches bounded candidate settings, validates candidates on a shadow database, and promotes only safe candidates whose measured benefit justifies optimization cost.

The central research question is not whether ML can replace a query optimizer. That question is crowded in the literature. The intended contribution is risk-aware meta-optimization: deciding when to spend resources searching for an optimization and accounting for search, validation, uncertainty, workload drift, and regression cost.

### Initial implementation status

The repository began as a Phase 1 prototype with these components:

- Telemetry collection from `pg_stat_statements` and `psutil`.
- Heuristic workload classification.
- Sliding-window workload drift detection.
- Frequency and latency opportunity gating.
- Bounded PostgreSQL hint candidate generation.
- Shadow execution and correctness checking.
- Promotion and rollback models.
- SQLite knowledge-base persistence.
- Prometheus/Grafana monitoring scaffolding.
- Native and static-threshold experiment scaffolding.

### Stabilization fixes

The following defects were fixed before experimentation:

- Original executable SQL is retained separately from normalized query-pattern keys.
- Query frequency is calculated from `pg_stat_statements` counter deltas and elapsed collection time.
- PostgreSQL setting names are generated correctly, for example `enable_hashjoin` and `work_mem`.
- CLI configuration files are routed through the settings system.
- Candidate IDs are preserved through benefit estimation.
- `psutil` is declared as a runtime dependency.
- Windows selector event-loop compatibility was added for Psycopg async connections.
- Integration-test database names and passwords were aligned with Docker Compose.
- All deprecated `datetime.utcnow()` calls were replaced with timezone-aware UTC timestamps.

### Validation status after stabilization

- Full test suite: 25 tests passed before the experiment additions.
- Full test suite after experiment additions: 30 tests passed.
- Docker-backed integration tests passed for primary telemetry and shadow execution.
- Deprecation-warning-as-error test run passed.
- Changed experiment modules passed focused Ruff checks.

## Environment

### Host

- Operating system: Windows.
- Docker Desktop installed and running with WSL2 backend.
- Python: 3.12.13.
- Package/environment manager: `uv`.
- Test runner: pytest 9.1.1.
- Async test plugin: pytest-asyncio 1.4.0.

### Containers

Docker Compose services used during experiments:

- PostgreSQL primary: PostgreSQL 17, host port `5432`.
- PostgreSQL shadow: PostgreSQL 17, host port `5433`.
- Prometheus: host port `9090`.
- Grafana: host port `3000`.
- PostgreSQL exporter: host port `9187`.

Both PostgreSQL containers reported healthy during the experiments. The databases use the credentials configured in Docker Compose and the local test environment.

### Reproducibility commands

```powershell
docker compose up -d
docker compose ps
uv sync --extra dev
uv run pytest
```

The experiment tracking backend uses local SQLite at `mlruns/mlflow.db`. Experiment outputs under `experiments/results/` and MLflow runtime files are ignored by Git.

## System design under test

The implemented control flow is:

```text
Observe -> classify/drift-check -> opportunity gate -> candidate search
        -> cheap planner-cost filter -> shadow validation
        -> result-hash check -> measured benefit -> promote or reject
        -> warm-loop regression monitoring -> rollback if necessary
```

### Heuristic gate

A query is eligible for shadow validation when:

- Its latency exceeds the configured threshold.
- Its estimated frequency exceeds the configured threshold.
- Expected recurring savings exceed the configured minimum validation budget.

The expected-savings pre-check is intentionally conservative:

```text
native latency * repetitions * minimum benefit ratio
```

Candidates are not promoted from planner estimates alone. Promotion requires measured speedup, matching row counts, matching result hashes, and positive net benefit after validation cost.

### Candidate search

The current heuristic experiment evaluates a bounded set of PostgreSQL settings:

- No settings/default behavior.
- Hash joins enabled, nested loops and merge joins disabled.
- Sequential scans disabled and index scans enabled.

Before expensive shadow execution, PostgreSQL `EXPLAIN (FORMAT JSON)` estimated plan cost is used as a prefilter. Candidates that do not reduce estimated cost by at least 1 percent are skipped. Candidates that pass are still executed and validated on the shadow database.

### Correctness

Shadow validation records a SHA-256 hash of the returned rows. The correctness checker requires both row-count parity and result-hash equality. This is stronger than the original row-count-only check.

Current limitation: result hashing executes the query after `EXPLAIN ANALYZE`, which is suitable for the current read-only benchmark queries but needs explicit read-only enforcement before general production use.

## Experimental methodology

Each experiment runs three arms when configured:

1. Native PostgreSQL baseline.
2. Static threshold baseline.
3. Heuristic AdaptiveDB.

Measured query runs exclude configured warm-up runs. The heuristic arm performs one native observation, applies the opportunity gate, optionally evaluates candidates on the shadow database, and then runs the measured repetitions on the primary database. Validation overhead is included in heuristic end-to-end time.

Aggregate net speedup is calculated as:

```text
(baseline query time - system query time - optimization overhead)
/ baseline query time
```

The current static baseline includes threshold-decision overhead. It does not yet model all possible operational costs of a production policy controller.

The current workload is deterministic and synthetic. It is TPC-H-compatible in table naming and query shape, but it is not the official TPC-H generator or official scale factor data.

## Experiments and results

### Smoke experiment

Configuration: `experiments/configs/smoke.yaml`.

Purpose: verify the runner, MLflow tracking, primary connection, shadow connection, result writing, and summary generation without requiring benchmark data.

Result:

- Native and static arms completed.
- Heuristic arm completed.
- Both queries were too cheap for meaningful optimization.
- No candidates were promoted.
- The run is a plumbing validation, not a performance claim.

### TPC-H-compatible scale 1

Configuration: `experiments/configs/tpch.yaml`.

Fixture contents:

- 1,500 customers.
- 3,000 orders.
- 3,000 line items.
- 1,000 suppliers.
- 1,000 parts.

Initial result before increasing line-item density:

- Native total query time: `16.421 ms`.
- Static query time: `15.280 ms`.
- Heuristic query time: `16.437 ms`.
- Heuristic validation overhead: `65.462 ms`.
- Heuristic promotions: `0`.

Interpretation: optimization cost dominated the tiny workload. No optimization benefit was claimed.

### TPC-H-compatible scale 10, 20 repetitions

Configuration: `experiments/configs/tpch_stress.yaml` before the repetition increase.

Fixture contents at that point:

- 15,000 customers.
- 30,000 orders.
- 30,000 line items.
- 10,000 parts.
- 1,000 suppliers.

Result with one line item per order:

- Native total query time: `8,046.119 ms`.
- Static query time: `7,750.351 ms`.
- Static decision overhead: `78.159 ms`.
- Heuristic query time: `7,704.772 ms`.
- Heuristic validation overhead: `649.931 ms`.
- Heuristic end-to-end time: `8,354.703 ms`.
- Heuristic net speedup: `-3.84%`.
- Heuristic promotions: `0`.

Interpretation: recurring workload was large enough to trigger the gate, but validation overhead still outweighed candidate benefit.

### TPC-H-compatible scale 10, 100 repetitions and five line items per order

The fixture was changed to generate five line items per order to increase join cardinality. The stress configuration was changed to 100 measured repetitions and 3 warm-up runs.

Fixture contents:

- 15,000 customers.
- 30,000 orders.
- 150,000 line items.
- 10,000 parts.
- 1,000 suppliers.

Result before planner-cost filtering:

- Native total query time: `8,046.119 ms` in one run.
- Heuristic validation overhead: approximately `649.9 ms`.
- Heuristic promotions: `0`.
- Heuristic net speedup: `-3.84%`.

Result after planner-cost filtering:

- Native total query time: `7,872.256 ms`.
- Static query time: `7,560.067 ms`.
- Static decision overhead: `78.159 ms`.
- Heuristic query time: `7,711.927 ms`.
- Heuristic validation overhead: `34.194 ms`.
- Heuristic end-to-end time: `7,746.121 ms`.
- Heuristic net speedup: `+1.60%`.
- Heuristic promotions: `0`.
- Heuristic gated queries: `3`.

Interpretation: planner-cost filtering reduced validation overhead by approximately 95 percent. The positive net speedup is not an optimization win because no candidate was promoted; it is consistent with run-to-run execution variance. The defensible result is the overhead reduction and conservative rejection behavior.

## Current conclusions

Supported by current evidence:

- The end-to-end pipeline executes against real primary and shadow PostgreSQL containers.
- Result-hash validation catches same-cardinality, different-content results.
- A pre-validation expected-savings budget prevents unnecessary shadow work on cheap workloads.
- PostgreSQL planner-cost filtering substantially reduces candidate-validation overhead on the current fixture.
- The controller rejects candidates when measured benefit does not exceed safety and net-benefit thresholds.

Not yet demonstrated:

- A genuine promoted candidate with repeatable positive measured speedup.
- Superiority over PostgreSQL native optimization on a realistic benchmark.
- Superiority over a strong static policy after all overheads are included.
- Generalization across official TPC-H, JOB, TPC-DS, unseen query templates, or multiple hardware settings.
- Benefit from ML relative to the current heuristic.
- Production-safe integration with arbitrary application connection pools.

## Pending work

### Highest priority before ML

1. Add a workload/query that produces a repeatable plan difference under the candidate settings.
2. Repeat each arm across multiple trials and report uncertainty.
3. Add full static-policy overhead and warm-up accounting to all aggregate metrics.
4. Enforce read-only queries for the result-hash validation path.
5. Add policy application through an application connection pool or query wrapper.
6. Improve rollback observation windows and require multiple bad observations before rollback.
7. Use official benchmark data where possible, while retaining the synthetic fixture for fast CI.
8. Add workload drift and failure-injection experiments.

### ML phase

Only after the heuristic baseline produces trustworthy traces:

- Extract plan, workload, and resource features.
- Train a lightweight relative-benefit model.
- Calibrate uncertainty.
- Compare learned ranking against planner-cost filtering and fixed heuristics.
- Implement the ML opportunity gate as a decision about optimization effort, not merely plan quality.

## Implementation history

Important commits:

- `8191c70`: initial integration and telemetry setup fixes.
- `e9774cc`: heuristic validation and timestamp cleanup.
- `3e7202c`: heuristic experiment validation workflow.
- `fb2f0f1`: scalable TPC-H experiment workflow.
- `c5e4f70`: heuristic validation budget gate.
- `6a10843`: increased TPC-H workload realism.
- `e983541`: fair experiment measurements.
- `33e3de9`: planner-cost candidate filtering.

The latest committed state before this log update is expected to be clean and synchronized with `origin/main`; subsequent log-only edits should follow the project preference to remain uncommitted unless explicitly requested.

## 2026-09-03: Candidate Command and Planner Probe

### Finding

A live planner probe exposed that PostgreSQL memory settings require quoted values. The generated command `SET work_mem = 65536kB;` failed with a syntax error, while `SET work_mem = '65536kB';` executed successfully and reported `64MB`.

The candidate model and regression test were corrected accordingly.

### Planner-cost probe

The current scale-10, five-line-items-per-order fixture was checked with the available heuristic candidates. Hash-join settings matched the native estimated plan cost, forced index scans were worse, and disabling hash joins was worse. This explains why the heuristic has not produced a promotion yet: the current workload and candidate space do not show a repeatable estimated improvement.

### Interpretation

The next optimization change should improve candidate quality or workload construction, not lower the promotion threshold. A candidate should be promoted only after estimated improvement, full result equivalence, measured speedup, and positive net benefit all agree.

## 2026-09-03: Controlled Scan-Selectivity Challenge

### Workload

Added `benchmarks/scan_selectivity`, a deterministic 200,000-row table with an index on `status`. The generated distribution contains 200 `RARE` rows (0.1%), 9,800 `MEDIUM` rows (4.9%), 70,000 `COMMON` rows (35%), and 120,000 `OTHER` rows. The workload runs rare, medium, and common aggregation predicates.

### Result

The 100-repeat experiment completed successfully. Rare and medium queries were rejected by the expected-savings gate. The common query triggered candidate evaluation, but the available scan candidates produced the same plan signature or no lower estimated cost. No candidate was promoted.

### Interpretation

This challenge validated the new candidate-viability metadata and confirmed that the current scan knobs do not create plan divergence for this data distribution and PostgreSQL environment. The result is useful because it prevents claiming an optimization win from a candidate that never changed the plan. The next controlled workload should create deliberate cardinality misestimation or a join-strategy crossover, rather than weakening promotion thresholds.

## 2026-09-03: Controlled Cardinality-Misestimation Challenge

### Workload

Added `benchmarks/misestimation`, with 100,000 customers and 1,000,000 orders. Customer `region` and `segment` are deliberately correlated: 1% of customers are both `SOUTH` and `PREMIUM`, while the remaining customers are both `NORTH` and `BASIC`. The query joins filtered customers to orders through an indexed foreign key.

### Planner evidence

For the correlated predicate join, PostgreSQL estimated the nested-loop join at 100 rows but processed 10,000 rows. The root aggregate naturally reports one output row, so join-level plan inspection is required to observe the estimation error.

Candidate planner costs were:

- Native/default nested-loop plan: `2475.88`.
- Forced hash-join plan: `13708.04`.
- Forced index/scan alternatives: higher than the native estimate or structurally unchanged.

### Experiment result

With 30 repetitions and a 5-run warm-up, the native workload took `401.681 ms`. The heuristic arm spent `126.844 ms` on candidate viability/validation work, executed in `385.465 ms`, and had `-27.54%` end-to-end net speedup. No candidate was promoted.

### Interpretation

This is a genuine cardinality-misestimation benchmark and demonstrates why estimated cost alone is not enough to claim an optimization opportunity. The native plan has a large estimate/actual mismatch, but the tested alternatives are still worse on this environment. The defensible result is that AdaptiveDB detected and recorded a misestimation opportunity while avoiding promotion without measured benefit.

## 2026-09-03: Planner-Filter False-Negative Probe

The join selectivity sweep exposed a planner-filter failure mode. At 1% selectivity, the native plan had estimated cost `14,764.05` and measured runtime `48.521 ms`, while a structurally different nested-loop candidate had higher estimated cost `24,584.80` but measured runtime `11.744 ms`, with matching results. Similar measured improvements appeared at 5%, 10%, and 25% selectivity.

The heuristic filter was therefore changed to skip only candidates that are both structurally unchanged and not estimated cheaper. Structurally divergent candidates remain in the bounded exploration set even when their planner cost is higher. They still require result equivalence, measured improvement, and positive net benefit before promotion.

## 2026-09-03: Controlled Join-Crossover Challenge

### Workload

Added `benchmarks/join_crossover`, with 100,000 customers and 1,000,000 orders. One query selects the 1% `TARGET` segment and another scans the broad `TARGET` plus `GENERAL` population. The workload includes indexes on customer segment and order customer ID and evaluates default, hash-only, merge-only, nested-loop-only, and scan candidates.

### Methodological correction

The first join probe exposed that reusable shadow connections were retaining candidate `SET` commands after transaction completion. This could contaminate later candidate estimates. Shadow and heuristic experiment evaluation now uses `SET LOCAL`, while primary promotion continues to use session-level `SET`. Plan signatures were also made recursive so nested join changes are not falsely reported as the same plan.

### Result

With 20 repetitions and 3 warm-up runs, the native workload took `2,985.580 ms`. The heuristic workload took `2,785.483 ms` of query time plus `44.754 ms` of validation overhead, for `-3.11%` end-to-end net speedup. No candidate was promoted. The broad query's native plan was already the low-cost hash plan (`16,757.07` estimated cost); merge and nested-loop alternatives had distinct plan hashes and higher estimated costs (`47,101.30` and `72,195.97`).

### Interpretation

This workload now demonstrates genuine plan divergence and clean candidate isolation, but not a verified promotion. The measured positive query-time difference is not an optimization claim because no candidate was promoted and run-to-run variance remains material. The next workload should create a native mischoice, not merely a plan alternative, or use controlled planner statistics to make the alternative competitive.

## 2026-09-03: First Repeatable Promotion

The join-crossover selective query was rerun with the planner-cost filter changed to retain structurally divergent plans even when their estimated cost is higher. The nested-loop candidate was correctness-equivalent and repeatedly faster than the native plan.

Three heuristic-only trials used the fixed 100,000-customer/1,000,000-order dataset, 3 warm-up runs, and 20 measured repetitions:

| Trial | Native observation | Candidate observation | Validation overhead | Decision |
|---|---:|---:|---:|---|
| 1 | 36.695 ms | 7.745 ms | 312.1 ms | Promote |
| 2 | 35.433 ms | 7.871 ms | 291.6 ms | Promote |
| 3 | 34.742 ms | 8.190 ms | 286.6 ms | Promote |

The candidate was `SET enable_hashjoin = off; SET enable_mergejoin = off; SET enable_nestloop = on;`. Its estimated cost was higher than native, but its measured runtime was substantially lower and its result hash matched the native result. Recurring savings across 20 repetitions exceeded validation cost, so the existing promotion criteria were satisfied without lowering the measured speedup threshold.

This is the first genuine optimization result in the project. It supports the hypothesis that planner-cost-only filtering can miss valuable candidates and that bounded exploration of structurally divergent plans can recover them. The result is not yet a publication-quality generalization claim: it uses one fixed synthetic dataset and requires independent data sizes, workload variants, and repeated full-arm trials.

## 2026-09-03: Candidate Audit and Selectivity Sweep

### Candidate audit

The bounded heuristic candidate space now contains default behavior, join-strategy alternatives (hash-only, merge-only, nested-loop-only), scan-strategy alternatives (index-oriented, bitmap-oriented, sequential), and memory candidates through the shared `HintSet` model. Candidate settings are applied transaction-locally during shadow evaluation so one candidate cannot contaminate another.

The audit identified two important principles:

- Candidates that produce the same plan and do not lower estimated cost should be skipped.
- Structurally divergent candidates must remain eligible even when PostgreSQL estimates them as more expensive, because planner cost can produce false negatives.

### Selectivity sweep

`experiments/join_sweep.py` evaluates 1%, 5%, 10%, 25%, 50%, 75%, and 100% selectivity variants and records plan hash, estimated cost, measured runtime, measured improvement, and result correctness. At 1% selectivity, the nested-loop candidate had estimated cost `24,584.80` versus native `14,764.05`, but measured runtime `11.744 ms` versus native `48.521 ms`, with matching results. This is a confirmed planner-cost false negative.

### Promotion evidence

The selective join was subsequently evaluated by the full heuristic path and promoted the nested-loop candidate. Three independent trials on the fixed dataset all promoted it, with candidate runtimes between `7.745 ms` and `8.190 ms` versus native observations between `34.742 ms` and `36.695 ms`. Validation overhead ranged from `286.6 ms` to `312.1 ms`; 20 recurring executions provided enough savings to amortize that cost. The broad join was not promoted because its native hash plan was already favorable and alternative validation was expensive.

This is the strongest result so far, but the evidence is still local to one synthetic workload and one environment. Required follow-up is independent data-size and distribution trials, full-arm repeated comparisons, and confidence intervals before making a general performance claim.

## 2026-09-22: Proof-harness hardening (no new live-DB claims)

### What changed (branch `sdd/genuine-promotion-proof`, 8 commits)

- `experiments/proof_harness.py` (new): `summarize_trials` (mean/std/n/95% CI) + `break_even_reps` (ceil). Verified: `summarize_trials([36.6, 35.4, 34.7])` → mean `35.57`, std `0.78`, CI `[34.68, 36.45]`; `break_even(300, 27) = 12`, `break_even(290, 26.5) = 11`.
- `experiments/join_sweep.py`: added `trials` param (default 1, backward compatible) + `--trials` CLI; per-candidate `measured_ms_trials`, `measured_mean`, `measured_std`.
- `benchmarks/join_crossover/setup.py`: seeded fixture (`(key * seed) % 100`, default seed 42) + `--preset small/medium/large` (10k/100k, 100k/1M, 200k/2M). After final review `--preset` defaults to `None` (opt-in) so explicit `--customers/--orders` are no longer clobbered; no-flag default restores 100k/2M effective behavior.
- `benchmarks/adaptiveshop/schema.sql` + `setup.py` (new): 11-table normalized shop schema (customers, addresses, categories, suppliers, products with JSONB, warehouses, inventory, orders, order_items, payments, reviews) with UNIQUE/CHECK/FK constraints; idempotent `IF NOT EXISTS` + per-statement execute + repo-relative path.
- `benchmarks/adaptiveshop/queries/analytics.json` (new): 6 analytics queries (revenue-by-category, top-products, customer-spending, sales-trend, inventory-turnover, review-avg).
- `experiments/trace_builder.py` (new): `build_traces` (11-field JSONL: query_template, selectivity, plan_hash, est_cost, actual_ms, candidate, measured_ms, correct, promoted, validation_ms, net_benefit_ms) + `split_by_template` (Lehmann-safe held-out split) + `ml_ready` gate (ready iff promoted ≥ 10 and templates ≥ 3 and trials/cell ≥ 5). `promoted` prefers `net_improvement`, falls back to `measured_improvement`, requires correctness (`correct` or `validated` fallback), requires `net_benefit > 0` when the key exists. No model training.

### Live verification status

- Unit suite: `uv run pytest tests/unit -q` → 40 passed (fresh, pre-push). Ruff clean on touched files (pre-existing I001 pattern only).
- `git diff <merge-base>..HEAD -- adaptivedb/` is empty: promotion criteria, `SET LOCAL` isolation, and correctness checks untouched. No sklearn/xgboost/lightgbm imports, no `fit()`/`train()`.
- Trace builder on saved fixtures (no live DB in this session): join-sweep `results.json` → 28 rows / 8 promoted; `join-crossover/heuristic_adaptive.json` → 14 rows / 3 promoted.
- `ml_ready` verdict on current saved fixtures: NOT READY (single template family, saved sweep trials = 1). This is the honest gate: do not train the ML opportunity model until ≥ 10 promotions across ≥ 3 templates with ≥ 5 trials per cell.
- Docker generalization runs (small/medium/large × seeds × `--trials 5`) were NOT executed in this session (no live Postgres). The harness supports them; results must be recorded here before any generalization claim.

### Interpretation

The promotion evidence itself is unchanged from 2026-09-03 (selective nested-loop win, broad correctly rejected). What this session adds is the machinery to make the next claim trustworthy: variance, break-even, seeded sizes, negative-control discipline, a realistic shop workload, and a trace dataset with an explicit ML-readiness gate that currently reads NOT READY.

## 2026-09-22: Generalization matrix + three-arm repeats

### Sweep matrix (15/15 false-negative replication)

`experiments/join_sweep.py --trials 5` (large: trials 3) across sizes/seeds, all on shadow DB. In every cell the nested-loop candidate is measured-faster with matching results yet estimated-worse, so estimate-gated promotion would never fire:

| Fixture | sel 1% | sel 5% | sel 10% | sel 25% |
|---|---|---|---|---|
| small seed 42 (base cost 2216.94) | 9.2x (7.94→0.87ms) | 4.2x | 2.3x | 1.3x |
| medium seed 42 (base 14818.8) | 3.1x (39.8→12.9ms) | 2.2x | 1.9x | 1.3x |
| medium seed 43 (distribution variant) | 3.1x (40.1→12.9ms) | 2.2x | 2.1x | 2.1x* |
| large seed 42, trials 3 (base 27057.9) | 2.8x (65.6→23.2ms) | — | 1.8x | 1.3x |

\* medium-seed43 sel 25% baseline single measurement spiked (81.5ms vs ~58ms rerun mean); nested win stands regardless. Baseline is n=1 per cell, so narrow-margin cells are noisier — recorded as a limitation, not averaged away. Speedup shrinks with selectivity everywhere (nested-loop advantage fades with row count) but stays > 1 at 25% in all fixtures. Seed 43 vs 42 nested means agree to < 0.5% — tight replication. `merge_only` always diverges and is always slower (true negative); `hash_only` never diverges (no signal). Raw files: `experiments/results/join-sweep/{small,medium-seed42,medium-seed43,large-seed42}.json`.

### Three full-arm trials (medium, seed 42, 20 reps + 3 warmup, fixture reloaded per trial)

| Trial | Native total | Heuristic query | Validation ovh | End-to-end net | Promotions |
|---|---|---|---|---|---|
| 1 | 3024.5ms | 2539.5ms | 2302.4ms | −0.601 | 1 (selective) |
| 2 | 3086.9ms | 2415.6ms | 2174.3ms | −0.487 | 1 (selective) |
| 3 | 3175.3ms | 2497.9ms | 2165.9ms | −0.469 | 1 (selective) |

Cross-trial: net_speedup mean −0.519 ± 0.059 (95% CI [−0.585, −0.453]); join_selective saving mean 23.27 ± 1.55 ms/rep; selective validation overhead mean 355.06 ± 3.80 ms → `break_even_reps(355.06, 23.27) = 16` (workload ran 20 reps). join_broad never promoted; its ~1.8s of rejected-candidate validation dominates the negative end-to-end net — ROI requires execution past break-even, not a wider window. Static baseline hinted nothing (net −0.096/−0.009/+0.026). Caveat: T1/T2 per-query avgs come from console logs (JSONs overwritten per run design; ±0.05ms rounding); T3 is exact.

### Negative controls (specificity)

Scan-selectivity (300 queries): 1 gated, 0 promoted, net −0.068. Misestimation (30 queries): 1 gated, 0 promoted, net −1.725 (537ms validation vs 356ms query time — same amortization caveat). Gate fires, validation rejects everything: no false promotions. Historical results backed up under `.superpowers/runs/` before running.

### Trace freeze + ML gate verdict

`.superpowers/runs/traces-2026-09-23.jsonl`: 102 rows / 41 promoted across 23 selectivity-cells (~3 workload families). `ml_ready(promoted=41, templates=23, trials_per_cell=3)` → **NOT READY**: trials-per-cell floor is 3 (large sweep + full-arm repeats), below the required 5. To flip the gate: rerun large sweep with `--trials 5` and add 2 more full-arm trials (with per-trial per-query JSON archiving, fixing the T1/T2 overwrite gap), then re-freeze. No model training until then.

## 2026-09-22: Gate-flip runs — large re-sweep + trials 4–5

### Large sweep at 5 trials (large preset, seed 42)

Overwrote `experiments/results/join-sweep/large-seed42.json` (verified 4 candidates × 5-trial lists per selectivity). Nested-only vs baseline: 1% 3.09x (68.77→22.27ms), 10% 1.96x (89.13→45.49ms), 25% 1.45x (109.69→75.40ms), all correct, all estimated-worse. Merge-only loses everywhere. The 25% margin widened vs the trials-3 run (1.3x → 1.45x) — consistent with baseline n=1 noise, not a regime change.

### Full-arm trials 4–5 (medium, seed 42, fixture reloaded per trial, full JSONs archived)

| Trial | Native total | Heuristic query | Validation ovh | End-to-end net | Promotions |
|---|---|---|---|---|---|
| 4 | 3046.3ms | 2472.4ms | 2181.9ms | −0.528 | 1 (selective) |
| 5 | 3000.1ms | 2411.3ms | 2163.6ms | −0.525 | 1 (selective) |

Promotion confirmed from archived per-query JSONs (`.superpowers/runs/matrix-trial-{4,5}-heuristic.json`), not console logs — the T1/T2 overwrite gap is fixed going forward. join_broad not promoted either trial; static hinted nothing. Five-trial net_speedup: [−0.601, −0.487, −0.469, −0.528, −0.525], still negative every trial for the documented reason (~2.2s one-shot overhead vs 20-rep window).

### Trace re-freeze + ML gate verdict

`.superpowers/runs/traces-2026-09-23-v2.jsonl` (4 sweeps at 5 trials + old results + T3/T4/T5 heuristic files): 130 rows / 52 promoted / 25 selectivity-cells. `ml_ready(52, 25, 5)` → **READY**. Caveats carried forward, not erased: T1/T2 full per-query JSONs remain unrecoverable (summaries only); sweep baselines are n=1; end-to-end net stays negative (amortization thesis, not one-shot-win thesis). The gate opening permits ML opportunity-ranking work scoped to "worth validating or not" — it does not bless direct plan prediction, and any model still needs the held-out template split per the research context.

## 2026-10-04: Phase 0 trace expansion (v3 freeze)

### New cells

- Five new join-crossover sweeps at 5 trials (small seeds 43/44, medium 44/45, large seed 43 with 1/10/25%): nested-only 1% speedups 7.77x, 9.38x, 3.01x, 3.02x, 3.71x. False-negative pattern (estimated-worse, measured-better, correct) holds in **all** new cells at **every** selectivity swept — now 20/20 cells total across 4 seeds and 3 sizes.
- New template family: `experiments/shop_sweep.py` evaluates all 6 AdaptiveShop analytics queries × 7 hint sets (join + scan strategies) with 3 trials each → 42 rows. Output envelope matches `join_sweep.py` so the trace builder ingests it unchanged.
- Harvested existing full-path outputs: scan-selectivity + misestimation heuristic runs (rejected candidates = negatives), T3/T4/T5 matrix heuristic files.

### v3 freeze (`.superpowers/runs/traces-v3.jsonl`)

262 rows / 116 promoted / 50 selectivity-cells across 5+ workload families (crossover-selective, crossover-broad, scan ×3, misestimation-correlated, shop-analytics ×6). `split_by_template` verified working (246 train / 16 test on held-out templates). `ml_ready(116, 50, 5)` → READY.

### Honest limits

- 262 rows is enough to *define and validate* the gate, thin for *training* anything beyond bandits/simple rankers — TPC-H/JOB families remain the path to ~500+.
- Sweep baselines still n=1 per cell; T1/T2 full JSONs still missing (summaries only).
- Final DB state holds the large seed-43 fixture on both instances.
- Next per plan: Phase 1 feature-signal check on v3 (offline, no Docker), then the expected-value gate formalism.

## 2026-10-04: Phase 1 feature-signal check (`experiments/analyze_traces.py`)

### Method

Mutual information + univariate ROC AUC of pre-validation features vs the promoted label on v3 (262 rows, base rate 0.443), overall and per family. Post-validation fields (measured latency/rows/hash, net benefit) excluded by an assertion guardrail — they cannot be model inputs.

### Results (`experiments/results/traces-v3-signal.json`, gitignored — numbers below are the record)

- `log_est_cost`: MI 0.386 (strongest), AUC **0.357** — significantly *below* 0.5, i.e. estimated cost is **anti-predictive**: lower estimates associate with promotion, higher estimates with rejection. Promoted rows average log-est 3.67 vs 4.59 rejected. This is quantitative support for the thesis: planner cost ranking misleads in both directions (rejects good nested candidates, prefers costly merge plans that never promote).
- `is_nested`: MI 0.078, AUC 0.648 — modest positive signal; nested-only promotes at every swept selectivity ≤25% (nested promo rate 1.0 in all join-sweep families; 0.46 in legacy `results` which includes 50–100% where it correctly fails).
- `is_default`, `correct`: AUC 0.58 each — near-noise (most rows correct anyway).
- Measured latency AUC 0.35 reported for context only (post-validation, ineligible).

### Incidental find (fixed same session)

Template IDs collided across same-stem files: scan/misestimation/T3 heuristic runs all shared `heuristic_adaptive`, and shop-sweep shared `results` with the legacy join sweep — a held-out "template" split on stems would have leaked. `build_traces` now namespaces templates by parent dir (`join-sweep/small-seed42:1`); v3 re-frozen to 16 clean families; split verified (239 train / 23 test). Existing unit tests still pass unchanged.

### Verdict: GO with enrichment

Signal exists but is coarse: est-cost inversion + candidate-kind + selectivity/template identity. Missing and needed before modeling: **baseline-relative features** (candidate est vs native est — requires baseline fields in trace rows, currently absent) and **plan-shape features** (join depth, scan types via `PlanFeatureExtractor` on saved EXPLAIN JSON, currently unsaved). Recommendation: one enrichment pass (extend builder rows + re-run sweeps capturing EXPLAIN JSON) before Phase 3 — estimated +1–2 days Docker work. Do NOT train on v3-as-is beyond bandit baselines that need only these coarse features.

## 2026-10-04: Enrichment pass + v4 freeze (`experiments/plan_capture.py`)

### Code changes

- `heuristic_adaptive._estimate_plan_full` returns (cost, hash, raw plan root); `_estimate_plan` delegates (existing unit tests green, no behavior change).
- `join_sweep.py` + `shop_sweep.py` capture EXPLAIN plan roots for baseline and every candidate, extract compact shape features via production `PlanFeatureExtractor`, and record `est_cost_ratio`, `est_rows_ratio`, plus entry-level `baseline_plan`.
- `trace_builder` passes the 11 new fields through with None defaults (legacy scan/mis/T-matrix rows stay valid).
- New unit tests: wrapper signature, compact-shape extraction, enriched passthrough, legacy-null compat. Suite 44/44.
- Fixed en route: `shop_sweep.py` emitted a duplicated results block (12 entries instead of 6) — caught by the runner's schema check, removed, re-ran clean (6 entries verified).

### v4 freeze (`.superpowers/runs/traces-v4.jsonl`)

All 9 join sweeps + shop sweep re-ran fresh: 262 rows / 96 promoted (down from 116 — fresh measurements plus shop-dedup; the swing itself is measurement-noise evidence supporting the CIs discipline) / 178 enriched rows / 16 families. `ml_ready` stays READY.

### Enriched signal (`traces-v4-signal.json`, gitignored)

- `est_cost_ratio`: MI 0.31, AUC **0.31** — higher candidate/native cost ratio predicts promotion. The baseline-relative measure confirms the thesis more sharply than absolute cost.
- `plan_has_mergejoin` AUC 0.29 (anti: merge presence → reject); `plan_has_nestloop` AUC 0.66 (pro); `plan_num_joins` ~chance (join counts don't discriminate these workloads).
- `est_rows_ratio` carries zero signal (same query → same row estimates regardless of hints — expected, keep as sanity anchor, not a feature).
- Absolute `log_est_cost` AUC moved 0.36 → 0.46 on fresh data — direction consistent, magnitude noisy. Do not quote either number without its CIs.

### Verdict

Enrichment requirement satisfied: baseline-relative + plan-shape features now exist in rows with a clean leakage story (all pre-validation). Cleared for Phase 3 offline bake-off on v4. Shop/scan/mis heuristic rows without plans remain valid with null enrichment fields.

## 2026-10-04: Paper/demo figures (`experiments/make_figures.py`)

Six self-contained HTML figures in `experiments/results/figures/` (gitignored; regenerate with `uv run python experiments/make_figures.py`), all from saved results, no Docker:

1. Speedup-vs-selectivity (9 seed lines, 3 sizes) — replication + fade-with-rows trend.
2. Estimate-vs-measured scatter (est_cost_ratio vs measured speedup, promoted/rejected) — FN quadrant populated.
3. Amortization curves (5 measured trials, break-even marker ≈16 reps).
4. Overhead donut (saved vs selective-validation vs sunk broad-validation).
5. Gate funnel per workload (incl. 0-promotion controls).
6. Feature-signal MI bars from the v4 analysis.

T4/T5 per-rep savings in figure 3 use exact archived values (23.903, 21.867 ms/rep); T1–T3 from console logs as previously recorded. No invented numbers: every plotted point traces to a saved file. The six figures are additionally combined into `experiments/results/figures/index.html` (with per-figure honest captions) on every generator run.

## 2026-10-04: Phase 2 gate formalism (`docs/gate_decision_formalism.md`)

Decision rule frozen in writing (no code changes): `EV(search) = max_c
[P(improve) × E[savings] × E[reps] − E[validation]] − risk`, SEARCH iff EV
> margin. Recurrence estimated as frequency × regime lifetime (drift-fed;
  configured horizon until Phase 4). Each validation framed as purchased
information with a stopping rule; worked example reproduces the measured
break-even of 16. Phase 3 label frozen as realized-net-positive with
pre-validation-only features; comparison metric is total realized net
benefit on held-out templates vs static/planner-cost policies. Open
parameters (margin, risk weights, lifetime estimator) explicitly deferred
to Phase 3 calibration — tuning them here would be leakage.

## 2026-09-23: AdaptiveShop application

### What was built

AdaptiveShop (`shop/` package, branch `sdd/adaptiveshop`) is a FastAPI + Jinja2 e-commerce app on the primary Postgres plus a shadow-only full-loop optimization demo page. Per `docs/superpowers/specs/2026-09-23-adaptiveshop-design.md`:

- Storefront: `/products` grid with name search + category filter, `/products/{id}` detail with total stock and recent reviews. Product display names live in `metadata` JSONB (`metadata->>'name'`); the `products` table has no name column.
- Cart + checkout: session cart, `place_order` in `shop/services/order_service.py` runs one transaction (INSERT orders → INSERT order_items → decrement inventory with abort on insufficient stock → UPDATE orders total → INSERT payments); any failure rolls back all five. Insufficient stock returns 400 with row counts unchanged (test-verified).
- Admin CRUD: customers (duplicate email → 400 "Email already registered"), products admin (name into metadata JSONB), inventory adjust (floor at 0 → 400), reviews (Python-side 1–5 validation → 400).
- Analytics: `GET /analytics` runs the 6 queries in `benchmarks/adaptiveshop/queries/analytics.json` verbatim and renders tables + Chart.js charts.
- Optimize demo (`/optimize`): runs 4 distinct hint sets (default, hash-only, merge-only, nested-only) through `ShadowExecutor` + `CorrectnessChecker` on the shadow DB with `to_local_set_commands()` (`SET LOCAL`), renders per-candidate latency/rows/correctness and a PROMOTE/REJECT verdict. Display-only: never writes primary, persists no policy. `adaptivedb/` untouched (import only).
- Seed: `shop.seed.seed_db(dsn, rng_seed=42)` truncate-and-loads primary + shadow deterministically (12 categories, 120 products, 200 customers/addresses, 120 inventory rows, ~1300 orders, ~380 reviews).

### Verification (this session)

- `docker compose up -d`: primary 5432 + shadow 5433 healthy.
- `uv run python -m shop.seed` (underlying command of `make shop-seed`; `make` is unavailable on this Windows box — Git Bash absent): seeded both DBs, counts above.
- `uv run pytest tests/unit -q`: 40 passed (no Docker needed).
- `uv run pytest tests/shop -q`: 17 passed in ~211s (all `@pytest.mark.integration` except the DB-free health test).
- Server smoke with `uv run uvicorn shop.app:create_app --factory --port 8000 --loop "asyncio:SelectorEventLoop"`: `/healthz` → `{"status":"ok"}`, `/products` → 200 with seeded names ("Halcyon Lamp 1", "Pulse Keyboard 2"); server stopped, port 8000 closed after.
- `uv run ruff check shop/ tests/shop/`: clean.
- Run targets added to Makefile (`shop-seed`, `shop-run` with the `--loop` flag required on Windows, `test-shop`); `lint`/`format` paths extended with `shop/`.

### Interpretation

AdaptiveShop gives the project a realistic application workload (normalized 11-table shop schema + analytics queries) and a user-visible full-loop demo that exercises shadow validation without risking production data. No performance claims are made here; the optimize page reports measured shadow verdicts only.

## 2026-11-01: Optimize measurement-integrity fix and scan-parallel sweep

Base commit: `7cfb16b`; working branch:
`fix/optimize-demo-measurement`.

The `/optimize` demo now uses three randomized, interleaved validation
repetitions per candidate. Its native reference is the median of the initial
native baseline and native shadow samples plus every candidate validation's
native baseline sample. Candidate medians must exceed
`max(5%, 2 × MAD)` and have positive net benefit over a 20-repetition horizon.
The verdict is display-only (`DISPLAY CANDIDATE`), and AdaptiveDB's
`measured_speedup` promotion semantics were not changed.

Plan hashes now include relation, alias, sort/group keys, parallel awareness,
predicates, and other structural fields. Parallel worker-only, setup-cost-only,
and explicit combination arms are separate. The new
`experiments/scan_parallel_sweep.py` measures `scan_rare`, `scan_medium`, and
`scan_common` with five randomized trials per arm and three process runs by
default; seeds affect ordering only because the fixture is deterministic.

Exact verification provenance for this entry is the command set from the task:
`uv run pytest tests/unit -q`, the repository Ruff command, optional Docker
shop tests, `uv run python benchmarks/scan_selectivity/setup.py`, and
`uv run python experiments/scan_parallel_sweep.py`. Results are recorded only
when the corresponding environment is available; no replacement latency
numbers are inferred from the stale pre-fix observations in the prior report.

The Docker-backed run completed with 30 shop tests passing. The sweep saved
`experiments/results/scan-parallel/results.json` after three process runs and
five trials per arm/query. Correctness rows and hashes passed for every arm.
For `scan_common`, setup-cost-only medians/net benefits were
`11.427/29.738` (run 1), `11.076/42.050` (run 2), and `11.359/19.135` (run 3).
The
explicit worker/setup combination was `11.226/34.732`,
`10.989/41.109`, and `11.293/19.144` ms/net-benefit. Worker-only scaling did
not survive consistently and is recorded as a negative result.

The superseding replicated protocol reset the fixture, then ran
`uv run python experiments/scan_parallel_sweep.py --trials 10 --process-runs 5`
and `uv run python experiments/analyze_scan_parallel.py`. This produced 50
paired trials per query/arm across five process runs. All rows and result
hashes passed. Worker-only arms had zero plan divergence and launched zero
workers for all three queries; their net-positive-run counts were 0/15 for
`scan_rare`, 1/15 for `scan_medium`, and 1/15 for `scan_common`. Setup-cost
arms diverged on `scan_common` in 20/20 run-level arms and launched two
workers, but were net-positive in only 6/20 run-level arms. No arm was marked
robust by the paired-bootstrap/all-process analyzer. The current concrete
research result is therefore negative for worker-only scaling and
inconclusive for setup-cost calibration at 200k rows.

The 1M-row replication used the same deterministic fixture and
`--trials 10 --process-runs 5`. `scan_medium` setup-cost arms were robust:
paired improvements ranged from 23.74 ms to 26.24 ms, bootstrap intervals
excluded zero, and all five process runs had positive net benefit. After
including `Workers Planned` in the structural plan hash, `scan_common`
workers-4 and workers-8 were also robust, with 10.29 ms and 9.48 ms median
paired improvements and positive net benefit in all five process runs.
Correctness remained 100%. This is a size-dependent result: the same
worker-only arms were non-parallel and non-robust at 200k rows.

The mixed-workload gate benchmark was run with 20 native repetitions on the
same 1M fixture. It skipped `scan_rare` (median 1.592 ms; reason:
`expected_savings_below_validation_budget`) and admitted `scan_medium`
(98.687 ms median) and `scan_common` (53.382 ms median). Raw output:
`experiments/results/mixed-workload-gate/results.json`. This supports the
expected-gate behavior, but it is not yet a full workload-throughput result
because recurrence and regime transitions are still simulated by the gate
inputs rather than replayed from production telemetry.

## 2026-11-17: Attributed controller execution and replay

Implemented candidate rotation, recurrence-aware screening, elapsed search cost accounting, expiring exact-query policies, attributed primary execution and consecutive regression checks. Shadow validation shares a repeatable-read read-only snapshot. Optional SHOP_ADAPTIVE=1 integrates analytics with an in-process optimizer. Added experiments.controller_replay and regression tests. See controller_implementation.md for commands and limits. Targeted lint and direct non-I/O controller checks passed; full pytest and database-backed validation remain pending. No new performance result is claimed.

## 2026-11-19: Working-tree review and live verification

Reviewed commits `7cfb16b..b16fcf9` together with the existing uncommitted
controller/application changes; no implementation changes were made during this
review. Both PostgreSQL 17 containers were healthy. Exact counts before testing
confirmed 1,000,000 scan rows, 1,000,000 crossover orders and 120 shop products
on both instances. Existing experiment artifacts were preserved.

Verification:

- `uv run pytest tests/unit -q`: 62 passed.
- `uv run pytest tests/integration -q`: 4 passed, including shadow read-only
  enforcement and transaction-local setting isolation.
- With explicit user approval for fixture reseeding, `uv run pytest tests/shop
  -q`: 30 passed in 158.20 seconds, with one Starlette/httpx deprecation warning.
  The suite reset shop/join fixtures in the local databases.
- A `SHOP_ADAPTIVE=1` TestClient smoke returned HTTP 200 for `/healthz`,
  `/analytics` and `/optimize`, registered six queries, recorded six analytics
  execution observations, and shut down cleanly. This verifies opt-in startup
  and query execution, not telemetry-driven promotion.
- Repository-wide Ruff: 56 findings. Ruff over changed/untracked Python files:
  four inherited enum-modernization findings in `config.py`, controller models
  and opportunity models; checked against HEAD to establish their provenance.
- `uv run python -m experiments.controller_replay --repetitions 20 --output
  experiments/results/controller-replay/review-2026-11-19.json`: completed all
  six analytics queries, all screened out before validation, with no attributed
  policy executions or rollbacks. This does not exercise live promotion.
- `uv run python benchmarks/job/setup.py --check`: blocked by missing local
  JOB/IMDB assets; no download or load was attempted.

The fresh scan command was `uv run python experiments/scan_parallel_sweep.py
--trials 10 --process-runs 5 --output
experiments/results/scan-parallel/review-2026-11-19-1m.json`; analysis used
`experiments/analyze_scan_parallel.py` with that input and output
`experiments/results/scan-parallel/review-2026-11-19-analysis.json`.
All arm/query row and hash checks passed. The analyzer's paired improvement
for `scan_common` workers-4 was 6.423 ms (its pooled bootstrap CI95:
6.278–7.066 ms), and workers-8 was 6.430 ms (5.826–6.734 ms).
For `scan_medium`, setup-100:workers-4 improved by 22.101 ms
(21.316–22.437 ms). Three workers actually launched for these arms.
These are single-host, single-size latency observations, not validated
end-to-end promotion results.

Review findings affecting interpretation:

1. The scan sweep subtracts median single-trial overhead, not the cost of repeated
   confirmation, native measurements or searching all arms. Its `robust_winner`
   flag therefore cannot establish full-controller net profitability. For
   `scan_common` workers-4, the reported net was positive in all five blocks;
   even the approximate cost of ten candidate trials (ten times median overhead,
   not an exact total) makes the 20-repetition net negative in every block.
2. `process_runs` are blocks/connections inside one Python process, not independent
   process launches. The analyzer pools trials for bootstrap resampling rather
   than resampling run-level clusters.
3. Live `pg_stat_statements` pattern IDs matched none of the six registered
   analytics SQL strings. Stripping only terminal semicolons restores four
   matches; the other two also differ in PostgreSQL parameter placeholders.
   `_deep_step` therefore cannot route those telemetry patterns to registered SQL
   as currently implemented. Replay bypasses this mapping and is not evidence
   that background adaptation works.
4. Demo net benefit charges only the selected candidate's accumulated validation,
   not the full catalogue search. Controller rollback uses the first optimized
   primary sample as its reference, not an unhinted primary control; it detects
   later drift but cannot establish an initial primary-native improvement.

`graphify update .` completed with no code-graph topology changes. SQL extraction
warned that `tree_sitter_sql` is missing; this AST-only command does not refresh
Markdown semantics. No source fixes, commits or pushes were made.

## 2026-11-19: A+B full-cost replay implementation

Implemented the approved plan under `experiments/validation_budget/` on
`feat/validation-budget-ab`, preserving existing uncommitted controller/app work.
No production gate, promotion, rollback, checkout or optimizer-page behavior
was changed. New artifacts and protocol are described in
`docs/validation_budget_experiments.md`.

TDD and fresh-context review covered full-cost prefix accounting, read-only
paired snapshots with rolled-back settings, exact hashes/counts, failed-arm
cost retention, fixed/sequential allocation, independent ten-pair confirmation,
no runner-up retry, same-plan configuration eligibility, budget overruns,
interrupted checkpoints, duplicate/mixed protocols and matrix integrity.
`uv run pytest tests/unit tests/integration -q`: **93 passed**.
Scoped Ruff over the new package and its two test files passed.
No shop tests were rerun because this implementation changes no shop code and
the suite reseeds fixtures.

Diagnostic SELECT-1/scan-rare smoke results are separate and marked `smoke`.
The first smoke failed on a transient Windows atomic-replace reader lock; its
artifacts remain preserved. A bounded persistence retry and regression test
were added; subsequent smoke completed. These are not performance findings.

Frozen protocol SHA-256:
`a95cb80f38a745cd08503dfecfe5b2f25df21bdb368a53c5fcd723326b3cb190`.
Five separate, sequential processes (seeds 42–46) were launched with the
checked-in protocol, existing 1M scan fixture, all five scan/join queries and
five methods. Output root:
`experiments/results/validation-budget/evaluation-2026-11-19`.
Analysis is scheduled after all blocks complete; no benchmark success is
claimed before that output exists. Optional shop generalization remains deferred.

Sequential rejection/racing is established prior art (irace/F-race,
López-Ibáñez et al. 2016, DOI `10.1016/j.orp.2016.09.002`); no novelty claim.

### Completed A+B primary matrix

All five independent processes completed; analyzer accepted five blocks and
excluded none. All **62,500 fresh executions** passed correctness. Fifteen
query/method/block cases shortlisted one candidate and consumed 150 independent
confirmation pairs in total; zero configurations passed acceptance.

Equal-query workload at H=500 per query: mean additional elapsed time versus
native was 4,484.1 ms (static-fixed3), 9,172.9 ms (fixed3), 10,888.4 ms
(fixed10), and 10,163.5 ms (budgeted). Budgeted saved 724.9 ms against fixed10
but lost 990.6 ms against fixed3. The mixture lost against native at every
predeclared horizon. No end-to-end benefit is demonstrated.

Diagnosis from raw discovery ledgers: on all four expensive scan/join queries,
no candidate reached three discovery pairs under the 2-second, full-catalogue
round-robin cap. Budgeted early rejection therefore never activated on those
queries. Only scan_rare reached repeated discovery; all shortlists failed
confirmation. Preserve this as a negative result of the frozen search protocol,
not a claim that configuration savings or sequential rejection never exist.
No cap, horizon, threshold or candidate set was retuned after observing results.
Optional shop generalization was not run. Full tables, intervals and commands
are in `docs/validation_budget_experiments.md` and the gitignored report root.

Final verification after analysis: 93 unit/integration tests passed; scoped
Ruff clean. `graphify update .` rebuilt 1,113 nodes/1,932 edges; SQL parser
dependency is still missing and community labels need semantic refresh.
All task-owned work remains uncommitted on `feat/validation-budget-ab`.

## 2026-11-19: Plan D offline label/provenance audit

Scope: inspect existing artifacts and draft a minimal feasibility design; no
model fitting, benchmark launch, DB query or source-code change.
Machine-readable audit:
`experiments/results/plan-d-audit-2026-11-19/audit.json` (gitignored).

The v4 trace freeze has 262 candidate rows and 96 promoted flags, but 87 flagged
rows have no positive recorded net benefit and zero recorded validation cost.
`trace_builder.py` falls back to measured improvement for sweeps without cost
fields: these flags are gross-speedup observations, not full-search-profitability
labels. Nine positive candidate-net rows all come from selective-join executions.
The main matrix heuristic JSON is an exact byte duplicate of archived trial 5;
these copies are not independent trials. Fifty-six cost-bearing rows lose
candidate names in flattening, though raw hint commands are available. There are
178 enriched rows; no missing cost is treated as free.

The current analyzer's `PRE_FEATURES` includes `correct_int`, a post-validation
outcome; it must not enter a new learned admission gate. Source-file/seed prefixes
also do not establish independent query-family holdout.

The A+B dataset contains 25 query/block opportunities, 100 non-native method
decisions, 3,674 discovery pairs and 150 confirmation pairs, but zero accepted
configurations. It cannot supply a diverse positive class for full-action gate
learning. Scan sweeps similarly provide gross latency evidence without complete
search-cost labels. No existing artifacts or historical labels were overwritten.

Verdict: not ready for a defensible two-class full-search profitability trial.
A proposed data-first design is in
`docs/superpowers/specs/2026-11-19-plan-d-gate-feasibility-design.md`, pending
builder review and user approval. It separates paid admission probes from a
small fixed search action, with collection/training stop conditions and grouped
evaluation. No performance or learned-model success is claimed.

Builder review identified horizon-selection and collection-envelope ambiguities.
The proposed design now fixes H=100 as primary, keeps H=20/500 separate, and
distinguishes 33,000 fresh primary executions from paid probes/discovery/
confirmation (at most 34,155 workload executions plus 1,089 plan-only EXPLAINs).
A 30-minute soft limit per process block is proposed. These remain defaults for
user approval, not authorization to launch collection. Audit source-hash/count
integrity checks passed. No model was fitted.

The user approved progressing from the Plan D design to an implementation plan.
Saved `docs/superpowers/plans/2026-11-19-plan-d-learned-admission.md`, with
exact action/probe/model/baseline defaults, paid abstention costs, grouped
evaluation tests and a mandatory pilot stop. Implementation remains conditional
on plan review; no database collection or real-data training was launched.

## 2026-11-20: Plan D collector and interrupted pilot

Approved implementation added experiment-only `experiments/learned_admission`
on `feat/plan-d-admission`, preserving prior dirty production/A+B work. No
production code or A+B source was changed. TDD plus independent review covered
paid probes, two-arm routing, full setup/search cost, exact observations and
confirmation support, immutable SQL/source/seed identities, complete inventory
and deadlines. Final pre-pilot `uv run pytest tests/unit tests/integration -q`:
116 passed; scoped Ruff clean. Marked smoke-v2 passed.

One missing-guard RED test initially entered read-only collection in pytest temp
output; its owned subprocess was canceled without fixture changes. The unit test
now denies database access at that boundary, and the replication guard is fixed.
These diagnostics are not pilot data.

The frozen pilot used
`uv run python -m experiments.learned_admission.collect --protocol
experiments/learned_admission/protocol.json --seed 42 --output
experiments/results/learned-admission/pilot-2026-11-20/run-42`.
scan_rare completed 1,000 correct fresh executions with no accepted configuration.
scan_medium completed only 157 native/action observations per branch before
the 30-minute soft deadline was observed after an atomic client execution returned.
Actual block elapsed was 5,890.37 seconds; one client query/fetch recorded
5,798,375.99 ms (~96.6 minutes). A subsequent primary pg_stat_statements check
reported maximum server execution 3,599.32 ms for the matching parameterized
scan pattern. This is consistent with a client/host interruption, not established
97-minute SQL execution; exact environmental cause remains unproven.

No overrun was trimmed or hidden. Original incomplete artifacts are preserved.
Only one opportunity completed, so readiness is unassessed. Seeds43/44 and
model fitting did not run. No negative or positive ML claim is supported.
A new unchanged-protocol pilot requires explicit user approval; do not silently
retry, increase the limit or reuse partial streams. See
`docs/learned_admission_experiment.md`.

User explicitly approved an unchanged Plan D pilot rerun. Verified exact protocol
and all recorded experiment/A+B source hashes against the interrupted manifest;
both PostgreSQL containers were healthy and had no competing active queries.
Launched a new study root
`experiments/results/learned-admission/pilot-2026-11-20-rerun-1`.
Original partial artifacts remain untouched. Deadline, routes, confirmation and
readiness rules are unchanged; replication/model fitting remain conditional.

### Authorized Plan D rerun stopped on result ordering

The unchanged rerun completed nine queries and 9,000 correct fresh executions
in 676.28 seconds before inventory_turnover's nested-loop candidate failed its
ordered hash check (120 native and candidate rows). Immediate-stop behavior
prevented further acquisition; review_avg was not reached. A read-only diagnostic
reproduced both exact archived hashes and confirmed equal row multisets but
different ordering. Diagnostic artifact:
`.../pilot-2026-11-20-rerun-1/run-42/inventory-order-diagnostic.json`.
No correctness rule, SQL or protocol was changed.

The complete join_selective opportunity accepted nestloop-only and showed
fresh net after all paid probe/search costs: H20 -2,215.80 ms,
**H100 +412.33 ms**, H500 +13,822.02 ms; first observed break-even 89 executions.
This is one process block/one template group, not a learned-gate result or
replicated broad claim. Search cost 2,487.0 ms plus probe 319.6 ms is fully charged.
Other complete opportunities were negative at H100.

Partial-block rows are preserved separately in `completed-opportunity-audit.json`.
Readiness is unassessed because the full eleven-query pilot is incomplete; no
seeds43/44 or model fitting ran. Future order-aware validation/deterministic SQL
would require a new, explicitly approved versioned protocol. Preserve this run.

### Deterministic analytics v2 prepared and tested

User approved the ordering follow-up. Created experiment-only ordered analytics
fixtures and protocol-v2 with unique grouping-key order and a product-ID tie-break
before top_products LIMIT. Added version-aware protocol validation; v1 remains
the default and its file/thresholds are unchanged. Live analytics SQL hashes
match the prior v1 manifest. No result-hash/correctness relaxation.

Fifteen new unit/DB tests cover version separation, aggregate row-multiset parity,
strict hashes under hash/nested-loop arms and tied top-products membership.
Observed missing-feature RED failures, then GREEN. Final
`uv run pytest tests/unit tests/integration -q`: **131 passed**; scoped Ruff clean.
Independent scoped review found no important issues. `graphify update .`
rebuilt 1,232 nodes/2,206 edges; missing SQL parser/stale semantic-label warnings
remain. No full v2 pilot launched; next collection requires explicit approval,
new output root and no mixing of old/new fixture evidence.

User explicitly approved launching the v2 pilot. Verified healthy/idle databases,
new output root and unchanged thresholds; launched
`experiments/results/learned-admission/ordered-v2-pilot-2026-11-20/run-42`
using `protocol-v2.json`. Seeds43/44 remain conditional on a complete pilot
passing the original H100 diversity gate; no model fitting has started.

### Complete v2 Plan D feasibility result

All eleven opportunities completed in 273.32 seconds; all **11,000 fresh
executions** passed ordered-hash/row correctness. Readiness: zero positive and
eight negative template groups, no invalid evidence. No configuration accepted;
seed43/44 replication and real model fitting correctly did not run.

scan_medium, scan_common and join_selective won all ten independent confirmation
pairs but failed complete projected search profitability at frozen H100. Eight
other queries failed the nine-wins rule; all eleven failed projected net.
This is insufficient positive action-label diversity, not evidence that a
trained model failed.

The always-invoke-action mixture including paid acquisition lost 13,179.78 ms
versus native at H100 (secondary H20 -12,998.86 ms; H500 -13,776.31 ms).
All fresh action executions were unhinted fallback; do not call their timing
differences configuration savings. Full per-opportunity evidence is preserved in
`.../ordered-v2-pilot-2026-11-20/run-42/feasibility-summary.json`. Earlier v1's
single-run selective-join net positive was not replicated here.

No post-hoc retuning or training occurred. This completes Plan D's declared
feasibility-stop path. Keep gross-speedup findings distinct from end-to-end
profitability in the project wrap-up. No commits or pushes.

## 2026-11-20: Documentation consolidation

User requested a documentation refresh/merge before any wider folder restructure.
Canonical active guides are now `docs/research_context.md`, `docs/experiments.md`,
`docs/architecture.md` and `docs/setup.md`, indexed by `docs/README.md` and the
updated project README. Overlapping background/benchmark/formalism/backlog/
controller/experiment notes were replaced by short compatibility pointers.
Complete pre-consolidation source texts, including uncommitted notes, are retained
in `docs/archive/2026-11-20/`; no evidence or original proposal was deleted.
Historical plans/specs and this log remain historical records, with current-status
banners and an archive index.

The guides explicitly retain the negative full-cost A+B result, final v2 Plan D
feasibility stop, absence of model fitting, mixed legacy-label warning,
registry-mapping limitation, conservative order-sensitive hashes, paid-probe
costs and unpriced infrastructure boundary. Smaller validation overhead could
help amortization, but no automatic production/net-superiority claim is made.

Checked 95 local links/anchors across 19 active documents: zero errors.
Experiment/reused source hashes match the completed v2 manifest. Frontend
health/home/products/analytics/optimize returned HTTP200 without reseeding or
restarting; non-adaptive frontend remains available at localhost8000.
No production code, dataset, raw run, paper or repository-wide source folder
was changed by this documentation task. No commits/pushes.

Independent documentation review found no important issues. Clarified that
A+B's five-query workload totals are averaged across blocks, not per-query
means. A proposed Windows CLI warning was checked against source: package init
does install WindowsSelectorEventLoopPolicy, so the command remains valid with
that dependency documented rather than incorrectly marking it Unix-only.

## 2026-11-21: Official JOB preparation and native feasibility pilot

User approved official research workloads runnable locally, starting with JOB;
AdaptiveShop remains the application demo. User explicitly declined a worktree
and requested a new branch plus commit/push of all previously uncommitted work.
Branch `feat/official-job-benchmarks` checkpoints prior controller/experiment/
research assets at `e6130df`; isolated tooling followed at `75b624e`, with an
authenticated-archive metadata compatibility fix at `74d552f`.

Official SQL/schema/index assets are pinned to JOB repository revision
`a39603662e023e449cb2121997a5034df9e02ebf`: all113 queries, not the three-query
legacy sample plus synthetic placeholder. Original IMDb archive is1263193115
bytes; SHA-256 `25f9d893c54f903366e0c263f88db0d429dbc2b159d4987ebc1e203242a7e988`.
The initial TLS transfer reset after819003051bytes; ETag-guarded HTTP206 recovery
into a separate tail file reconstructed an archive matching an independent full
verified HTTPS retrieval. Failed partials/headers and recovery evidence remain.
The archive's `schematext.sql` companion stays inside the tar and is never run.

New allowlisted databases `metaquery_job_primary_v1` and
`metaquery_job_shadow_v1` each contain74190187rows across21tables with44valid
indexes. Exact cross-instance counts and fixture markers match. Sizes after
import:9122890255/9123349007bytes; setup wall times274.53/171.14seconds.
Original shop/synthetic counts remain unchanged. Frozen optimizer/application/
earlier experiment sources match checkpointe6130df.

Independent review found a libpq hostaddr/service routing gap; regression tests
failed before the shared strict-route fix. Curl now ignores local config to
preserve verified-TLS requirements. New tests also cover archive companions,
unsafe members, manifest tampering, partial-file preservation and pilot bounds.
Pre-pilot verification:170unit/integration tests passed; scoped Ruff clean.
Shop tests were not run because they reseed data.

The first idle gate caught shadow autovacuum and held the pilot. A later gate
found no competing active queries. The primary native-only pilot is now running:
one pass over113queries,30-second statement bound,45-second child bound and a
soft30-minute launch deadline. Raw root:
`experiments/results/job-official/native-pilot-2026-11-21/`.
This is a diagnostic, not candidate evaluation or evidence of optimizer benefit.
Complete results and any timeouts must be recorded after the job finishes.

### JOB native pilot completed

All113queries were attempted in253.36seconds.112completed;26c failed with its
30-second statement timeout (wall30.04seconds), retained without trimming or
reclassifying it as a completed latency. Every completed query returned one
aggregate result row and a recorded hash. No alternative plan was executed,
so this is not evidence of cross-plan correctness or optimization benefit.

Successful-query client query/fetch latency only: minimum7.12ms, median298.06ms,
nearest-rank P957235.28ms, maximum12282.27ms(6d). Successful query time totals
163.22seconds; separate successful EXPLAIN time totals2.06seconds. Block elapsed
also includes the timeout, worker startup/connections and processing. One
observation per query with uncontrolled/warming cache is a feasibility
distribution, not a replicated benchmark-performance estimate; the timeout
must remain visible alongside successful-only percentiles.

The saved113-query inventory is exact; every recorded runtime/runner source
hash and the asset-manifest hash still matches. Machine-readable summary:
`experiments/results/job-official/native-pilot-2026-11-21/diagnostic-summary.json`.
Native feasibility is established under the declared limits. Candidate/full-cost
evaluation needs a separately approved protocol; no Bao/Lero reproduction,
learned training or profitability claim is made.

### Bounded JOB comparison implementation (launch pending)

User approved the two-hour bounded production-controller comparison design,
then its implementation plan and native execution on the current branch without
a worktree. New experiment-only `experiments/job_bounded/` adds frozen contracts,
isolated production replay workers, parent-enforced deadlines, durable raw events
and an offline projection analyzer. No production optimizer/shop/earlier protocol
source was modified.

TDD covered protocol/provenance, strict paid-wall costs, both projection
boundaries, original gate/ranking/repetitions, primary/shadow result parity,
validator-versus-client timeout distinctions, held-out censoring, policy
attribution/lifecycle, deterministic ordering, full113-query reporting and
non-cooperative worker termination. Read-only integration diagnostics checked
the existing isolated fixtures, native hash convention and transaction rollback.
No candidate SQL benchmark or seeded/reset dataset was used during testing.

Pre-review source gate:218unit/integration tests passed; scoped Ruff clean.
After the final freeze-clock and line-ending fixes,51focused bounded tests
passed with scoped Ruff clean.
This is implementation evidence, not performance evidence. The actual JOB
comparison remains unlaunched until independent review, final source/protocol
freeze and explicit launch approval. Earlier native-pilot evidence is retained
separately and is not reused as admission or held-out samples.
# 2026-11-21 — bounded official JOB replay

The frozen first-round controller completed one 4,383.5-second collection
across all 113 query identities: 74 gate skips, three heuristic skips, 35
rejections, one admission timeout (`26c`), and no promotions. Paid P/S/E
amounted to 652.562/3,730.953/0 seconds, respectively. The 112 evaluable
unpromoted queries have zero projected recurring saving; the censored timeout
precludes a whole-workload projection. Among 105 candidate validation results,
34 exceeded 5% speedup; these are in-sample candidate observations, not
held-out deployment evidence.

The first collection root was preserved after an `invalid_checkpoint` abort
caused by mutation of earlier event snapshots; event sealing was fixed before a
fresh run. The host's WSL page cache was dropped before the completed run to
pass the unchanged memory preflight. The offline analyzer subsequently needed
a CRLF/raw-manifest authentication fix and requires the pinned asset directory
for this older normalized snapshot. Its current source is not authenticated
against the collection-time analyzer hash; other collection sources remain
checked. Local raw evidence and summary are gitignored. See
[paper draft](job-proof-of-concept-paper.md) for boundaries and limitations.
