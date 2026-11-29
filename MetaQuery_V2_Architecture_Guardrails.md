# MetaQuery V2 — Guarded Optimization Architecture and Agent Implementation Contract

- **Status:** Proposed V2 design; not an implemented or benchmark-validated result.
- **Baseline:** Frozen MetaQuery V1 architecture and measured experiments.
- **Primary goal:** Improve optimization *decision quality and net workload performance* without sacrificing correctness, isolation, or native PostgreSQL performance.
- **Non-goal:** Force promotions or manufacture a positive benchmark.

> **Agent instruction:** Stay on `feat/official-job-benchmarks`; do not merge to `main` or create another branch by default. Pin the V1 reference commit and preserve its source, protocols, fixtures, and evidence. Develop V2 separately from the frozen experiment harnesses. A valid V2 outcome may be **no optimization**.

## 1. Verified V1 context and motivation

MetaQuery comprises AdaptiveShop (PostgreSQL-backed e-commerce workload) and AdaptiveDB (external controller). The primary PostgreSQL planner remains authoritative; experimental candidate evaluation occurs on a separate shadow PostgreSQL instance. Candidate validation uses execution timing, row counts, result hashes, and plan hashes. The controller supports transaction-local exact-query policies, a default 600-second expiry, and rollback after three consecutive observations over 10% slower than reference.

The existing AdaptiveShop `/optimize` route is a **display-only, shadow-only full-catalogue demonstration**, not the autonomous controller. It loads shop queries and synthetic `join_crossover` and `scan_selectivity` queries from their JSON fixtures. It evaluates a native baseline, then all non-native `HINT_SETS`, using three repetitions by default and deterministic shuffled candidate order. Its current eligibility checks include correctness, divergent plan, complete samples, a threshold `max(5%, 2 × native MAD%)`, and positive estimated H20 benefit. `EXPECTED_REPETITIONS = 20` is hard-coded in this route. It does not itself promote policies.

V1 evidence to preserve:

- Official JOB controller replay (2026-11-22 `r1`): 324 candidate validations, 194 positive candidate records, 107 above 5%, **zero promotions**, and **4,676.031 seconds** of attributed controller cost. This is distinct from the 4,383.5-second run discussed in the paper.
- TPC-DS Q95: **9.110 seconds median held-out paired saving per execution** for a hash-only candidate; exact results in the reported trials; no production promotion or demonstrated generalization.
- JOB-Complex Q22: approximately **20.092 seconds native vs 0.970 seconds candidate** in a candidate-only comparison; requires independent validation before economic acceptance.
- A+B full-cost replay: **62,500 correct executions**, native won the tested equal-query mixture at all declared horizons through H500; zero accepted configurations.
- Plan D v2 feasibility pilot: 11 queries, 11,000 executions, no accepted group at H100; **no trained model**.
- Final crossover: `join_range` H100 repaid acquisition in each of three blocks (**4.564 s gross**, **+2.227 s after acquisition**, **−14.149 s including the held-out evaluation stage**, all three-block totals). `join_broad` H100 stayed native and lost **3.876 s** to acquisition. H20 and H100 were independent decisions, not additive; this was an exploratory fixture replay, not production telemetry or a workload-wide win.

These observations suggest selective opportunities but **do not** justify blanket exploration, unconditional promotion, or claims of end-to-end speedup.

## 2. V2 invariants (must never be relaxed)

1. **Correctness first.** No candidate with mismatched result hash, row count, error, timeout, or incomplete correctness evidence may be promoted. Result equivalence requires matched data/snapshot and consistent result canonicalization; matching schema alone is insufficient.
2. **Primary isolation.** Exploratory execution and planner-setting sweeps stay on shadow PostgreSQL. Production traffic never executes an unvalidated experimental candidate.
3. **Exact-query scoping.** Any accepted policy is bound to a trusted, registered SQL/query fingerprint, workload regime, and bounded lifetime. Never apply a setting globally or to arbitrary user SQL.
4. **Transaction-local enforcement.** Use `SET LOCAL` within a bounded read-only transaction for eligible primary executions. Ensure cleanup on all error paths.
5. **Native always available.** The native PostgreSQL path is the default and immediate fallback. Failure to optimize is a safe outcome.
6. **No promotion from the UI.** `/optimize` remains display-only unless a separate explicitly approved product requirement changes that boundary. Never silently connect its verdict to production promotion.
7. **Account for all costs.** Search, validation, setup, evaluation, runtime overhead, and policy-monitoring costs must be included in the decision boundary; do not treat candidate-only speedup as net benefit.
8. **Reproducibility and provenance.** Retain original benchmark files, V1 measurements, seeds, versions, fixtures, hardware details, configuration, and run manifests. New results go to versioned V2 paths.
9. **No fabricated ML.** Keep heuristics labeled heuristics. A trained gate is out of scope unless separately justified by data, held-out validation, and measurable improvement.
10. **Fail closed.** Missing metrics, ambiguous fingerprint, drift, missing fixture, incomplete samples, or stale baseline => no promotion.

