# Amortized Benefit and Budget-Aware Validation Implementation Plan

> **For agentic workers:** Use the `executing-plans` skill to implement task-by-task. Track the checkboxes below. Implementation and testing will be performed by the next agent, after user approval.

**Goal:** Determine whether measured query savings repay complete optimization cost, then test whether early rejection of unpromising candidates reduces that cost without materially worsening fresh-execution outcomes.

**Architecture:** Build an experiment-only runner with one measurement/accounting backend and interchangeable fixed-budget and sequential-screening policies. Candidate discovery, independent confirmation and fresh primary execution are separate phases. Production controller semantics remain unchanged; this is an explicitly submitted replay, not evidence that telemetry-driven adaptation works.

**Tech stack:** Python 3.11+, uv, psycopg, PostgreSQL 17, pytest, existing HintSet catalogue; standard-library statistics and JSON.

**Spec:** This document records the proposed A+B design from the conversation. Economic framing comes from `docs/gate_decision_formalism.md`; runtime context is in `docs/controller_implementation.md`. User approval of this draft is required before implementation.

## Global constraints

- Do not loosen production promotion, correctness or rollback criteria.
- All experiments belong under `experiments/`; no new application features, ML, online bandit, or schema changes.
- `/optimize` remains shadow-only and display-only; checkout remains unchanged.
- Preserve historical experiment files and the historical seven-arm baseline.
- Every validated sample requires exact row counts and nonempty matching SHA-256 hashes. Use trusted deterministic SQL only.
- Python tests under `tests/unit` must run without Docker.
- Results go to a unique gitignored run directory; never overwrite prior runs or commit raw results.
- Do not run performance experiments concurrently with tests, seeding, other experiments or adaptive background loops.
- Do not tune thresholds or horizons after observing confirmation/test results.
- Report negative results. Do not claim publication novelty without a related-work check.
- No new dependencies are required.

## Starting state and ownership

Last reviewed HEAD: `b16fcf9`; working tree includes substantial uncommitted controller changes and untracked controller replay/tests. The next agent must inspect actual status rather than assuming HEAD contains those changes.

Do not reset, stash, clean, commit or overwrite another contributor's work implicitly. A fresh worktree from HEAD alone would omit the controller changes. Agree on a baseline snapshot or work in the current tree on a new branch while staging only task-owned files. Preserve `dbms_el.docx`, `docs/next_experiments.md` and `research_ref_papers/`.

Latest verification: 62 unit, 4 integration, 30 shop tests passed. Adaptive app startup/analytics smoke passed. Ruff has inherited debt. Both databases held 1M scan rows; recheck before execution.

Verified limitations:

- Registry/telemetry normalization differs for semicolons and placeholders. This plan bypasses that mapping through explicit trusted fixtures; fixing production background adaptation is a separate prerequisite for a later online claim.
- Scan sweep net benefit charges median single-trial cost, not full search/confirmation.
- Existing `process_runs` are repeated connection blocks inside one process.
- Rollback's first hinted primary sample is not a native counterfactual.

## Review focus

1. A timeout or mismatch must retain its cost and invalidate that candidate, not look like a zero-latency success (Tasks 1–2).
2. Candidate hints must not contaminate native measurements when pair order is reversed (Task 1).
3. Discovery winners must not be evaluated on the samples that selected them; failed confirmation must not trigger repeated attempts on the same holdout (Tasks 2–3).
4. Same plan structure can still have different memory/spill behavior; plan hash alone must not eliminate configuration candidates (Task 2).
5. Budget limits, early aborts and partial output must remain auditable, including short workloads that never amortize search (Tasks 1, 3–4).

## Frozen experimental design

### Workloads and horizons

- Primary evaluation: existing `scan_rare`, `scan_medium`, `scan_common`, `join_selective`, `join_broad`.
- Secondary generalization check: six existing AdaptiveShop analytics queries.
- Horizons: **20, 50, 100, 250, 500** actual future executions, taken as prefixes of a fresh 500-execution stream.
- Reference decision horizon: **100** for every adaptive method. It must not see the actual evaluation horizon. Prefixes from one stream are correlated observations, not independent trials.
- One explicit optimization opportunity per query/block; no repeated searches, TTL expirations or regime changes in this initial experiment.
- Initial fixture size: existing 1M scan dataset. Replication at 200k is optional only after the primary matrix is complete and requires permission to reload fixtures.

