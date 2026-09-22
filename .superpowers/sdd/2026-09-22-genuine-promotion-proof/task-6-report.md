# Task 6 Report — Trace dataset builder + ML-readiness gate

Status: DONE
Commit: bb3019d "feat: add trace dataset builder with ML-readiness gate"
Branch: sdd/genuine-promotion-proof (HEAD was 290e986 at dispatch)

## What was done
- Created `experiments/trace_builder.py` verbatim from plan Task 6 Step 3:
  - `build_traces(result_files: list[Path], out_path: Path) -> dict` — reads list-form (or `{"queries": [...]}`) result files, writes one JSONL row per candidate with fields `query_template, selectivity, plan_hash, est_cost, candidate, measured_ms, correct, promoted, validation_ms, net_benefit_ms`; returns `{"num_rows", "num_promoted"}`. `promoted` derives from `cand["net_improvement"]`.
  - `ml_ready(num_promoted, num_templates, trials_per_cell) -> dict` — `ready = promoted>=10 and templates>=3 and trials>=5`, echoes inputs.
- Extended `tests/unit/test_trace_builder.py`, preserving existing `test_adaptiveshop_schema_has_core_tables` untouched; added `test_build_traces_schema` (builds from `experiments/results/join-sweep/results.json`, asserts `num_rows>0`, first line contains `query_template` + `net_benefit_ms`) and `test_ml_ready_gate` (False for 2/1/3, True for 12/4/5).
- Did NOT train any model. `docs/research_log.md` untouched per task constraints (plan Step 5's log-append step explicitly skipped as human-owned).

## Tests
- `uv run pytest tests/unit/test_trace_builder.py -v` → 3 passed (schema-preserved + 2 new).
- `uv run pytest tests/unit -q` → 38 passed, 0 failed.

## Fix-wave (whole-branch review findings, all 4 Important)

Commit: <fix-commit> "fix: wire trace promoted mapping, add split, actual_ms, preset opt-in"

1. `split_by_template` added to `experiments/trace_builder.py`: `split_by_template(traces_path, held_out, out_train, out_test) -> dict` — reads build_traces JSONL, routes rows whose `query_template` prefix (before `":"`) is in `held_out` to test, rest to train; returns `{"train_rows", "test_rows"}`. New `test_split_by_template` (3 synthetic rows, 2 train + 1 held-out) asserts counts + file contents.
2. `promoted`/net_benefit wiring in `build_traces`: `improvement = cand.get("net_improvement", cand.get("measured_improvement", False))`; `correct` keeps `validated` fallback for heuristic files; `benefit_ok = net_benefit>0 OR (no net_benefit key AND no net_improvement key AND measured_improvement)` (None-guarded). Verified: join-sweep `results.json` → 28 rows / 8 promoted (nested_only 1% measured+correct → promoted True); join-crossover `heuristic_adaptive.json` → 14 rows / 3 promoted (backward compat). `test_build_traces_schema` now asserts ≥1 promoted row.
3. `actual_ms` (= measured_ms, None-guarded) added; rows are exactly 11 fields: query_template, selectivity, plan_hash, est_cost, actual_ms, candidate, measured_ms, correct, promoted, validation_ms, net_benefit_ms. Test asserts `"actual_ms"` in first line.
4. `--preset` clobber fixed in `benchmarks/join_crossover/setup.py`: default `None`, only overrides customers/orders when not None; `--customers` 100000 / `--orders` 2000000 defaults preserved; help text updated; parser factored into `create_parser()` for testability. New `test_preset_default_none` asserts preset default None + customer/order defaults.

Tests: `uv run pytest tests/unit -q` → 40 passed (38 preserved + 2 new). `uv run ruff check` clean on all 4 touched files (auto-fixed pre-existing I001 blank-line in trace_builder.py). No adaptivedb/ changes, no model training.

## Concerns / notes (original Task 6, kept)
- Ruff `I001` (missing blank line after `from __future__ import`) fires on the new file — but it fires identically on Task 1's `experiments/proof_harness.py`, i.e. this is the plan-verbatim style, not a regression. Left verbatim per "verbatim from plan Step 3" requirement; non-blocking (tests all pass).
- Pre-existing working-tree dirt left untouched and NOT committed: modified `task-4-report.md`, deleted `docs/AdaptiveDB_AdaptiveShop_Project_Synopsis.md`, untracked `progress.md`, `task-1/2/3/5-report.md`, `docs/ADAPTIVEDB_RESEARCH_CONTEXT.md`, `docs/dbms_EL_idea.md`, `docs/superpowers/`. Commit `bb3019d` contains only the two Task 6 files.
- Semantic note (no action taken): current `results.json` candidates carry no `net_improvement`/`net_benefit_ms` keys, so `build_traces` yields `num_promoted=0` and `net_benefit_ms=0.0` defaults on this fixture — schema test passes, but `ml_ready` on real data will correctly report not-ready until promotion-carrying traces exist. No promotion logic changed.