## 3. Target architecture

```mermaid
flowchart TD
    A[AdaptiveShop and registered SQL] --> B[Primary PostgreSQL native path]
    B --> C[Telemetry collector]
    C --> D[Fingerprint and workload-regime verifier]
    D --> E{Payback certificate}
    D --> R[Historical evidence lookup]
    E -- Certified futile --> N[Native only; log reason]
    E -->|Unknown, gate and budget allow| F[Progressive candidate selection]
    E -->|Unknown, gate or budget rejects| N
    R -- Ordering only --> F
    F --> G[Shadow PostgreSQL experiments]
    G --> H{Correctness and stability gate}
    H -->|Candidate rejected, budget remains| F
    H -->|Integrity failure or budget exhausted| N
    H -- Pass --> I{Horizon-aware full-cost admission}
    I -->|Reject, budget remains| F
    I -->|Reject, budget exhausted| N
    I -- Pass --> Q[Eligible in shadow only]
    Q -->|Later phase, separate approval| J[Quarantined policy / canary]
    J --> K{Online regression and drift monitor}
    K -- Regress / expire / drift --> L[Rollback to native and cooldown]
    K -- Healthy --> M[Scoped transaction-local policy]
    M --> K
    L --> N
    N --> C
```

**Control-plane separation:**

- **Warm loop:** telemetry collection, query frequency estimation, drift detection, policy-health monitoring, rollback and expiry.
- **Deep loop:** optionally certify futility, then use the existing opportunity gate and budget to decide whether to try progressive shadow search. Economic eligibility is not authorization to activate a policy.
- **Demo path:** `/optimize` presents native/candidate evidence from shadow and clearly labels projected vs observed results. It never bypasses controller gates.

## 4. Decision model and horizon policy

Let:

- `delta_i = Tn_i - Tc_i`: native minus candidate time within pair `i` (ms), using comparable timing boundaries.
- `delta_lower`: defensible conservative estimate from the paired differences. Report the median of the differences separately; do not substitute a difference of arm medians.
- `C_acquire`: all per-opportunity search, validation, setup, and confirmation costs (ms), including unsuccessful candidates allocated under a declared accounting rule.
- `C_operate(H)`: projected runtime/monitoring overhead over H future executions (ms).
- `C_risk`: conservative uncertainty/risk allowance (ms).
- `H`: **credible future executions within the policy's usable lifetime**, not a free tuning parameter.

```text
net_benefit(H) = H * delta_lower - C_acquire - C_operate(H) - C_risk
break_even_H = smallest positive integer H with net_benefit(H) > 0
```

If no supported horizon yields strictly positive net benefit, report break-even as unknown or unreachable, as appropriate. Use independent confirmation blocks and a predeclared uncertainty method; a small-sample minimum may be reported as a conservative statistic, not as a calibrated confidence bound. Reject when evidence is insufficient or the conservative effect is nonpositive. Allocate acquisition and operating costs without overlap, including unsuccessful and skipped attempts at workload level. Report deployment projections and study costs separately: experiment-only held-out measurement is not recurring production expense, and confirmation required to acquire a policy belongs in acquisition.

**Credible horizon:**

```text
H_credible = min(
    H_requested,
    floor(observed_query_rate_per_second * effective_policy_lifetime_seconds * reliability_factor)
)
```

- Start with H20 as the conservative reference; evaluate H50/H100/H250/H500 as **counterfactual sensitivity**, not automatic approval.
- Larger horizons may be used for promotion only if measured query recurrence supports them before expiry and across relevant workload regimes.
- Use sustained deltas attributable to the exact registered query and regime. Do not use lifetime counters for newly visible queries, counter resets, or the current maximum-latency proxy as p95. A reliability factor (initial proposal: 0.5) is an unvalidated forecasting control, not a guaranteed bound.
- If frequency is zero, missing, bursty without sustained evidence, or fingerprint mapping is ambiguous: **no automatic promotion**.
- A projected gain that depends on H500 while only 25 future executions are plausible must be rejected.
- Report both `H_requested` and `H_credible` to avoid hidden optimistic assumptions.