### Methods

1. `native`: no search, unhinted execution.
2. `static-fixed3`: screen at observed native median >= 50 ms; if admitted, three discovery pairs per candidate.
3. `fixed3`: always search, three discovery pairs per candidate.
4. `fixed10`: always search, ten discovery pairs per candidate.
5. `budgeted`: always enter screening, at most ten discovery pairs per candidate, with the rule below.

The 50 ms static threshold is an explicit experimental baseline, not the production configuration. It is frozen before final runs; report its sensitivity as a later experiment, not a post-hoc replacement.

Every searching method has the same **2,000 ms per-query discovery budget**, checked between complete pairs. All searching methods use the same candidate set and seeded order within a block. A pair may overrun the budget; charge the entire overrun, never censor its cost. Native has no discovery budget or artificial overhead.

Candidate set: all non-baseline configurations in the current canonical catalogue, frozen into the run manifest with exact SET LOCAL commands. Remove only exact duplicate configuration dictionaries, preserving aliases in provenance. Do not remove configurations solely because their structural plan hashes match.

### Sequential rule: conservative scope

Version 1 is **budget-aware sequential rejection**, not a statistically certified sequential acceptance rule.

- Round-robin one measurement pair per surviving candidate.
- After at least three pairs, compute median paired saving `d` in milliseconds and MAD of paired savings `m`.
- Stop allocating pairs to a candidate when either:
  - `d + 2*m <= 0`, or
  - `100 * max(d + 2*m, 0) <= median(pair_wall_ms)`.
- Otherwise continue until ten pairs or the total discovery budget is exhausted.
- The second condition is a heuristic affordability screen, not a confidence bound or a value-of-information theorem. Record exactly which rule stopped each candidate.
- Require at least three valid discovery pairs to shortlist a candidate.
- Rank surviving/eligible candidates by median paired saving; deterministic catalogue name breaks ties.
- Each method chooses at most one candidate for confirmation; if confirmation fails, fall back to native. No runner-up retries.

### Independent fixed confirmation

All methods use **ten new paired shadow measurements** for their shortlisted candidate, irrespective of discovery policy.

- Require correctness in every pair and stable result hashes across confirmation.
- Require positive savings in at least **9 of 10** pairs; zero differences count as non-wins.
- Require `(median(native_ms)-median(candidate_ms))/median(native_ms) > 0.05`.
- Require projected savings over 100 repetitions to exceed **all elapsed discovery + confirmation cost**, including failed candidates and screening overhead.
- Record this as a predeclared engineering acceptance rule. Do not call it a confidence guarantee without checking independence/stationarity assumptions.
- Fresh primary executions still determine whether the selected configuration actually helped.

### Measurement and accounting

- Shadow samples: native/candidate order balanced and seeded; same repeatable-read, read-only snapshot within a pair.
- Use one connection per block/database consistently for all methods. Apply/reset each arm's GUCs in an isolated savepoint rolled back after its sample; merely releasing a savepoint does not undo SET LOCAL.
- Measure query client wall time through fetch for both native and candidate. Hashing and transaction/configuration overhead are charged in pair wall time, not query latency. Do not mix EXPLAIN server time with primary client time.
- Capture planning metadata separately and charge its cost. Warmups and control samples used for decisions are also optimization cost.
- Fresh primary execution uses alternating/randomized balanced native and method trials, deterministic fixtures, and transaction-local configuration. Include policy lookup, SET LOCAL, query/fetch and transaction overhead in execution timing consistently.
- Per method/horizon: `total_ms = full_optimization_wall_ms + sum(fresh_execution_wall_ms[:H])`.
- `realized_net_ms = matched_native_total_ms - total_ms`; report percentage against native and against static.
- Timing ledger phases must not double-count nested intervals. Record connection/setup cost separately and consistently; include method-specific setup in headline total, disclose shared harness initialization.
- Full shadow infrastructure dollars, replication and production contention remain outside this experiment; call the result elapsed-time net benefit, not resource or financial profitability.

