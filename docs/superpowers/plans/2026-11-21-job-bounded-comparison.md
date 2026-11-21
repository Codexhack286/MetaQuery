# Bounded Frozen-Controller JOB Comparison Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build an experiment-only replay of the unchanged production controller on official JOB, with complete paid costs, fresh verification and enforceable collection deadlines.

**Architecture:** A parent process owns the exact workload inventory, deadline, durable records and cost ledger. Short-lived workers acquire admission samples or instantiate the existing controller for one first-round search and its immediate held-out evaluation. An offline analyzer reports coverage and hypothetical profitability without changing production decisions.

**Tech Stack:** Existing Python3.11+, psycopg, asyncio, Pydantic settings/models, PostgreSQL17, Windows subprocesses; no new dependencies.

**Spec:** `docs/superpowers/specs/2026-11-21-job-bounded-comparison-design.md` (approved).

## Global Constraints

- Preserve `adaptivedb/`, `shop/`, official SQL/schema/indexes, previous experiments and raw evidence byte-for-byte.
- Use `feat/official-job-benchmarks` in this checkout; user explicitly declined a separate worktree.
- Native inline execution is the already chosen method; one fresh whole-change review before launch.
- Only `metaquery_job_primary_v1` / `metaquery_job_shadow_v1` on their configured instances; reuse strict libpq routing guards.
- Pin original113queries/revision/archive/manifest; do not use pilot latencies as current samples.
- Freeze production settings: rule gate500ms/5per-minute; synthetic replay60per-minute; estimated cost100ms; portfolio8; validation candidates3; repetitions3; effect>5%; decision H20; shadow whole-validation30s and existing statement30s; TTL600s; rollback3.
- Seed42; one block; three admission samples; three held-out pairs after promotion; no additional search rounds.
- Hard7,200s collection cap;45s primary-arm watchdog;1,800s opportunity-worker watchdog, each shortened to remaining collection time.
- Timeout/cost/projection semantics are those in the spec; no learned model, telemetry-matching repair or claimed realized profitability.
- No destructive shop tests, data reloads, statistics/index changes, infrastructure tuning or simultaneous benchmark workloads.
- Implement/test/review now only after plan approval. Freeze final source/protocol hashes, then request separate launch approval.

## Review Focus

- Routing/environment leakage reaches the shop or shared knowledge base: fail before connecting/constructing controller.
- Observer wrappers affect cancellation, candidate ordering, returned results or promotion: delegate unchanged, test actual production behavior with fake I/O.
- A killed worker leaves SQL running or loses partial cost: parent-owned clock, durable events, tagged-backend quiescence gate.
- Cost/projection arithmetic hides acquisition/evaluation work or treats censoring as zero: reconcile P/S/E, reject unknown evidence.
- Deadline truncation silently shrinks113queries or changes a recorded promotion: complete inventory/status census and immutable decisions.

## File map and shared record contract

Create `experiments/job_bounded/`:

| File | Responsibility |
|---|---|
| `__init__.py` | Package marker |
| `protocol.json` | Frozen scientific/operational constants and asset/source identities |
| `contracts.py` | Protocol validation, record checks, atomic JSON, cost/projection arithmetic |
| `worker.py` | Isolated settings, admission SQL, production observers/search, fresh paired reads |
| `runner.py` | Preflight, subprocess/event supervision, scheduling, cleanup, checkpoints |
| `analyze.py` | Offline coverage, costs, projected outcomes and claim boundaries |

Tests: `tests/unit/test_job_bounded_contracts.py`, `test_job_bounded_worker.py`,
`test_job_bounded_runner.py`, `test_job_bounded_analysis.py`;
`tests/integration/test_job_bounded_readonly.py` only for explicitly read-only
isolated-fixture checks. Update only `docs/experiments.md` and
`docs/research_log.md` for this work.

All JSON records have `protocol_version="job-production-first-round-v1"`.
Query record fields: `query_id`, `sql_sha256`, `family_id`, `admission`, `gate`,
`search`, `evaluation`, `costs`, `status`. Distinguish gate skip, heuristic skip,
rejection, promotion, admission timeout, held-out timeout, integrity stop,
worker/client failure and budget-not-attempted. Never collapse them to bool.

Sample fields: unique `sample_id`, `phase`, `status`, `query_ms`, `wall_ms`,
`rows`, `result_hash`, `policy_id`, error type/SQLSTATE as applicable. Missing
measurements are null/absent, not default successful zeroes.

Event fields: increasing `seq`, `query_id`, `sample_id` if applicable,
`phase`, system-wide `monotonic_ns`, `kind`, JSON payload. Write an atomic
durable sidecar before emitting/flushing each JSON-line event to stdout.
Production logs go to a run-local log/stderr, never the event channel.

