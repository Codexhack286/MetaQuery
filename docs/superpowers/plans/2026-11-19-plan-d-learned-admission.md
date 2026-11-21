# Plan D: Bounded Learned Admission Implementation Plan

> **For agentic workers:** Use `executing-plans` to implement inline with TDD. Follow the conditional data-feasibility stop: stopping after a failed pilot is a completed experiment, not permission to manufacture positive labels.

**Goal:** Test whether an interpretable admission gate improves held-out full-action net benefit over native, static and economic baselines, but only if a bounded pilot supplies credible positive and negative opportunity labels.

**Architecture:** A new experiment package wraps the existing A+B read-only measurement and fixed confirmation primitives without modifying them. It collects paid admission probes, invokes a frozen two-configuration action, and measures new native/action execution streams. Training/evaluation is conditional on pilot readiness and uses grouped, training-only preprocessing/model selection.

**Tech stack:** Python 3.11+, psycopg, existing scikit-learn/numpy/sqlparse, pytest, uv. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-11-19-plan-d-gate-feasibility-design.md` (approved design). Audit: `experiments/results/plan-d-audit-2026-11-19/audit.json`.

## Global constraints

- Preserve all dirty/untracked work and A+B artifacts; do not reset, stash, clean, commit or overwrite another contributor's work.
- No production controller/shop changes, safety relaxation, live deployment, fixture reload or external benchmark download.
- No raw experiment results committed; unique output roots and immutable manifests.
- No training on v4 `promoted`, missing-cost-as-zero labels or A+B unhinted timing noise.
- Primary horizon **100**; secondary prefixes **20, 500**, reported separately, never added together.
- Three native admission probes plus one native plan acquisition are paid by every non-native gate, even when it abstains.
- Underlying action reference horizon **100**, discovery budget **2,000 ms**, two candidates, three discovery pairs each, independent ten-pair confirmation.
- Confirmation: exact row/hash checks in all pairs, stable baseline, at least 9/10 strictly positive pair savings, >5% median improvement, projected savings above search+confirmation cost. No runner-up retries.
- One pilot block of all 11 queries, then at most two additional process blocks if readiness passes. Seeds 42,43,44; order only, not new data.
- At most 33,000 fresh primary executions; at most 34,155 workload executions including probes/discovery/confirmation, plus 1,089 plan-only EXPLAIN calls.
- Soft **30-minute elapsed limit per process block**, checked between atomic steps; record overruns/partial output, never silently resume with a larger limit.
- No tests, competing benchmarks or adaptive background traffic during collection.
- No model fitting on real data before feasibility passes. Synthetic unit tests may fit toy models.
- Production and historical source files are read-only for this task. No commits/pushes/merge without approval.

## Review focus

1. Probe expense must be charged exactly once on search and abstention paths (Tasks 1,4).
2. A positive noisy fallback stream must not become a profitable-search positive label (Tasks 1,3).
3. Horizons, seeds and selectivity variants must not cross template/family splits (Tasks 1,4).
4. Native probes, discovery, confirmation and evaluation require distinct observations with auditable timing boundaries (Task 2).
5. Failed/partial acquisition, time caps and single-class folds must produce explicit stops/fallbacks, not silently favorable samples (Tasks 2–4).

## Workspace and existing interfaces

Current branch at drafting: `feat/validation-budget-ab`; HEAD `b16fcf9` plus dirty controller work and untracked A+B implementation. Create `feat/plan-d-admission` in the same checkout after inventorying the tree. A clean worktree from HEAD alone omits required A+B helpers.

Existing interfaces to import, never edit:

- `experiments.validation_budget.measurement.measure_pair(conn, sql, hints, candidate_first, timeout_ms=30000) -> PairSample`
- `experiments.validation_budget.measurement.execute_fresh(conn, sql, hints, timeout_ms=30000) -> dict`
- `experiments.validation_budget.runner.optimize(method, candidates, config, measure, native_screen, checkpoint=None) -> dict`
- `experiments.validation_budget.models.ExperimentConfig`, `PairSample`
- `experiments.validation_budget.policies.confirm`, used by `optimize("fixed3", ...)`

Each measure_pair also purchases two plan-only EXPLAINs. Force-rolled-back
savepoints reset SET LOCAL. Fresh execution wall time includes settings, fetch,
hash and transaction work. Reuse these boundaries; never mix server execution
time with primary client time.

## Files and responsibilities

- Create `experiments/learned_admission/__init__.py`.
- Create `experiments/learned_admission/protocol.json`: frozen inputs/defaults.
- Create `experiments/learned_admission/dataset.py`: opportunity schema, groups, labels, features and readiness.
- Create `experiments/learned_admission/collect.py`: acquisition, bounded action, fresh streams, checkpoint/manifest/CLI.
- Create `experiments/learned_admission/evaluate.py` **only if the pilot passes**: baselines, nested grouped evaluation, output tables.
- Create `tests/unit/test_learned_admission.py`.
- Create `tests/integration/test_learned_admission_db.py`.
- Create `docs/learned_admission_experiment.md`; append `docs/research_log.md`.
- Do not edit `experiments/validation_budget/` or replace its results.

## Frozen Plan D decisions

### Action and collection

- Probe primary: three unhinted `execute_fresh` calls and one unhinted `EXPLAIN (FORMAT JSON)` under a read-only transaction, acquired before any search.
- Probe output must include actual wall cost, all raw timings/rows/hashes, acquisition timestamp, raw plan and extracted features.
- Median native latency feature uses the three query/fetch times; costs use complete acquisition wall time.
- Route from native plan tree: any join node => hash-only + nestloop-only; otherwise workers-4-only + setup-cost-100-only.
- Do not use query identity or prior measured winners for routing.
- Action uses the same two candidates for all gate policies and the same `fixed3` search procedure; no gate-specific search or retrospective candidate replacement.
- Full action cost excludes paid admission probes because they are separately charged in every gate-policy total.
- For each opportunity collect both counterfactual actions: do-not-search/native and invoke-search/action-result. This acquisition is benchmark overhead; offline policy replay only charges the branch chosen by that gate.
- After action acceptance/rejection, collect 500 new primary executions on each branch in balanced order. Rejected action-result branch stays unhinted; record its paid search cost regardless.
- Record any output mismatch or failed execution as invalid evidence and preserve its cost; do not fit from that opportunity or silently rerun it.

### Targets and costs

At horizon H, use matched fresh prefix observations:

```
incremental_action_net = native_execution_total - action_execution_total - action_search_cost
y_profitable_search = accepted_configuration AND incremental_action_net > 0