## File map

- Create `experiments/validation_budget/models.py`: configuration, raw samples, decisions and ledger schema.
- Create `experiments/validation_budget/measurement.py`: read-only paired measurement and fresh execution.
- Create `experiments/validation_budget/policies.py`: pure fixed/sequential discovery decisions and common confirmation rule.
- Create `experiments/validation_budget/runner.py`: fixture loading, explicit replay, manifests and checkpointing.
- Create `experiments/validation_budget/analyze.py`: cumulative totals, uncertainty and comparison tables.
- Create `experiments/validation_budget/__init__.py`: package marker.
- Create `tests/unit/test_validation_budget.py`: deterministic economics and policy tests.
- Create `tests/integration/test_validation_budget.py`: DB isolation/correctness tests.
- Create `docs/validation_budget_experiments.md`: reproducible protocol and actual findings.
- Append `docs/research_log.md`: session entries; preserve existing content.

## Task 1 — Measurement primitives and complete ledger

**Interfaces**

- `ExperimentConfig`: methods, fixture paths, seed, discovery budget, reference horizon, evaluation horizons, confirmation count, output directory.
- `PairSample`: native/candidate query times, full pair wall time, row counts, result hashes, plan hashes, order, status/error.
- `measure_pair(conn, sql: str, hints: HintSet, candidate_first: bool) -> PairSample`.
- `execute_fresh(conn, sql: str, hints: HintSet | None) -> dict`: full execution wall time plus correctness evidence.
- `realized_net_ms(native_ms: list[float], execution_ms: list[float], optimization_ms: float, horizon: int) -> float`.

- [ ] Write failing unit tests: 100 ms search + five 10 ms hinted executions vs five 20 ms native executions gives **-50 ms** net; ten gives **0 ms**. Short prefixes and missing samples must not silently truncate.
- [ ] Write DB tests that reverse pair order using `current_setting`, prove settings reset, enforce read-only execution, preserve timeout costs and reject hash/row mismatches.
- [ ] Run new tests and verify failures identify missing interfaces.
- [ ] Implement models/ledger and paired execution with server timeout of 30 seconds; catch timeouts as failed samples. Exclude failed candidates from selection.
- [ ] Run unit and DB tests; verify the ledger charges failed work exactly once.
- [ ] Stage only task-owned files; commit when the user has approved commits.

## Task 2 — Plan A: fixed-budget replay and break-even

**Interfaces**

- `run_block(config: ExperimentConfig) -> Path`: saves immutable manifest and checkpointed raw JSON.
- `confirm(samples: list[PairSample], search_cost_ms: float, reference_horizon: int) -> dict`: accepted flag, reasons and measurements; cost includes confirmation.
- `summarize_run(run_dir: Path) -> dict`: full-cost totals for each horizon, first observed break-even and correctness failures.

- [ ] Add failing tests for fixed3/fixed10 allocation, static threshold equality (50 ms admits), confirmation 8/10 rejection and 9/10 eligibility, exact 5% rejection, and confirmation-failure native fallback.
- [ ] Add tests proving discovery samples never enter confirmation or fresh evaluation, no runner-up retry, same-plan/different-GUC candidates remain eligible, and catalogue ordering is identical across methods.
- [ ] Implement explicit trusted-fixture replay for native/static-fixed3/fixed3/fixed10 using Task 1.
- [ ] Save git HEAD, dirty diff digest, catalogue, parameters, seed/order, PostgreSQL version/settings, table counts, timestamps and all sample-level observations in each manifest.
- [ ] Checkpoint after every query/method; retain partial failures and refuse an existing output path. Do not alter fixture data.
- [ ] Verify on `SELECT 1` and one scan query using a smoke configuration, clearly excluded from final evidence.
- [ ] Commit task-owned files after approval.

## Task 3 — Plan B: budget-aware sequential rejection

**Interfaces**

- `next_action(samples_by_candidate: dict[str, list[PairSample]], elapsed_ms: float, config: ExperimentConfig) -> dict`: candidate name or stop, and auditable reason.
- `select_candidate(samples_by_candidate: dict[str, list[PairSample]]) -> str | None`.