### 4.1 Pre-search payback certificate

Start with bounded batches of registered analytical SQL. For a declared cost boundary and a specific search-and-confirmation procedure:

```text
max_gross_saving = H_upper * native_time_upper
if valid_bounds and max_gross_saving <= mandatory_search_cost_lower:
    CERTIFIED_FUTILE
else:
    UNKNOWN
```

- `H_upper` is a hard upper bound on remaining eligible executions, e.g. enforced by the batch runner. It is **not** `H_credible`; an admission forecast cannot prove futility.
- `native_time_upper` bounds the native time that could actually be saved per call, on the same accounting boundary. A statement timeout alone does not cap client end-to-end time or establish the cost of a successfully completed native arm. Any protocol-enforced bound must specify what happens when it is breached; failed or censored native runs are not evidence of a valid saving.
- `mandatory_search_cost_lower` bounds a cost every admissible search-and-confirmation path must pay, including the fastest reuse path if eligible. A spending cap, historical minimum, or arbitrary added delay is not a defensible floor. Zero or unknown bounds are acceptable findings; do not retrofit the protocol to manufacture certificate coverage.
- Record each bound's source, scope, units, validity, and derivation. A certificate is scoped to this procedure and batch, not a claim about all possible plans. `UNKNOWN` means no proof, not permission to search or promote. Open-ended shop traffic is outside the initial certificate scope.

**Research hypothesis, not a novelty claim:** separating a proof to skip from evidence to try, and combining that separation with evidence-guided progressive search, might lower measured search cost without losing profitable opportunities. Check prior work on cost-aware optimization, plan/evidence reuse, and value-of-information stopping before claiming novelty. If the bounds are too loose to help, report that and test progressive search with reuse independently.

## 5. Layered early-stopping and guardrails

All numeric thresholds below are **proposed starting controls**, not validated optimal values. Put them in a versioned config, record overrides, and tune only against separate calibration data. Apply the most conservative applicable limit.

| Stage | Stop / reject condition | Required action |
|---|---|---|
| Before search | Missing trusted SQL registration, fingerprint mismatch, fixture mismatch, unverified shadow freshness | Skip; log `IDENTITY_OR_FIXTURE_UNVERIFIED` |
| Before search | Valid upper bound on future savings cannot cover a defensible mandatory search-cost floor | Skip; log `CERTIFIED_FUTILE`. Otherwise log `CERTIFICATE_UNKNOWN`; any separate recurrence gate remains a forecast-based decision |
| Before search | Native baseline already below configured latency floor, or query contribution too small | Skip; log `LOW_OPPORTUNITY` |
| Baseline measurement | Baseline fails, times out, or has unstable variability beyond configured threshold | Stop experiment; log `UNSTABLE_BASELINE` |
| Candidate validation | Error, timeout, hash/row mismatch, or incomplete result | Reject immediately; log `INCORRECT_OR_INCOMPLETE` |
| Candidate measurement | Candidate produces same physical plan as native | Do not promote; optionally stop repeated evaluation of equivalent plan hashes |
| Candidate measurement | Paired candidate lower-bound saving <= 0 | Reject; do not spend confirmation budget |
| Candidate measurement | Measured slowdown beyond proposed 10% after minimum paired samples | Stop this candidate early; log `CANDIDATE_REGRESSION` |
| Search family | Proposed 3 consecutive candidate failures or regressions in same family | Close that family for current opportunity; log `FAMILY_STOP` |
| Search budget | Hard cap reached, or next operation cannot fit its remaining budget | Stop all remaining candidates; log `BUDGET_EXHAUSTED` |
| Search value | Defensible upper bound on recoverable gain cannot cover incurred acquisition plus mandatory remaining cost | Stop under the total-payback rule; log `FUTILITY_STOP`. This is not a claim about the incremental value of continuing after sunk costs |
| Economic admission | `net_benefit(H_credible) <= 0` or insufficient evidence | Reject; log `NEGATIVE_NET_BENEFIT` |
| Online canary | Three consecutive observations >10% slower than paired/reference native, consistent with V1 rollback intent | Immediately revert policy; log `ONLINE_REGRESSION` |
| Online canary | Correctness alarm, unexpected plan, timeout increase, missing telemetry, or workload drift | Immediate rollback/fail closed |
| System-wide | Experiment causes sustained primary p95 latency, CPU, memory, I/O, or error-rate degradation above configured guardrail | Pause deep loop, cancel shadow jobs where safe, keep primary native |
| Repeated unprofitability | Entire query family repeatedly fails full-cost admission | Enter cooldown; avoid re-search until drift or evidence changes |

