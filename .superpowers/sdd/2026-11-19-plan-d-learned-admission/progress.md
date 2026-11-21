# SDD ledger — plan: docs/superpowers/plans/2026-11-19-plan-d-learned-admission.md

Baseline: b16fcf9 plus all preserved dirty controller/A+B work; branch feat/plan-d-admission.
Spec and plan read. Windows: use equivalent direct pytest/ledger steps (bash task scripts unavailable).

Pre-flight:
- Task 1→2 shares complete opportunity schema/probe costs/group registry.
- Task 2→3 shares immutable raw checkpoint and complete/partial status.
- Task 3→4 requires a positive/negative template-diversity gate BEFORE real model fitting.
- Task 4→5 shares saved grouped predictions/cost boundaries if activated.

Ruling: branch in place as approved plan requires — clean HEAD worktree omits uncommitted A+B helpers — cost if wrong: selective staging required later.
Ruling: preserve progress scratch and no commits — plan explicitly requires commit approval — cost if wrong: handoff must preserve uncommitted files.
Ruling: per-block soft deadline is checked before/after each atomic probe query/plan, paired validation and fresh execution; final overrun is charged and block marked incomplete — prevents silent expansion — cost if wrong: pilot can terminate without trainable data.

Tasks:
- [x] 1 schema, labels, costs, grouping (TDD)
- [x] 2 paid probes, bounded collection, live isolation (TDD)
- [x] 3 pilot, readiness, conditional replication — v2 complete11queries/11000correct; zero positive groups, feasibility stop.
- [x] 4 conditional learning — SKIPPED as required after failed diversity gate; no models fitted.
- [x] 5 verification, independent review, docs, graph — v2 tests/review green; outcomes saved, final verification below.

Task 1: complete — eight missing-module RED failures → eight GREEN schema/group/cost tests.
Task 2: initial seven missing collector RED failures → 15 GREEN new unit+DB tests.
During replication-guard RED test, missing guard accidentally entered a read-only collection in pytest temp output. Canceled only its owned test subprocess; no writes/fixtures were changed. Corrected the unit test to deny get_settings at the I/O boundary, so future failure is fast and Dockerless. Not pilot evidence.

Setup-cost and pre-pilot replication guards reproduced RED and fixed GREEN. Combined unit+integration suite: 110 passed. Scoped Ruff clean. SELECT1 smoke on 2026-11-20 completed (two fresh observations/branch), explicitly excluded from training/readiness.
Review launched before pilot. No threshold or route changed from approved protocol.

Fresh-context review found four Important guards missing. Reproduced RED: fabricated inventory can pass; selected-name lacks confirmation; failed pair continues to second measurement; block identity unchecked. Fixed GREEN: require eleven registered queries, independent phase IDs, complete paid probes, verified confirmation and three discovery pairs; compare fixture SQL/registries across replication; validate seed/purpose/source/protocol; canonical output names bound one seed per study; failed pair blocks all subsequent measurements.
Minor issues fixed in same collection-safety pass: final-persistence deadline check, native/probe sample IDs in validation. Existing reversed-hint isolation is supplied by reused A+B integration tests.
Task 1+2 scoped tests: 23 passed; scoped Ruff clean. No changed frozen thresholds/routes.

Final pre-pilot suite 116 passed; scoped Ruff clean. Smoke-v2 complete.
Task3 pilot launched in sh_1f737be340011rcYcdK7i9C1vl on 2026-11-20, root experiments/results/learned-admission/pilot-2026-11-20/run-42.
Task3 BLOCKED/STOPPED: declared soft deadline after a 5798.376-second client query/fetch stall. Block elapsed5890.375s, scan_rare complete1000 fresh correct, scan_medium incomplete157/branch. Server pg_stat maximum scan execution3599.32ms. Cause consistent with client/host interruption, not proven. No retry/increased limit. Preserve artifacts; readiness unassessed.
Task4 NOT ACTIVATED: no passed complete pilot, no models fitted.
Ruling: stop and request explicit approval for any new unchanged-protocol pilot — spec forbids silent reruns of failed/partial evidence — cost if wrong: delayed experiment, but no invalid training data.

User explicitly approved rerun. Protocol and all source hashes match the interrupted run; both DBs healthy and idle before launch.
Authorized rerun RUNNING: sh_1f7ab8faf001jLS1tDPyT8BSxj, root experiments/results/learned-admission/pilot-2026-11-20-rerun-1. Original artifacts preserved; unchanged deadline/rules. Seeds43/44 remain conditional on complete passing pilot; no model fitted.

Authorized rerun STOPPED after 9 complete queries/9000 correct fresh observations. inventory_turnover failed ordered hash despite same120rows. Diagnostic independently reproduced BOTH exact archived hashes and equal multisets/different order. No checker relaxation or silent SQL edit. First positive full-cost opportunity: join_selective nestloop-only H100+412.33ms after probe/search, observed break-even89reps; single block only. Other eight complete H100 negative. Pilot incomplete/readiness unassessed; no replication/training.
Documents/results updated. Task4 remains unactivated. Any order-aware protocol change needs explicit approval.

User approved versioned deterministic fixtures and tests. Added experiment-only analytics-ordered-v2 and protocol-v2; live SQL/v1 protocol/hash criteria unchanged. 14 missing-feature RED failures → 15 new GREEN tests; full suite131passed, scoped Ruff clean. Fresh reviewer: no important findings. Graph1232nodes updated with SQL/parser semantic-label warnings. No full v2 pilot launched; request approval before a new v2 study. No historical artifact overwritten and no commits/push.

User explicitly approved v2 launch. RUNNING sh_1f93ed4fe001mzB46yk91W11DU (PID16520); root experiments/results/learned-admission/ordered-v2-pilot-2026-11-20. Healthy idle DBs verified; thresholds unchanged; pilot failure stops all replication/fitting. No source changes/tests/other benchmarks during collection.

V2 finished273.32s: 11completeopportunities/11000correct fresh; no invalid evidence. PrimaryH100 positivegroups0, negativegroups8, no acceptedconfigurations. Three expensive queries have10/10wins but projected fullcost negative; no training/replication. Always-action mixture netH100=-13179.78ms (H20=-12998.86,H500=-13776.31). Savedfeasibility-summary.json. Plan's gated-stop path complete; no tuning/commits/push.