- [ ] Add failing deterministic tests: clear losers stop after three pairs; uncertain candidates continue; candidates never exceed ten pairs; total budget halts new pairs; overruns retain actual cost; correctness failures cannot re-enter; fewer than three samples cannot shortlist.
- [ ] Implement the frozen heuristic above as a pure policy, using the same measurement/confirmation code as fixed methods.
- [ ] Test that budgeted discovery cannot accept a candidate directly and that fixed independent confirmation is identical across policies.
- [ ] Add one synthetic noisy-winner scenario showing missed winners are recorded rather than excluded from evaluation.
- [ ] Run all unit tests and DB isolation tests; commit task-owned files after approval.

## Task 4 — Replicated evaluation and honest analysis

**Interfaces**

- CLI: `uv run python -m experiments.validation_budget.runner --config <json> --seed <int> --output <unique-dir>`.
- CLI: `uv run python -m experiments.validation_budget.analyze --runs <parent-dir> --output <new-report-dir>`.

- [ ] Freeze final configuration before running: five separate Python invocations, seeds 42–46, all five methods, initial five scan/join queries, horizons above. Seeds change execution order, not the dataset.
- [ ] Run methods in balanced seeded order; run sequentially on the host. Do not use the implementation smoke to adjust final thresholds.
- [ ] Analyze paired method differences across the five independent blocks. Bootstrap block-level results with 10,000 resamples and fixed seed 42; label CIs exploratory with only five blocks. Never pretend correlated prefixes or within-block trials are independent replicates.
- [ ] Report gross savings, complete optimization cost, fresh net benefit, break-even, number of validations, confirmation rejection rate and post-selection primary regressions.
- [ ] Compare budgeted against both fixed3 and fixed10, and all adaptive methods against native/static at every preregistered horizon. No winner-only reporting.
- [ ] Use longer fixed10 discovery as a reference for missed opportunities, not an omniscient oracle. A candidate evaluated on selection data is not ground truth.
- [ ] Only after the primary matrix, run the six shop queries with the same frozen protocol if runtime permits; otherwise record the missing breadth.
- [ ] Report insufficient evidence if uncertainty is large. A longer-horizon win must be labeled recurrence-dependent; reduced validation expense alone does not prove overall benefit.

## Task 5 — Verification and handoff

- [ ] Run `uv run pytest tests/unit -q` and `uv run pytest tests/integration -q`.
- [ ] Run `uv run ruff check experiments/validation_budget tests/unit/test_validation_budget.py tests/integration/test_validation_budget.py`.
- [ ] Existing shop suite need not be rerun unless shop/production code changes; it reseeds data and needs explicit permission.
- [ ] Document commands, output paths, fixture state, all outcomes, excluded cost boundaries and remaining defects.
- [ ] Append research log and run `graphify update .`; disclose any indexing limitation.
- [ ] Do a focused literature check before labeling sequential rejection a novel contribution. Separate established stopping/caching ideas from this project's measured result.
- [ ] Provide final diff and exact verification outcomes. Do not merge or push without approval.

## Decision gates and success criteria

**A succeeds** if full elapsed-time cost is recovered on fresh executions at a disclosed horizon, reproducibly against native and static. Report outcomes by workload and for a predeclared equal-query mixed workload; one fast query does not establish broad superiority.

**B succeeds** if it reduces search cost and improves fresh realized net benefit relative to fixed policies without hiding selection failures or increasing correctness failures. If it beats fixed10 but not fixed3, state exactly that.

**Neither succeeds** if savings disappear under complete accounting or confirmation. Preserve that result; do not keep extending horizons or retuning the stopping rule until it wins.

Expected effort: roughly 3–5 working days for implementation and an initial matrix, subject to database runtime. Novelty review and publication-quality replication may require more.

## Explicit exclusions

No production normalization fix, automatic rollout, schema/index tuning, bandit training, UI redesign, JOB download, broad lint cleanup, or change to historical result labels. These may be follow-up tasks, not prerequisites for this explicitly submitted A+B experiment.
