# Final Low-Overhead Attempt Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Run one separately frozen, bounded H20/H100 crossover experiment with persistent supervised primary evaluation and complete cost reporting.

**Architecture:** Add `experiments/final_attempt/` without changing the earlier `experiments/challenger/` protocol. Reuse its proven journal, planner, correctness and tagged-session helpers through explicit adapters. A new query inventory, opportunity wrapper, persistent evaluation worker, supervisor, block runner and analyzer provide separately journaled evidence.

**Tech Stack:** Python, psycopg, PostgreSQL 17, pytest.

**Spec:** `docs/superpowers/specs/2026-11-22-final-low-overhead-attempt-design.md`.

## Global Constraints

- Three blocks, seeds 52–54; three trusted fixed SQLs; distinct H20 and H100 decisions.
- 5,000 ms opportunity watchdog; 3,000 ms statement timeout; 120 s evaluation watchdog.
- No production policy, schema/data/GUC changes, reseeding, prior evidence changes or output overwrite.
- No automatic horizon, deadline, correctness or ranking adjustment after results.
- Charge admission, startup, planning, validation, journaling, cleanup and policy application; disclose separate study-only measurement overhead and preflight/report exclusions.
- Matching result hashes and exact row counts are mandatory; incomplete/timeout/cleanup failure is censored, never a win.
- Preserve untracked report artifacts; use a fresh results root. Do not edit frozen source while a run is active.

## Review Focus

- H100 must be an actual separate decision, not an H20 sensitivity projection.
- Matching primary/shadow aggregates cannot substitute for checking every held-out sample.
- Parent deadlines and both tagged-backend cleanup checks must cover worker startup, not just SQL time.
- No worker output can upgrade a missing, truncated or contradictory journal into success.
- Setup, journal and cleanup overhead must be included or reported separately, never silently omitted.

## File Map

- `experiments/final_attempt/protocol.py`: fixed SQL inventory, horizons, seed/order and source hashes.
- `experiments/final_attempt/evaluation.py`: pure balanced sample scheduling and interval accounting.
- `experiments/final_attempt/worker.py`: one persistent read-only primary connection for paired evaluation; per-event journal.
- `experiments/final_attempt/supervisor.py`: process deadlines, tagged cleanup and durable event reconciliation.
- `experiments/final_attempt/runner.py`: preflight, independent opportunity decisions, fresh-root block orchestration.
- `experiments/final_attempt/analyze.py`: offline coverage/correctness/cost verification and descriptive results.
- `tests/unit/test_final_attempt_*.py`: protocol, timing, workers, supervision, runner and analysis tests.

## Task 1 — Fixed protocol and horizon-specific decisions

**Interfaces:** `protocol.QUERIES` maps the three exact IDs to fixed SQL;
`protocol.HORIZONS == (20, 100)` and `protocol.SEEDS == (52, 53, 54)`.
`protocol.source_hashes()` returns sorted path-to-SHA256 mappings.

- [ ] Test exact SQL inventory, no duplicate IDs, deterministic order, fixed watchdogs, source changes and separate horizon decisions. Use a new SELECT variant with `c.customer_id <= 50000`.
- [ ] Run those tests and confirm failure because the new module is absent.
- [ ] Implement immutable constants and wrappers for distinct `run_opportunity(..., horizon=20|100)` calls. Apply the 3,000 ms statement timeout in the new worker, not by editing the frozen challenger worker.
- [ ] Run protocol tests and relevant existing challenger tests.

## Task 2 — Supervised persistent evaluation

**Interfaces:** `evaluation.schedule(horizon, seed)` returns exactly `2*horizon` `(index, method)` pairs with alternating first arm. `evaluation.summarize(events, expected, opportunity_ms, horizon)` returns coverage, native/policy costs, acquisition cost and net only for complete matching observations.

- [ ] Test H20/H100 counts and order, 3,000 ms timeout, transaction-local hint isolation, exact result references, native fallback, and full worker/setup/journal/cleanup expense.
- [ ] Test hard worker timeout, partial journal retention, invalid or inconsistent terminal evidence, and each database's unverified cleanup. No failure may return a profitable result.
- [ ] Run tests and confirm failures before implementation.
- [ ] Implement the persistent worker plus parent supervision and fsynced journal, using only the fixed trusted SQL inventory and the selected catalogue hint. Compare stdout to the durable terminal result.
- [ ] Run all new worker/supervisor/accounting tests, including a real subprocess timeout without database mutation.

## Task 3 — Collection and offline analysis

**Interfaces:** `runner.run_block(output, seed)` creates a new root, performs read-only fixture/setting/index/reference preflight, and records six query/horizon identities. `analyze.summarize(root)` validates all three block journals and returns qualified per-query/horizon results without overwriting evidence.

- [ ] Test preflight mismatch, active sessions, output collision, source changes, interrupted query/horizon coverage, rejected native/native behavior, and one favorable gross validation that is negative after full costs.
- [ ] Run tests and confirm failure.
- [ ] Implement three-block runner and offline analyzer. Persist fixed protocol, source/fixture hashes, preflight snapshots and every started/finished operation; allocate all non-overlapping costs or expose them as study-only expense.
- [ ] Verify that omitted or censored rows cannot produce whole-workload or positive-policy claims.

## Task 4 — Smoke, frozen run and reporting

- [ ] Run non-destructive unit and read-only integration tests plus scoped Ruff; do not run shop seed tests.
- [ ] Run a new-root smoke with one query and a shortened evaluation only; label it smoke and never pool it with the final run. Verify cleanup and raw journal reconciliation.
- [ ] Freeze source/config hashes, then run exactly the approved three blocks into a new results root; do not edit sources during collection.
- [ ] Run the offline analyzer and verify journal completeness, source hashes, cleanup, all six identities per block, and cost reconciliation. Report all results and exclusions; if incomplete, explicitly report the blocker instead of a win.
- [ ] Run `graphify update .` after code modifications. Leave unrelated files and report artifacts untouched.
