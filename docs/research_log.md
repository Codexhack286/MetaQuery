# AdaptiveDB Research Log

This document records implementation decisions, environments, experimental methodology, measured results, and limitations for future research-paper writing. It is intentionally chronological and evidence-oriented. Update it after each substantive experiment or architecture change.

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