### Suggested budget policy

Define hard caps per **opportunity**, **family**, **experiment**, and **hour**. Suggested initial defaults for calibration, not benchmarks:

- `max_candidate_timeout_s`: min(query-specific safe timeout, 30 s) unless explicit offline override.
- `max_search_wall_time_s`: 60 s for interactive demo; offline experiments use a separately configured, logged budget.
- `max_candidate_configs`: retain bounded catalogue; deduplicate by observed plan hash.
- `max_consecutive_family_failures`: 3.
- `max_online_slowdown_pct`: 10% (V1 rollback threshold).
- `max_online_slowdown_streak`: 3 (V1 rollback threshold).
- `policy_ttl_s`: 600 (V1 default), unless a validated shorter TTL is safer.
- `max_parallel_shadow_jobs`: 1 initially; increase only after interference testing.

**Important:** A 60-second interactive cap is not sufficient for all long-running analytical benchmarks. Such cases should be run as explicitly approved offline jobs, never by silently raising production/demo limits.

### Futility bound (conservative)

Use a defensible upper bound over **all remaining admissible candidates**, including the horizon upper bound, before calling a total-payback stop certified. If no such bound exists, rely on the hard budget rather than pretending to know the best unseen plan. Family-level slowdown and failure stops may still be tested as explicitly heuristic, budget-saving controls.

### Progressive selection and evidence reuse

1. **Look up evidence cheaply.** Key records by trusted SQL and bound parameters, data and statistics revision, PostgreSQL version and relevant planner configuration, workload regime, and measurement protocol version. Record provenance and freshness. An exact, fresh match may prioritize a previously promising candidate; a changed regime makes that record at most a logged exploratory lead. If identity is ambiguous or evidence cannot be attributed safely, use the fixed cold-start order or skip as required by the existing gate.
2. **Screen before executing.** Use bounded shadow `EXPLAIN` to prioritize and avoid needless repeats; evaluate one candidate at a time. Use stable tie-breaking. A structural hash alone is not proof of runtime equivalence: do not deduplicate settings that may change execution behavior without changing the signature.
3. **Confirm before accepting.** Compare native and candidate in balanced pairs under the same read-only snapshot. Define ordered versus unordered result comparison per registered query, preserving duplicates and types; reject nondeterministic or unverified cases. Shadow equality does not establish primary snapshot parity. Reject invalid candidates immediately; stop at the first candidate that passes fresh correctness, independent confirmation, and strict economic admission, or on a hard cap or justified futility stop. Otherwise return native.
4. **Charge reuse fairly.** Record hit, miss, stale, or invalid status and measure lookup, verification, invalidation, storage, and monitoring overhead. Charge evidence acquisition once under a declared workload allocation rule; report cold-start and warm-reuse results separately. History cannot substitute for fresh confirmation or become a guaranteed bound merely because it was measured.

### Sequential measurement safety

Do not accept a candidate on the first favorable timing. Pair native and candidate runs, randomize or counterbalance order, warm up consistently, and record hardware load. Early rejection can be aggressive for correctness failure or severe regression; early *acceptance* must require the full confirmation protocol. Repeated peeking at medians must not be described as a statistically controlled sequential test without a suitable method.

## 6. Canary, promotion, and rollback state machine

```text
NATIVE
  -> SHADOW_EVALUATING
  -> SHADOW_VALIDATED
  -> ECONOMICALLY_ELIGIBLE
  -> CANARY (explicit feature flag; exact registered query only)
  -> ACTIVE (only after canary passes)
  -> EXPIRED | ROLLED_BACK | COOLDOWN
```

Rules:

1. No production canary in initial V2 implementation. First complete offline replay and shadow-only tests.
2. Add canary behind a default-OFF flag. Require explicit operator enablement and a rollback dry run.
3. Canary traffic must be read-only, bounded, and exactly attributed. If safe per-query attribution is unavailable, do not activate canary.
4. Compare to a contemporaneous, independently attributed native reference. V1 instead uses the first successful policy execution as its runtime reference; that detects later deterioration, not an immediate regression against native. Measure actual per-arm p50/p95, timeouts, errors, and resource impact; do not use aggregate `pg_stat_statements` as a per-policy control.
5. Any correctness discrepancy or policy-scoping violation triggers immediate rollback and disables the feature flag.
6. On regression, expire the policy, record evidence, enter cooldown, and prevent instant re-promotion of the same candidate under the same regime.
7. Preserve the native path on exceptions, process restarts, telemetry loss, and policy expiry.

## 7. `/optimize` V2 — UI and synthetic fixtures

**Preserve existing API semantics** (`GET /optimize`, `POST /optimize/run`) unless tests explicitly require a versioned extension.

Current query sources:

- AdaptiveShop analytics registry (`QUERIES`).
- `benchmarks/join_crossover/queries/sample.json` with fixture `join_crossover (synthetic)`.
- `benchmarks/scan_selectivity/queries/sample.json` with fixture `scan_selectivity (synthetic)`.

V2 UI requirements:

- Keep **display-only / shadow-only** warning visible on every result.
- Show fixture status, query ID, native latency distribution, candidate distribution, sample counts, plan divergence, correctness status, candidate family, cost, and exact rejection reason.
- Add **H20/H50/H100/H250/H500 sensitivity view** without changing the actual H20 decision silently. Mark hypothetical horizons as `COUNTERFACTUAL` unless recurrence evidence is available.
- Show `H_credible`, `break_even_H`, estimated one-time cost, conservative net benefit, and the distinction between **candidate-only improvement** and **full-cost improvement**.
- Label the V1 H20 sweep verdict as a per-candidate demo estimate: it does not charge the entire sweep. Keep synthetic examples explicitly labeled and separate from measured benchmark evidence.
- Add visible early-stop reason, number of configurations skipped, and budget consumed.
- Allow user to cancel an interactive shadow experiment; cancellation must not alter primary DB state.
- Do not synthesize favorable timings or replace failures with zero-latency records.
- If a synthetic fixture is absent, return a clear setup instruction, not a false optimizer rejection.

**Potential correctness fix to inspect:** The V1 route adds `res.shadow_latency_ms` to candidate samples whenever positive, even when `res.status` is not passed; the later `failed` flag blocks promotion, but the displayed median can include invalid-run timings. In V2, separate valid and invalid samples and explicitly report exclusions. Also review whether `break_even_repetitions = int(cost/saving)+1` intentionally requires strictly positive net benefit; document that convention.

## 8. V2 code organization (proposed; adapt to actual repository)

```text
adaptivedb/
  admission/
    horizon.py             # credible recurrence horizon
    economics.py           # full-cost accounting and uncertainty bounds
    decision.py            # structured eligibility decisions
  guardrails/
    budgets.py             # time, candidate, and resource caps
    early_stop.py          # regression, futility, and family stops
    circuit_breaker.py     # system-wide kill switch
  evaluation/
    paired_measurement.py  # baseline/candidate paired protocol
    evidence.py            # immutable measurement and decision records
  policy/
    canary.py              # default-OFF policy rollout
    rollback.py            # safe fallback and cooldown
shop/
  routers/optimize.py      # keep display-only behavior
  templates/optimize.html  # transparent evidence and stop reasons
benchmarks/
  v2/
    manifests/
    counterfactual_horizons/
    early_stop_ablation/
    regression_canaries/
    outputs/               # append-only/versioned
config/
  v2_guardrails.yaml
```

The tree above is illustrative, not a scaffolding checklist. Start with a small offline entry point under `experiments/`; reuse `adaptivedb/opportunity/`, the existing candidate catalogue, and read-only paired measurement, journal, and watchdog helpers without editing frozen harnesses. Use fresh gitignored roots under `experiments/results/v2/` for new evidence. Defer runtime, config and UI changes until justified by the offline results. Preserve public interfaces.

## 9. Implementation sequence and mandatory gates

### Phase 0 — Audit and freeze