Costs contain nonnegative `P_ms`, `S_ms`, `E_ms`, attributed parent/worker wall,
phase intervals, and completeness/partial flags. Query-only and server times
are diagnostic subclocks, never summed into wall cost.
Canonical ledger intervals are `{query_id, bucket: "P"|"S"|"E", start_ns, end_ns}`;
they are disjoint attributed segments. Preserve raw nested worker/event spans
separately; the supervisor partitions them before reconciliation, never sums
parent and child envelopes as independent costs.

---

### Task 1: Frozen contracts, provenance and economics

**Files:** Create package marker, `protocol.json`, `contracts.py`, and contracts tests.

**Interfaces:**
- `validate_protocol(protocol: dict) -> None`
- `verify_frozen_inputs(protocol: dict, assets: Path) -> dict`
- `checkpoint(path: Path, payload: dict) -> None`
- `reconcile_costs(intervals: list[dict]) -> dict`
- `project(saving_ms: float | None, costs: dict, status: str) -> dict`

- [ ] **Write failing offline tests.** Cover altered protocol/settings,113inventory
  gaps/duplicates, changed SQL/runtime hashes, manifest mismatch and malformed
  interval overlap/negative costs. Test Windows atomic-replace retries with
  five bounded20ms retries and preserved prior checkpoint on exhaustion.
  Pin arithmetic independently:

  ```python
  costs = {"P_ms": 10, "S_ms": 20, "E_ms": 60}
  out = project(2.0, costs, "evaluable")
  assert out["H20"]["deployment_ms"] == 10
  assert out["H20"]["study_ms"] == -50
  assert out["break_even_deployment"] == 16
  assert out["break_even_study"] == 46
  assert project(None, costs, "heldout_timeout")["H20"] is None
  ```

- [ ] **Run RED:** `uv run pytest tests/unit/test_job_bounded_contracts.py -q`;
  expected missing implementation failures, with no DB/network calls.
- [ ] **Implement contracts.** Reuse `QUERY_NAMES`, `REVISION`, `verify_assets`
  and routing helpers from `benchmarks/job/official.py`, without editing that
  verified setup module. Persist scientific constants plus current raw-byte
  SHA256 of runtime sources, full ordered catalogue and SQL assets. Require
  runtime git-content identity against `15beb27`, not HEAD identity alone;
  record fresh worker/runner hashes at launch after implementation is finished.
  Protocol hash is canonical sorted JSON excluding its own hash field.
- [ ] **Implement disjoint timing/projections.** Attribute admission worker
  startup-through-exit toP; opportunity worker total minus explicit evaluation
  intervals toS; evaluation intervals toE. Include parent phase overhead once.
  Require reconciliation within explicit floating-point tolerance1microsecond,
  with no negative residual clamping. Both K boundaries, H20/H100/H500 and
  strict break-even use the spec; ineligible/partial evidence stays null.
- [ ] **Run GREEN and lint:** contracts tests pass;
  `uv run ruff check experiments/job_bounded tests/unit/test_job_bounded_contracts.py`.
- [ ] **Commit** only this task's package/protocol/contracts/tests.

### Task 2: Observable production replay without algorithm changes

**Files:** Create `worker.py`, worker tests and read-only integration tests.

**Consumes:** Task1 protocol/hash/checkpoint/sample contracts.
**Produces:**
- `isolated_settings(run_dir: Path, query_id: str) -> Settings`
- `admit_sample(settings: Settings, sql: str, sample_id: str) -> dict`
- `async run_opportunity(settings: Settings, fixture: dict, admission: list[dict], emit: Callable[[dict], None]) -> dict`
- CLI `python -m experiments.job_bounded.worker --request <request.json>`;
  request contains identities/paths, not credentials. Credentials stay in
  existing environment/configuration; stdout is the event stream.
  Workers read SQL only from the verified asset inventory; requests cannot
  substitute arbitrary SQL, database names or policy settings.

- [ ] **Write failing offline tests.** Use real production components with fake
  psycopg boundaries, not a replacement search algorithm. Assert settings
  resolve both JOB databases and a query-local SQLite/log path *before*
  Orchestrator construction; construction must never create defaultKB files.
  Assert actual gate receives query/fetch arithmetic mean,60/min frequency and
  unchanged resulting Opportunity fields, including estimated100ms cost.
- [ ] **Add behavior tests.** First-round portfolio/ranking and3repetitions must
  match unchanged source; native/policy pair order follows seed+index parity.
  Observer delegates identical args/return objects and cancellation; complete
  primary/native/candidate rows/hashes must match the primary reference.
  A returned whole-validation `FAILED_TIMEOUT` continues through production
  rejection; a successful hash mismatch raises a harness-specific integrity
  exception that cannot be swallowed by validator's `except Exception`.
  Use a `BaseException` subclass caught explicitly at the worker boundary.
