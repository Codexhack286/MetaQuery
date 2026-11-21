# SDD ledger — plan: docs/superpowers/plans/2026-11-19-amortized-benefit-sequential-validation.md

Baseline: b16fcf9 plus preserved dirty tree; new branch feat/validation-budget-ab.
Baseline unit tests: 62 passed.

Pre-flight: Tasks 1→2 share PairSample/ExperimentConfig and measurement timing.
Tasks 2→3 share independent confirmation and a common scheduler.
Tasks 2–3→4 share immutable JSON samples and full wall-time costs.
Task 4→5 shares raw artifacts and report provenance.

Ruling: work on a new branch in place, as explicitly permitted by approved plan — retain dirty runtime baseline without copying or committing user work — cost if wrong: requires selective staging before eventual merge.
Ruling: no commits until explicitly approved, per plan — all task-owned edits remain visible in working tree — cost if wrong: uncommitted work needs preservation at handoff.
Ruling: fixed methods also round-robin candidates under the 2-second cap — avoid candidate-major allocation bias and match shared scheduler — cost if wrong: differs from historical fixed-search implementation, which is not a baseline here.
Ruling: connection setup/metadata is common harness initialization, disclosed separately; static screening, all search, confirmation, hashing and decision overhead are charged per method. Final ledger includes decision function runtime — avoids double-counting nested pair clocks.

Tasks:
Ruling: DB test file is test_validation_budget_db.py — pytest default import mode collides with the same-named unit module — cost if wrong: only documentation commands differ.
- [x] 1 measurement/ledger — RED eight missing-module failures → GREEN eight tests including live isolation/timeout checks.
- [x] 2 fixed replay — RED missing policy/runner → GREEN; independent confirmation/no retry and immutable outputs covered.
- [x] 3 sequential rejection — deterministic rejection/allocation/overrun tests pass.
- [x] 4 replicated experiment — five separate processes, 62,500 correct fresh executions, five complete blocks, no exclusions; negative result documented.
- [x] 5 verification/review/docs — final 93 test gate + clean scoped Ruff; independent review and fixes complete; raw outcomes documented; graph refreshed (1113 nodes), with missing SQL parser and stale semantic-label warnings.

Combined task gate: uv run pytest tests/unit tests/integration -q → 88 passed.
New scoped Ruff → clean. No production files modified.
Fresh-context reviewer launched before expensive final runs, checking measurement validity.

Smoke 1 stopped on Windows transient atomic-replace PermissionError (existing checkpoints preserved; no final evidence). RED regression reproduced reader lock. Ruling: bounded 10×50ms retry only on PermissionError outside measured method intervals — withstand Windows indexer locks without weakening no-overwrite run directories — cost if wrong: up to 450ms harness persistence delay.

Final review (fresh agent) found three Important issues. All reproduced RED:
- incompatible/duplicate protocol aggregation;
- completed first arm erased when second arm fails;
- interrupted optimization loses live method ledger.
Fixed with protocol fingerprints/seed rejection, immediate arm capture, incremental checkpoints (persistence excluded from method timers) and finally-recorded abort cost.
Suite after fixes: 92/92 unit+integration passed; scoped Ruff clean.
Minor fixed: record elapsed discovery budget stop and compare work_mem restoration against original setting.
Ruling: smoke purpose explicitly marked and excluded by final analyzer — prevents mixing diagnostics with evaluation — cost if wrong: smoke reporting must use summarize_run rather than pooled analyzer.
Ruling: final reviewer used default model because tool instructions forbid specifying a model without user request — no behavior change.
Related-work check: CRAN irace page confirms iterated racing/F-race for configuration selection is established (López-Ibáñez et al. 2016, doi:10.1016/j.orp.2016.09.002). No novelty claim.

Added RED→GREEN manifest/query/method-matrix guard. Final suite 93 passed (83 unit + 10 integration); scoped Ruff clean.
Smoke-v3: explicit purpose=smoke, SELECT 1 and scan_rare, all five methods, fresh prefixes complete; no final evidence.
Final protocol SHA256 a95cb80f38a745cd08503dfecfe5b2f25df21bdb368a53c5fcd723326b3cb190.
Task 4: RUNNING — shell sh_1f4499e4c0013HQHTpemGafwLW invokes seeds 42–46 sequentially then analysis automatically. Root experiments/results/validation-budget/evaluation-2026-11-19.
No more performance scripts/tests/graph refresh until it finishes. Do not change experimental source/config mid-run.
Task 5: documentation and focused prior-art check drafted; outcome/graph refresh pending final matrix.
Deferred minors: none. Production normalization and infrastructure-cost accounting are explicitly out of scope, not fixed.

Final matrix completed: no configurations accepted, 15 shortlists, 150 confirmation pairs. Equal-query H500 budgeted net vs native -10163.5ms, vs static -5679.4ms, vs fixed3 -990.6ms, vs fixed10 +724.9ms. No overall benefit at any horizon. Diagnostic: full-catalogue round-robin cap starved all expensive candidates before three pairs. No post-hoc retuning.
Ruling: optional shop replication deferred — primary result fails decision gates and does not justify more host time under unchanged broad search — cost if wrong: no shop generalization claim available.
No commits/pushes/merge; preserve workspace because all changes remain uncommitted per user-approval constraint.