- [ ] Inspect existing optimizer route, catalogue, shadow executor, correctness checker, controller, policy lifecycle, synthetic fixtures, tests, and benchmark manifests.
- [ ] Pin the V1 commit on the current branch and map archive manifests to their original source, fixture, seed, environment, and cost boundary. Reconcile archived results offline before requesting any fresh database work.
- [ ] Make a bound inventory for bounded analytical batches: which ceilings and floors are enforceable, in what units, at what checking cost, and with what coverage. Check related work. **STOP the certificate track** if it cannot certify meaningful skips without unsupported assumptions; evidence-guided search may continue independently.
- [ ] Before any prospective pilot, confirm an isolated target and passing safe baseline checks. Use `uv run pytest tests/unit tests/integration/test_job_bounded_readonly.py -q`; for demo catalogue coverage only, use `uv run pytest tests/shop/test_optimize.py -k test_hint_sets_and_groups -q`. The full demo test file reseeds databases.

### Phase 1 — Offline counterfactual analysis (no new promotion)

- [ ] Build a replay tool over archived per-candidate measurements, not aggregate-only reports.
- [ ] Recompute eligibility at H20/H50/H100/H250/H500 with identical correctness, effect, noise, and full-cost rules.
- [ ] Report `newly_economically_eligible`, `still_rejected`, `unknown_due_to_missing_data` separately.
- [ ] Require actual frequency/TTL evidence before calling any horizon operationally credible.
- [ ] Reconstruct only evidence available at the original decision point. Train no model; use fixed ordering rules. Build history from earlier blocks only, with no future or test-set leakage. Score certificates and reuse coverage separately. Archived timing can audit decisions but cannot measure the wall time of an alternative search order.
- [ ] Where cost or timing provenance is missing, report the affected case as unknown. Advance the certificate arm only if it covers meaningful expense and the bound check is cheap enough to justify measuring prospectively.

### Phase 2 — Shadow-only guarded search

- [ ] Implement typed decision reasons, evidence lookup, one-candidate-at-a-time selection, valid-sample filtering, and hard deadlines first. Keep family stopping out of the first pilot unless separately ablated. Freeze ordering, freshness, costs, uncertainty method, and thresholds before evaluation.
- [ ] Add paired timing and conservative effect estimation.
- [ ] Test correctness failures, timeout and cleanup, zero/negative saving, unstable baseline, budget exhaustion, drift, stale or mismatched history, `H_credible` truncation, and invalid/missing bounds. At exact cost equality the certificate may reject; without defensible bounds it must abstain. Test that a reuse hit changes ordering but cannot bypass confirmation.
- [ ] Keep all policies disabled. **STOP** on any primary DB side effect or mismatched result hash.

### Phase 3 — Compare V2 against V1 under equal conditions

- [ ] Run one approved matched pilot on isolated shadow: repeated selective, broad, and changing-parameter batches with known remaining counts. Compare **native only**, **fixed-order progressive search**, **progressive plus evidence reuse**, and **reuse plus certificate** (only if it passed Phase 0–1). Include the pinned V1 controller as a matched comparator if its execution and cost boundary can be reproduced; do not present historical timings as a matched control.
- [ ] Record **total end-to-end wall time**, query latency distributions, controller CPU/IO, search cost, correct executions, promotions, regressions, and timeouts.
- [ ] Keep larger TPC-H-compatible, A+B, and TPC-DS studies optional and separately approved. Predeclare the workload mix, blocks, acceptance/regression tolerances, and budget; keep calibration cases separate from held-out claims.
- [ ] Use held-out process blocks/queries for final claims. **STOP** if V2 worsens full-cost workload performance beyond the predeclared tolerance.

### Phase 4 — Optional guarded canary (requires explicit approval)

- [ ] Verify query fingerprint mapping and data-regime attribution.
- [ ] Enable only behind feature flag, with live rollback test and operator approval.
- [ ] Start with one registered read-only query and minimal traffic exposure.
- [ ] **STOP/ROLLBACK** immediately on correctness alarm, policy leakage, sustained regression, or telemetry loss.

## 10. V2 success criteria and stop conditions

**Hard pass criteria (all required):**

- 100% result correctness for accepted candidates in tested cases; no known primary isolation violations.
- No increase in application errors or timeouts attributable to V2.
- No policy promotion from the demo route.
- Lower or equal **full-cost** workload runtime than V1/native in predeclared held-out evaluations, within a documented measurement uncertainty margin.
- Search-cost reduction is reported separately from actual application performance improvement.
- Rejected and skipped opportunities have explicit machine-readable reasons.
- All decisions and experiments reproducible from versioned manifests.