- [ ] **Add held-out tests.** Server timeout retains promotion but stops its
  remaining pairs and marks economics unknown; client deadline is a fatal
  parent condition. Preserve production TTL/runtime-reference/rollback state
  across calls; no policy rehydration or renewed expiry. A missing/mixed policy,
  expired/final-inactive policy or observed rollback makes fixed-policy
  economics unevaluable, without editing the original decision.
- [ ] **Run RED:** `uv run pytest tests/unit/test_job_bounded_worker.py -q`.
- [ ] **Implement settings/worker.** Use an experiment-only Settings adapter
  returning frozen copied nested settings and overridden DB/output paths.
  Do not mutate `.env`, globals, production classes or singleton settings.
  Never call `Orchestrator.run()`/telemetry collection. Tag every worker's
  sessions using a unique `PGAPPNAME` prefix under PostgreSQL's63-byte limit.
  Preserve strict environment route validation.
- [ ] **Implement transparent observers.** Wrap only instance methods:
  candidate search, estimator, validator and its returned `_run_query` calls,
  correctness checks and promotion. Capture ordered commands/ranks/results and
  partial completed arms; do not synthesize unavailable timing/plan fields.
  Keep production `ValidationResult` defaults only inside its raw serialized
  object; normalized evidence must mark unobserved timeout/error fields unknown,
  never interpret default zeroes as measured results.
  Delegate before observing where required to preserve cancellation. Initialize
  existing components once per query; close the run-local SQLite connection
  before worker exit.
- [ ] **Implement fresh reads.** Use unchanged `PromotionController.execute_rows`
  for selected policy and an independent empty-policy instance for native.
  Admission samples may use the same empty-policy path; query_ms is its returned
  query/fetch latency, while outer clocks pay all acquisition overhead. Read
  exact returned rows for the existing SHA256 convention; do not reuse the
  native-pilot JSON-row hash if it differs from `ShadowExecutor`'s convention.
  Emit durable primary-arm start/end and evaluation phase boundaries so the
  parent can enforce45seconds even if the event loop hangs.
- [ ] **Run GREEN:** worker/contract tests and scoped Ruff pass.
- [ ] **Run narrowly read-only integration checks** after inspecting the test
  bodies: use the isolated JOB primary/shadow only, no controller search or
  hinted comparison. Verify fixture identity, read-only DDL rejection, native
  `SELECT 1` hash convention and statement-timeout rollback; SQL tests may not
  seed/drop/change data/settings outside transactions.
- [ ] **Commit** worker/tests only.

### Task 3: Durable bounded collection supervisor

**Files:** Create `runner.py` and runner tests.

**Consumes:** Task1 contracts; Task2 worker CLI/event stream.
**Produces:**
- `preflight(assets: Path, protocol: dict, output: Path) -> dict`
- `supervise(request: dict, worker_dir: Path, deadline_ns: int) -> dict`
- `ensure_quiescent(session_prefix: str, cleanup_seconds: float = 60) -> dict`
- `collect(assets: Path, output: Path, protocol_path: Path) -> dict`
- CLI `uv run python -m experiments.job_bounded.runner --assets data/job-official-v1 --protocol experiments/job_bounded/protocol.json --output <new-root>`.

- [ ] **Write failing offline tests.** Inject process, clocks and DB-monitor
  boundaries: exact seed42 order, entire admission pass before search, no
  repeated admission after a timeout, gate skips retainP/gate cost, and all113
  statuses appear even when deadline prevents the first/last search.
  Existing output/partial root must fail without spawning workers.
- [ ] **Add watchdog tests.** A45s primary-arm expiry stops the block; a30s
  validator timeout event does not. Child timeout is shortened by remaining
 7,200s and1,800s limits. Preserve promotion records/partialE on held-out
  timeout; crash, connection loss, integrity stop and missing/out-of-order
  events never produce accepted/evaluable records.
  Killing a worker must precede tagged-session cleanup; no next work until
  all tagged backends disappear, including idle-in-transaction sessions.
  Cleanup failure after60s stops collection, never cancels unrelated sessions.
- [ ] **Run RED:** `uv run pytest tests/unit/test_job_bounded_runner.py -q`.
- [ ] **Implement preflight.** Verify exact current21table counts across both
  DBs,44valid indexes, marker/hash identity, source/settings freeze and no
  competing active queries, using existing approved isolation guards. Record
  available host/Docker memory/disk and refuse below existing100GiB disk floor.
  No automatic restart, vacuum, cache flush or statistics/resource changes.
  Admission/outcome workers may not connect until this passes.
