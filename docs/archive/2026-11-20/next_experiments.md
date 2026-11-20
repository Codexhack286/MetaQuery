# AdaptiveDB: Next Experiments, Instructions, and Constraints

> Archived backlog, consolidated 2026-11-20. This is not an execution queue.
> See [current priorities](../../research_context.md#next-steps-and-optional-backlog).

## Purpose

This document defines the next phase of AdaptiveDB experimentation. The goal is to test whether the current planner-cost false-negative discovery generalizes beyond selective indexed joins, while preserving the system's existing safety, correctness, and measurement discipline.

The current strongest result is a repeatable promotion of a nested-loop candidate in a selective indexed-join workload. The candidate is estimated worse by PostgreSQL but measured faster, with matching result hashes. The next milestone is **one independently validated promotion in a different workload family**, not another round of crossover sweeps.

## Non-negotiable constraints

These constraints must remain unchanged during all experiments.

1. **PostgreSQL remains authoritative on the primary fast path.** AdaptiveDB may observe, validate, and recommend; it must not replace the native optimizer.
2. **No promotion without full validation.** Every promotion requires:
   - matching row counts;
   - matching SHA-256 result hashes;
   - measured speedup over the native observation;
   - positive net benefit after validation cost;
   - satisfaction of the existing amortization / break-even rule.
3. **Do not lower promotion thresholds.** A lack of promotions is evidence about candidate quality or workload construction, not a reason to weaken safety criteria.
4. **Shadow evaluation must remain isolated.** Use `SET LOCAL` for candidate settings during shadow evaluation. Never allow one candidate's settings to contaminate another.
5. **Primary promotion remains session-scoped unless a production-safe policy mechanism exists.** Do not apply global `ALTER SYSTEM` changes as part of this phase.
6. **Validation must be read-only.** Before extending result-hash validation beyond current benchmark queries, enforce read-only execution explicitly.
7. **Post-validation fields must never become model features.** Measured latency, actual rows, result hash, net benefit, and promotion outcome are labels or evaluation outputs, not inputs.
8. **Archive raw evidence.** Preserve raw `EXPLAIN (FORMAT JSON)`, per-trial timings, result hashes, candidate commands, gate decisions, validation overhead, and promotion decisions.
9. **Report uncertainty.** No headline claim may rely on a single trial. Use repeated trials, means, standard deviations, confidence intervals, and break-even calculations where applicable.
10. **Separate candidate-level benefit from end-to-end controller economics.** Do not collapse validation overhead, recurring savings, and one-shot execution time into a single misleading speedup number.

## Priority experiments

### Experiment 1: AdaptiveShop full-path promotion attempt

**Objective:** Determine whether AdaptiveDB can produce a verified promotion on the AdaptiveShop analytics workload, which is structurally different from the selective join-crossover family.

**Workload:**

- Use the existing 11-table AdaptiveShop schema.
- Use the six existing analytics queries.
- Run each query with recurrence horizons of 20, 50, and 100 executions.
- Use at least 3 warm-up runs and at least 5 measured repetitions per arm.
- Repeat each full experiment at least 3 times.

**Candidate policy:**

- Evaluate the existing default, hash-only, merge-only, nested-only, and scan-oriented candidates.
- Add independent candidates for:
  - `work_mem`;
  - `random_page_cost`;
  - `effective_cache_size`;
  - `cpu_index_tuple_cost`.
- Cap candidate evaluation at 2–3 candidates per query.
- Evaluate structurally divergent candidates even when their estimated planner cost is higher.
- Skip candidates that are both structurally unchanged and not estimated cheaper.

**Success criterion:**

- One correctness-verified, repeatable promotion on at least one AdaptiveShop query, confirmed across at least 3 independent full-path trials.

**Acceptable negative result:**

- The gate fires, candidates diverge, but no candidate reaches positive net benefit. Record which candidate features and plan shapes were rejected.

### Experiment 2: Cost-constant candidate expansion

**Objective:** Test whether planner cost constants create useful plan divergence without relying only on hard join-method flags.

**Candidate grid:**

| Setting | Candidate values |
|---|---|
| `random_page_cost` | 1.1, 2.0, 4.0, 8.0 |
| `effective_cache_size` | 1GB, 4GB, 16GB |
| `cpu_index_tuple_cost` | 0.0025, 0.005, 0.01 |
| `work_mem` | Current default, 16MB, 64MB, 256MB |

**Instructions:**

- Apply candidates only through `SET LOCAL` in shadow evaluation.
- Capture baseline and candidate `EXPLAIN (FORMAT JSON)` plans.
- Record estimated cost, plan hash, plan shape, measured runtime, result hash, and validation overhead.
- Treat `work_mem` candidates as relevant only for queries with sort, hash, or spill risk.
- Do not recommend any cost constant globally based on one workload.

**Success criterion:**

- At least one candidate produces a structurally different plan and a repeatable measured improvement.
- The controller promotes it only if the existing net-benefit and correctness rules pass.

### Experiment 3: Regime-shift / drift benchmark

**Objective:** Test re-optimization, rollback, and amortization behavior when the same query template moves between selective and broad execution regimes.

**Workload design:**

Create a deterministic benchmark with two regimes for the same query template:

- **Selective regime:** predicate matches a small fraction of rows; index/nested-loop execution is plausible.
- **Broad regime:** predicate matches most rows; hash or sequential execution is plausible.

**Instructions:**

- Use separate normalized query fingerprints or template identifiers for each regime.
- Run the selective regime first, then transition to the broad regime.
- Run at least 3 transitions.
- Record:
  - gate decision at each regime;
  - candidate divergence;
  - promotion or rejection;
  - regression observations after promotion;
  - rollback trigger and rollback latency;
  - steady-state benefit after transition.
- Require multiple consecutive bad observations before rollback.

**Success criterion:**

- The controller detects the regime change, avoids promoting a stale candidate, and either rolls back safely or declines to promote.

**Do not claim:**

- General drift adaptation from a single transition.
- Production readiness from a synthetic regime-shift benchmark.

### Experiment 4: Statistics-quality perturbation

**Objective:** Create planner uncertainty through controlled statistics variation rather than artificial query construction.

**Instructions:**

- For each benchmark table, run `ANALYZE` with `default_statistics_target` values of 10, 100, and 500.
- For important predicate columns, test `ALTER TABLE ... ALTER COLUMN ... SET STATISTICS` values of 10, 100, and 500.
- Create a stale-statistics condition by changing data distribution, then delaying or omitting `ANALYZE`.
- For every condition, capture:
  - estimated versus actual rows at join and scan nodes;
  - native plan;
  - candidate plans;
  - measured runtime;
  - correctness hash;
  - promotion decision.

**Success criterion:**

- The system identifies an opportunity under poor or stale statistics.
- It avoids promoting a candidate whose benefit disappears after a statistics refresh.
- It does not promote when improved statistics make the native plan already optimal.

### Experiment 5: Curated JOB-style evaluation

**Objective:** Test generalization on realistic multi-join workloads with known cardinality-estimation challenges.

**Instructions:**

- Start with 5–10 curated JOB-style templates, not the full benchmark.
- Select queries with:
  - multiple joins;
  - filter predicates with varying selectivity;
  - indexes relevant to at least one candidate plan;
  - plausible join-order or join-algorithm alternatives.
- Run native, static-threshold, and AdaptiveDB arms.
- Capture full recursive plan JSON for baseline and every candidate.
- Log estimated and actual row counts at join nodes, not only the root aggregate.
- Use a candidate budget of 2–3 candidates per query.
- Require at least 5 trials for any result used in a headline claim.

**Success criterion:**

- One independently validated promotion on a JOB-style query would be the strongest possible generalization result.
- A gate-fire-but-reject result is still valuable as a negative control.

## ML experiments

### Phase 3 offline bake-off

Run only after the next trace freeze.

**Required comparison arms:**

1. Planner-cost-only filtering.
2. Static threshold policy.
3. Random bounded candidate selection.
4. Existing heuristic gate.
5. Simple opportunity ranker or bandit.
6. Oracle upper bound, using measured candidate outcomes only for evaluation.

**Evaluation rules:**

- Use a held-out template split.
- Never train or tune on test templates.
- Use pre-validation features only.
- Report total realized net benefit, validation cost, promotions, false promotions, and missed opportunities.
- Report confidence intervals across repeated splits or bootstrap resamples.

**Allowed models initially:**

- Logistic regression.
- Gradient-boosted trees with small depth and strong regularization.
- Simple contextual bandit.
- Calibrated ranker.

**Not allowed initially:**

- Deep models.
- Reinforcement learning.
- Direct plan prediction.
- Training on the full trace set without a held-out template split.

## Measurement requirements

For every experiment, record:

- PostgreSQL version, container image, host CPU/RAM, Docker/WSL configuration, and database configuration.
- Dataset size, seed, distribution, indexes, and statistics settings.
- Query template, normalized fingerprint, and full SQL.
- Native estimated cost and plan hash.
- Candidate estimated cost and plan hash.
- Estimated versus actual row counts at relevant plan nodes.
- Native and candidate measured runtimes, including all trial samples.
- Validation overhead.
- Result row count and SHA-256 hash.
- Gate decision and reason.
- Promotion decision and reason.
- Net benefit and break-even repetition count.
- Rollback observations, if applicable.

## Reporting rules

Use these metrics separately:

| Metric | Meaning |
|---|---|
| Candidate speedup | Measured candidate runtime versus native runtime for a validated candidate |
| Candidate net benefit | Candidate savings minus validation cost |
| Break-even repetitions | Number of recurring executions required to recover validation cost |
| End-to-end net speedup | Baseline time minus heuristic query time minus optimization overhead, divided by baseline time |
| Gate precision | Promotions divided by gated queries |
| False-promotion rate | Incorrect or regressing promotions divided by promotions |
| Rejection specificity | Correct rejections on negative-control workloads |
| Held-out realized net benefit | Total net benefit on unseen query templates |

Never describe a positive query-time difference without promotion as an optimization win. It may be run-to-run variance.

## Decision rules

### Promote an experiment to headline status only if:

- It has at least 3 independent full-path trials.
- Every promoted candidate passes correctness validation.
- The result includes confidence intervals.
- The workload family differs from selective indexed-join crossover.
- Raw evidence is archived and reproducible.

### Treat a result as a negative control if:

- The gate fires but no candidate promotes.
- Candidate plans diverge but measured performance does not improve.
- Validation cost exceeds plausible recurring savings.
- The native plan is already optimal.

### Stop an experiment if:

- It requires weakening correctness checks.
- It requires lowering the promotion threshold.
- It introduces non-read-only validation.
- It creates cross-candidate state contamination.
- It cannot be reproduced from archived artifacts.

## Immediate next actions

1. Run AdaptiveShop full-path experiments with recurrence horizons of 20, 50, and 100.
2. Add shadow-only cost-constant candidates.
3. Build the selective/broad regime-shift benchmark.
4. Add statistics-target and stale-statistics experiments.
5. Freeze a new trace set only after raw plan capture and candidate budgeting are stable.
6. Run the Phase 3 offline bake-off on held-out templates.
7. Import a small curated JOB-style subset only after the above are stable.

## Current publication framing

Until a second-family promotion exists, use this claim:

> AdaptiveDB is a conservative external meta-optimizer that can detect and safely exploit a reproducible class of PostgreSQL planner-cost false negatives in selective indexed-join workloads, while rejecting non-beneficial alternatives and accounting for validation and amortization cost.

Do not claim:

> AdaptiveDB is a general-purpose adaptive query optimizer.

That broader claim requires independent promotions across multiple workload families, stronger baselines, uncertainty-aware evaluation, and evidence that the learned opportunity model adds value beyond the heuristic gate.