**Global early-stop rule:** If V2 cannot meet correctness/isolation requirements, stop immediately. If two consecutive matched evaluation blocks show a material full-cost regression (proposed >5% relative to the relevant native/V1 control) and the effect is not explained by measurement noise, halt experimentation, disable V2 optimization, and analyze before continuing. Do not keep searching solely to find a favorable run.

**Acceptance of negative results:** If guarded V2 saves search cost but still produces no economically eligible policies, that is a valid result. If native wins, default to native and document the workload conditions under which exploration is not justified.

## 11. Required experiment outputs

Every run must write a machine-readable manifest and append-only results containing:

```yaml
run_id: <uuid>
version: v2
commit: <git-sha>
fixture: <name-and-checksum>
query_id: <trusted-id>
seed: <integer>
postgres_version: <version>
config_hash: <hash>
horizon_requested: 100
horizon_credible: <integer-or-null>
horizon_upper: <integer-or-null>
native_time_upper_ms: <number-or-null>
mandatory_search_cost_lower_ms: <number-or-null>
bound_provenance: <structured-sources-or-null>
certificate_outcome: <certified_futile|unknown|not_applicable>
evidence_lookup: <hit|miss|stale|invalid|not_used>
evidence_record_ids: []
evidence_lookup_cost_ms: <number-or-null>
candidate_order_attempted: []
policy_ttl_seconds: 600
native_samples_ms: []
candidate_samples_ms: []
valid_sample_count: <integer>
result_hash_match: <bool-or-null>
row_count_match: <bool-or-null>
plan_hash_native: <hash>
plan_hash_candidate: <hash>
search_cost_ms: <number>
validation_cost_ms: <number>
other_attributed_cost_ms: <number>
conservative_saving_ms: <number-or-null>
projected_net_benefit_ms: <number-or-null>
decision: <reject|eligible_shadow_only|stop|canary|rollback>
reason_code: <machine-readable-reason>
primary_side_effects_detected: <bool-or-null>
```

Never fill unknown metrics with zero; use null and an explanatory reason. Include process-block metadata and timestamp in actual run manifests.

## 12. Agent operating instructions

1. **Read before writing:** inspect actual repository structure and current tests; reconcile this proposal with existing code.
2. **Plan small changes:** provide a file-by-file implementation plan and list invariants before modifying code.
3. **No silent scope expansion:** do not add new databases, paid APIs, ML models, or distributed components unless requested.
4. **Safety-first execution:** keep primary DB untouched by benchmark experimentation; do not run destructive setup on primary.
5. **Stop on regression:** implement early-stop logic before large-scale benchmark sweeps; do not override safety caps to chase positive results.
6. **No cherry-picking:** preserve failed runs and native wins; use paired, equal-budget comparisons.
7. **No claims without evidence:** distinguish implemented, tested, simulated, and proposed behavior.
8. **Report after each phase:** changed files, tests, measured costs, correctness outcomes, stop reasons, and go/no-go recommendation.
9. **Ask for approval** before activating primary-side canaries, increasing large benchmark budgets, changing policy semantics, or modifying frozen V1 artifacts.
10. **If blocked:** stop and state the exact missing evidence or failing guardrail; do not guess.

### What not to do

- Do not restart or tune the frozen final attempt, change historical artifacts, reseed configured databases, change global planner settings, or merge V2 into `main` as part of this work.
- Do not add a trained model or replace one heuristic with an undocumented score called a proof. Do not use an observed maximum, observed minimum, cost cap, or recurrence forecast as a hard bound. Do not add artificial delay to make the certificate pass.
- Do not treat old evidence as current correctness, use future blocks to rank candidates, pool the smoke with benchmark results, or retune on held-out outcomes.
- Do not turn `/optimize` into a policy actuator, wire V2 into primary routing, or start canaries as part of the initial implementation.
- Do not conflate a faster candidate, lower search spend, positive projected deployment net, and a measured end-to-end win against native. Keep failed runs and report unknowns.

---

### Recommended first agent task

> Start with the Phase 0 bound inventory and archive provenance audit on the current branch. Return a table of candidate bound sources, their assumptions and checking cost, plus a go/no-go recommendation for the certificate. If it cannot help, retain the fixed-order versus evidence-guided progressive comparison. Do not implement runtime changes or start benchmark collection until the offline scope is approved.