- [ ] **Implement supervisor.** Use `Popen`, a stdout reader thread and a queue
  with deadline-derived blocking waits; no cooperative-only watchdog. Parent
  records spawn/exit/phase times and reads durable sidecars after worker kill.
  Validate event IDs/sequence/query/policy identities and reject malformed output.
  Monitor only exact run/session prefixes; observe quiescence using read-only
  `pg_stat_activity` checks, bounded1s spacing/60s cleanup. Do not terminate
  unrelated backends. Record cleanup outside collection cap separately.
- [ ] **Implement collection state machine.** Always emit all113records.
  Admission timeout marks remaining probes unattempted and skips that query.
  Both gate/heuristic skips and search rejections preserve actual costs.
  No runtime-driven query sorting/candidate expansion or fallback to Plan D.
  Parent finalization retains last confirmed controller decision, but interrupted
  work is never credited as a completed/evaluable acceptance.
- [ ] **Run GREEN:** all new offline tests and scoped Ruff pass.
- [ ] **Commit** runner/tests only; do **not** run the collection CLI.

### Task 4: Offline reporting, review and frozen launch package

**Files:** Create `analyze.py`, analysis tests; update `docs/experiments.md` and
`docs/research_log.md`.

**Consumes:** Task3 complete/incomplete manifests/query records.
**Produces:**
- `summarize(run_dir: Path) -> dict`
- CLI `uv run python -m experiments.job_bounded.analyze --run <root> --output <report-dir>`.
- A launch package containing approved spec/plan, exact source/protocol/asset
  hashes, effective settings, commands and documented expected stop behavior.

- [ ] **Write failing offline tests.** Use hand-calculated synthetic records.
  Cover P/S/E reconciliation; median paired differences versus difference of
  medians; zero/negative saving; both strict break-evens; H100/H500 cannot
  relabel rejected actions. Timeouts, missing policy attribution and incomplete
  pairs yield null economics, not zero saving or imputed30s latency.
  Test full113coverage/33families, incomplete denominators, duplicated sample
  IDs, changed sources/protocol, forged cost fields, unrecorded costs and
  prohibited whole-workload inference from a subset.
- [ ] **Run RED:** `uv run pytest tests/unit/test_job_bounded_analysis.py -q`.
- [ ] **Implement reporting.** Recompute rather than trust saved projections.
  Separate decisions from held-out observations; present deployment and study
  costs, subset coverage, censoring and costs sunk on unevaluable queries.
  If any query is unevaluable, no whole-JOB net result; never sum horizon
  projections. Mark TTL-exceeding sensitivities, assumed60/min recurrence,
  first-round candidate coverage, shadow/client timing differences and single
  block/three-pair uncertainty. No confidence intervals or realized-profit claim.
- [ ] **Run GREEN and source verification:** `uv run pytest tests/unit tests/integration -q`
  with no benchmark active, after verifying integration tests do not reseed.
  Run scoped Ruff over new package/tests and `git diff --check`. Verify
  `git diff --exit-code 15beb27 -- adaptivedb shop experiments/learned_admission experiments/validation_budget experiments/job_sweep.py`
  is empty. Never run `tests/shop` as part of this task.
- [ ] **Obtain one fresh whole-change review** against spec, plan, source freeze
  and Review Focus. Resolve important findings through RED→GREEN regressions
  and rerun verification; document minor deferrals. No candidate smoke/live
  collection as a substitute for review.
- [ ] **Update graph:** `graphify update .` before any benchmark; disclose SQL
  parser/community-label warnings. Do not refresh while collecting.
- [ ] **Commit/push the harness and final documentation** using the user's
  existing authorization; preserve ignored evidence and original data.
- [ ] **Freeze launch package and stop for explicit launch approval.** Proposed
  new root: `experiments/results/job-bounded/production-first-round-2026-11-21/run-42`.
  If the calendar changes, a dated new root is allowed before launch only;
  scientific/timeout settings are not. Once approved, run serially on an awake,
  idle host and preserve all failures/partial evidence. Do not silently retry.

## Self-review and handoff

Spec requirements map to contracts/provenance/economics(Task1), actual unchanged
decision path and sample integrity(Task2), isolation/budget/cleanup(Task3), and
coverage-qualified reporting/review/launch gate(Task4). Each Review Focus item
has explicit offline tests in its owning task. Shared names/types above are the
consumer contracts; builders should not create parallel alternative schemas.

Key implementation calls: reuse production hash conventions, distinguish internal
whole-validation timeout from external primary watchdog, account evaluationE
without changing the promotion decision, and retain inactive/rolled-back policy
economics as unknown. These enforce the approved design; they do not introduce
new candidate search or relaxed safety rules.

Plan review is the next gate. Preserve native execution, current branch and no
worktree preference; do not ask the user to select those again.