native_policy_net = 0
paid_gate_net = -probe_cost - decision_inference_cost
               + (incremental_action_net if admitted else 0)
```

`always-search` is defined as invoking the same feature-routed action and therefore also pays native feature acquisition. Report offline fitting cost separately; it is not charged once per query. This excludes financial infrastructure costs and remains an offline elapsed-time policy replay, not measured online throughput.

### Baselines and models (freeze before pilot)

- Native/never-search: no probes/search.
- Always-search: same bounded action.
- Static: admit iff median native query latency >= **50 ms**.
- Economic: admit iff `0.15 * native_median_ms * H > 2000 + 20 * native_median_ms`.
  This is an explicit rough rule, not a calibrated truth; never replace its
  constants after seeing labels. It deliberately provides a simple recurrence-aware competitor.
- Logistic regression: `C=1`, `solver="liblinear"`, `max_iter=1000`, `random_state=42`, no class reweighting.
- Decision tree: `max_depth=2`, `min_samples_leaf=2`, `random_state=42`.
- Both admit only when positive-class probability > **0.5**. No threshold search.
- Numeric inputs: native probe median, H, native estimated cost/rows, native join/sort/aggregate counts, parallel flag. Use log1p for latency/H/cost/rows; reject invalid negative/nonfinite acquisition values rather than hide them.
- Logistic: train-only median imputation (retain empty columns) and StandardScaler. Tree: train-only median imputation, no scaling.
- Sample weight = 1/3 for each horizon row, so each opportunity contributes one total training weight. Do not multiply apparent independent sample size by three.
- Choose model using inner grouped held-out **H=100** policy net; logistic wins exact ties. No hyperparameter sweep.

### Groups and readiness

Store two explicit grouping keys, never model inputs:

- Template group: all scan predicate variants together; both join-crossover variants together; each distinct shop analytics query skeleton separately. Expected eight conservative template groups for the 11 fixed queries.
- Generator family: scan-selectivity, join-crossover, AdaptiveShop.

Use a saved allowlisted fixture→group registry plus SQL-content hashes; verify every fixture is registered exactly once. Group copies of the same SQL skeleton together regardless of seed/horizon/source. New fixtures require protocol review, not automatic leakage-prone grouping.

Pilot readiness requires at H=100: accepted and positive action net on at least two distinct template groups, and nonprofitable actions on at least two **other** template groups. Replicas/candidates/horizons do not count as new groups.

Primary diagnostic: leave-template-group-out; stress test: leave-generator-family-out. All horizons and replicas of a group stay in its fold. Inner splits use only outer-training template groups.

Single-class outer training => explicit abstain-only fallback, retaining held-out results. Fewer than two inner folds with both classes in their training portions => insufficient model-selection evidence, abstain fallback, no outer-test-driven choice. Record these folds rather than discard them.

## Task 1 — Safe opportunity schema, costs and grouping

**Produces in `dataset.py`:**

- `admission_features(probe: dict, horizon: int) -> dict[str, float]`, strict allowlist above.
- `opportunity_rows(record: dict) -> list[dict]`, three horizon rows with separate accepted/label/net fields.
- `policy_net_ms(admitted: bool, incremental_net_ms: float, probe_ms: float, inference_ms: float = 0.0) -> float`, charges probes on both branches and action net only on admission.
- `pilot_readiness(records: list[dict]) -> dict`, positive/negative group counts and stop reasons.
- `group_registry(fixtures: list[dict]) -> dict`, template/generator keys plus SQL hashes.

- [ ] Write tests first:
  - Native=1000, action execution=600, search=200, probe=30 => incremental net **200**, admitted paid gate **170** before inference, abstained paid gate **-30**, native **0**.
  - Rejected action with noisy +20 execution difference is never a positive-search label; realized continuous target still preserves its timing and cost.
  - Two positive rows from one template are one positive group; three horizons never make three groups.
  - Correctness/measured candidate timing/hash/query/seed/source keys cannot enter features.
  - Missing costs, incomplete streams and duplicate/unregistered fixtures fail explicitly.
- [ ] Run `uv run pytest tests/unit/test_learned_admission.py -q`; watch missing-interface failures.
- [ ] Implement the schema/functions and frozen registry for the exact 11 fixtures.
- [ ] Run the same tests to green and existing `tests/unit`.
- [ ] Record task progress; do not commit without approval.

## Task 2 — Paid probes and bounded collection

**Produces in `collect.py`:**

- `probe_native(conn, sql: str) -> dict`: three native queries, one raw plan, exact cost/features/evidence.
- `route_candidates(plan: dict) -> dict[str, HintSet]`: the two fixed configurations.
- `collect_block(output: Path, seed: int, protocol: dict) -> Path`: immutable manifest and checkpointed evidence.
- CLI: `uv run python -m experiments.learned_admission.collect --protocol <path> --seed 42 --output <new-dir>`.

- [ ] Write failing tests for join/no-join routing independent of query names; paid probes precede search; probe/discovery/confirmation/fresh sample IDs never overlap.
- [ ] Write DB tests for probe read-only enforcement, exact hashes and parameter-free trusted fixtures, stable baseline, settings reset in reversed pair order and unchanged fixture counts.
- [ ] Add deterministic clock tests for 30-minute deadline, final-step overrun charging, aborted current-opportunity persistence and no completion label on truncated prefixes.
- [ ] Implement using existing A+B helpers and atomic checkpointing. Snapshot per-sample/phase costs so an exception cannot erase completed work.
- [ ] Save protocol hash, all involved source hashes (including reused A+B modules), dirty provenance, DB versions/settings/counts, actual two-arm route and order. Reject an existing output root.
- [ ] Stop on integrity failures; no retries of workload measurements. Transient artifact-write retries are allowed and disclosed outside decision timing.
- [ ] Run all unit/integration tests and scoped Ruff before any pilot. No concurrent collection/tests.
- [ ] Verify a separate marked smoke with SELECT 1 and tiny fresh prefixes; never include it in feasibility counts.

## Task 3 — Execute pilot and obey feasibility

- [ ] Freeze `protocol.json` and hashes before collection; no post-label route, threshold, horizon or budget changes.
- [ ] Recheck Docker and existing fixture presence; do not load data. Confirm no competing adaptive workload.
- [ ] Run one process, seed 42, all 11 opportunities, under a new Plan D output root.
- [ ] Evaluate readiness using Task 1 **at H=100 only**.
- [ ] **If readiness fails:** write the label/group counts and exact stop reason, preserve artifacts, skip Task 4 and additional process blocks. Conclude “insufficient positive opportunity diversity for learned-gate evaluation,” not “ML failed.”
- [ ] **If readiness passes:** launch seed 43 then 44 as separate sequential processes, unchanged protocol. Enforce the same deadlines and preserve incomplete blocks.
- [ ] If fewer than the required three complete blocks remain, report feasibility/collection limits and do not manufacture a confirmatory model result.

## Task 4 — Conditional grouped learning and policy replay

**Only after Task 3 passes. Produces in `evaluate.py`:**

- `make_splits(rows: list[dict], grouping: str) -> list[dict]`: saved outer/inner assignments with disjoint groups.
- `evaluate_policies(rows: list[dict], splits: list[dict]) -> dict`: per-opportunity predictions, costs and baseline/model comparisons.
- CLI: `uv run python -m experiments.learned_admission.evaluate --runs <root> --output <new-dir>`.

- [ ] Write synthetic tests first proving held-out rows cannot influence imputers/scalers/model selection; every seed/horizon of a group stays together.
- [ ] Test exact native/static/economic decisions, paid abstention cost, rejected-action negative label, admission threshold equality, single-class fallback and insufficient-inner-fold fallback.
- [ ] Test protocol/source mismatch rejection and duplicate block identities; incomplete/smoke evidence must never silently join training.
- [ ] Implement the two fixed pipelines and grouped train-only selection. Predict held-out samples once; never choose a model from outer-test net benefit.
- [ ] Measure per-opportunity feature transformation/prediction wall cost; separately report offline fitting cost and its exclusion from per-opportunity totals.
- [ ] Report H=100 as primary; H=20 and H=500 as secondary, never pooled. Include native/always/static/economic and both fixed-model diagnostics, plus the training-selected policy.
- [ ] Report opportunity/template/generator counts, class balance, fallback folds, searches avoided, profitable opportunities missed, correctness issues and primary regressions.
- [ ] Report uncertainty descriptively by independent groups/blocks, noting the tiny sample. No iid row bootstrap over correlated horizons/replicas and no broad generalization claim from three generators.
- [ ] If learning does not outperform native **and** the economic rule on held-out full net, state no demonstrated advantage; stop rather than tuning on the holdout.

## Task 5 — Verification, documentation and handoff

- [ ] Run `uv run pytest tests/unit tests/integration -q`.
- [ ] Run `uv run ruff check experiments/learned_admission tests/unit/test_learned_admission.py tests/integration/test_learned_admission_db.py`.
- [ ] Do not rerun destructive shop seeding/tests without permission; no production/shop source changes are part of this task.
- [ ] Fresh-context review of accounting, grouping, bounded collection and stop behavior; reproduce important findings with failing tests before fixes.
- [ ] Write `docs/learned_admission_experiment.md` and append the research log with exact commands, artifacts, readiness results and which conditional tasks ran.
- [ ] Run `graphify update .` only after performance collection finishes; disclose extraction warnings.
- [ ] Preserve A+B negative findings. Preserve raw archives and dirty source baseline.
- [ ] No deployment, merge, push or novelty claim. Leave task-owned changes uncommitted until approved.

## Done means

Either:

1. A fully audited pilot fails the declared label-diversity/collection gate and the experiment stops with a useful, documented feasibility result; or
2. Three unchanged complete blocks support a leakage-controlled exploratory gate comparison, with all baselines/costs/limitations reported.

Successful code/test execution is not evidence that ML helps. A null/insufficient
result is an acceptable endpoint and must remain distinct from a positive result.
