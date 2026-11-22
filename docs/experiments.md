# MetaQuery experiments and evidence

**Canonical results/protocol guide. Updated 2026-11-21.**
Interpretation and claim rules: [research context](research_context.md).
Runtime: [architecture](architecture.md). Startup: [setup](setup.md).

## Current scoreboard

| Study | Evidence | Conclusion |
|---|---|---|
| Historical selective-join controls | Repeated nested-loop improvements, higher planner estimates, matching results | Reproducible candidate phenomenon; whole workloads can still lose after rejected-search cost |
| Replicated scan sweeps | Candidate latency wins at 1M rows; 200k behavior differs | Scale-dependent gross improvements, not full-search net superiority |
| A+B | Five process blocks, 62,500 correct fresh executions | All searching methods lost to native in the equal-query mixture at all declared horizons |
| Plan D v1 | Interrupted run, then nine complete queries and order-sensitive failure | Partial evidence only; one selective-join positive is not replicated proof |
| Plan D ordered v2 | 11 complete queries, 11,000 correct fresh executions | Zero profitable accepted groups at H=100; no replication or model fitting |
| Official JOB native diagnostic | 113 attempted, 112 completed, `26c` timed out at 30 seconds | Runnable locally; no candidate or net-benefit comparison yet |
| Official JOB frozen-controller first round | One block: 113 identities, 112 evaluable, `26c` censored; 74 gate skips, 3 heuristic skips, 35 rejections, 0 promotions | No deployed-policy savings measured; P 652.6 s, S 3,731.0 s, E 0 s |
| Application/tests | Latest unit+integration: 170 passed; prior full shop suite: 30 passed | Functional/test evidence, not optimizer superiority |

No trained ML benefit, realized official JOB improvement or broad
native-PostgreSQL defeat is established. The authoritative detailed chronology
remains [research_log.md](research_log.md).

### Fresh million-scale native diagnostic (2026-11-22)

A second native-only pass ran all 113 published JOB identities against the
isolated primary database. It completed 112 queries and timed out `26c` at
30 seconds. Across successful queries only, median client query/fetch latency
was 323.33 ms, P95 was 7.575 s, and maximum was 16.221 s. The successful
query/fetch total was 179.377 s and the complete block elapsed 272.959 s.
This is a large-workload feasibility run, not an optimizer comparison:
it establishes no candidate saving, policy promotion, correctness equivalence,
or full-cost profitability. The raw result and summary are preserved under
`experiments/results/job-official/native-pilot-2026-11-22-r1/`.

## Benchmark status

### TPC-DS scale-1 held-out confirmation (2026-11-22)

A DuckDB-generated TPC-DS scale-1 fixture was imported into isolated
`metaquery_tpcds_primary_v1` and `metaquery_tpcds_shadow_v1` PostgreSQL
databases. A ten-query, seven-arm candidate pilot found query `95` as the
strongest candidate, with hash-only median native 11.343 s and candidate
2.251 s (9.092 s paired saving).

Five fresh balanced held-out pairs then confirmed:

| Pair | Saving |
|---:|---:|
| 1 | 9.137 s |
| 2 | 8.918 s |
| 3 | 9.015 s |
| 4 | 9.110 s |
| 5 | 9.181 s |

Median held-out saving was **9.110 s**. All five pairs matched exact row counts
and result hashes, and all five changed the structural plan hash.

This is a **potential promotion**, not an accepted policy: full search,
three-repetition confirmation, complete validation overhead and H20/H100/H500
net-benefit accounting have not yet been applied. At least it provides the first
candidate dataset where fresh held-out evidence strongly supports native-plan
divergence and repeated gross benefit. Raw evidence is
`experiments/results/tpcds/heldout-q95-hash-2026-11-22-r1.json`.

### TPC-H-compatible final negative control (2026-11-22)

The existing local TPC-H-compatible generator was loaded at scale 10:
30,000 orders and 150,000 lineitems. It was not the official TPC-H data or
official TPC-H dbgen workload.

Three analytical queries were run with five trials per arm on the shadow
database. All row counts and result hashes matched native. The observed fast
arms did not create a divergent plan:

| Query | Fastest correctness-matching arm | Native median | Arm median | Saving |
|---|---|---:|---:|---:|
| revenue_by_nation | default / hash-only | 37.897 ms | 35.344 / 35.823 ms | 2.553 / 2.074 ms |
| customer_orders | hash-only | 12.998 ms | 12.058 ms | 0.940 ms |
| part_supplier | seq-only | 29.514 ms | 29.355 ms | 0.158 ms |

Merge-only, nested-only, index-only, and bitmap-only plans diverged but were
slower. Therefore this is a negative/full-specificity control: no divergent
correct candidate is a promotion candidate, and no current architecture result
establishes a TPC-H-compatible full-workload win. The raw output is
`experiments/results/tpch-candidate-sweep-2026-11-22-r1.json`.

### JOB-Complex native and bounded candidate pilot (2026-11-22)

The public 30-query JOB-Complex workload was downloaded at upstream revision
`3c02814a0374072825caba67c8cd909c80c4a5e4` and the SQL inventory was verified
as exactly 30 unique statements. A three-repetition native pilot on the
isolated JOB primary completed 28 queries and timed out `5` and `12` at 30
seconds.

A bounded candidate pilot covered native timeouts `5` and `12` plus slow
native query `23`, with three repetitions of seven hint/configuration arms.
The most promising query was `23`: native median latency was 14.785 ms, while
correctness-matching candidates had:

| Candidate | Median latency | Median saving |
|---|---:|---:|
| merge-only | 9.434 ms | 5.351 ms |
| index-only | 2.074 ms | 12.710 ms |
| seq-only | 1.514 ms | 13.270 ms |
| work_mem 256 MB | 1.453 ms | 13.332 ms |
| random_page_cost 1.1 | 1.426 ms | 13.359 ms |

Candidate hashes matched native rows and SHA-256 result hashes for these five
arms. This is candidate-level evidence from a 3-query subset, not a promotion,
held-out deployment, or whole-workload speedup. Query `12` had no native
median because all native trials timed out; candidate successes there cannot
be attributed a native saving. Hash-only and nested-only had incomplete or
negative evidence in the subset.

The complete all-30-query r3 sweep expanded the candidate evidence: 210 arm
evaluations, 192 correctness-verified arms, and 64 positive correct arm/query
pairs across 14 queries. Native trials had at least one timeout for `11`, `12`,
and `22`. Correct-positive counts by candidate family were:

| Candidate | Correct arms | Positive correct queries | Median positive saving |
|---|---:|---:|---:|
| hash-only | 27 | 13 | 5856.889 ms |
| merge-only | 28 | 8 | 5456.565 ms |
| nested-only | 26 | 8 | 3785.104 ms |
| index-only | 28 | 9 | 4487.323 ms |
| seq-only | 27 | 9 | 4487.885 ms |
| work_mem 256 MB | 28 | 8 | 5663.565 ms |
| random_page_cost 1.1 | 28 | 9 | 4432.242 ms |

The largest single arm/query observation was `22 + hash-only`, with median
native 20.092 s and median candidate 0.970 s, a 19.122 s paired saving. This
result is candidate-only: the sweep used three repetitions per arm, not
process replication, and did not run held-out confirmation or charge complete
search/validation cost. Raw output is
`experiments/results/job-complex/candidate-sweep-2026-11-22-r3.json`;
aggregate output is
`experiments/results/job-complex/candidate-sweep-2026-11-22-r3-analysis.json`.

### Bounded frozen-controller JOB replay (2026-11-22)

A new complete replay ran the unchanged H20 first-round production controller
on the 113 official JOB identities, seed 42, against the isolated primary and
shadow databases. It completed in 4,676.031 seconds:

| Boundary | Cost |
|---|---:|
| P: admission | 710.188 s |
| S: gate and search | 3,965.843 s |
| E: held-out evaluation | 0 s |
| **Attributed total** | **4,676.031 s** |

Outcomes were 72 gate skips, 36 rejections, 4 heuristic skips, and 1
admission timeout (`26c`). No policy was promoted and no held-out policy
evaluation was performed. Among 324 repeated candidate-validation records,
194 were positive and 107 exceeded 5%; these are in-sample candidate
measurements, not promotions or realized policy savings. The offline analyzer
authenticated 112 evaluable identities and preserved the timeout as censored.
Raw evidence is under
`experiments/results/job-official/bounded-2026-11-22-r1/`, with its verified
summary in `bounded-2026-11-22-r1-analysis/`.

### Bounded frozen-controller JOB replay (2026-11-21)

The completed run is locally preserved at
`experiments/results/job-official/bounded-2026-11-21-r2/`; its verified offline
summary is in the sibling `bounded-2026-11-21-r2-analysis/`. Both are
gitignored. At the frozen H20 decision horizon no policy was promoted. Among
105 selected candidate validation results, 34 exceeded 5% measured speedup;
these are not distinct queries or held-out policy wins. `26c` timed out and
prevents a whole-workload projection. Admission started after a WSL page-cache
reset; this is a single-block, synthetic-frequency, first-round study.
The [proof-of-concept paper draft](job-proof-of-concept-paper.md) documents
the accounting, evidence, and limitations.

The analyzer accepts `--assets data/job-official-v1` to authenticate the raw
CRLF manifest and compare it with the run's normalized snapshot. It verifies
collection source snapshots except its own post-collection analyzer source;
review the current analyzer separately. Prior aborted output remains preserved.

### Official JOB preparation (2026-11-21)

The approved [preparation plan](superpowers/plans/2026-11-21-official-job-preparation.md)
uses the original IMDb snapshot and all 113 published JOB queries, pinned to
upstream revision `a39603662e023e449cb2121997a5034df9e02ebf`. New tooling is
`benchmarks/job/official.py` and `experiments/job_native_pilot.py`; the legacy
sample/sweep remains unchanged and is not the full official evaluation.

Destinations are new databases `metaquery_job_primary_v1` and
`metaquery_job_shadow_v1` on the existing instances. Import refuses an existing
destination; failed/partial imports are preserved, not automatically reset.
Assets and hashes live under gitignored `data/job-official-v1/`; preparation
evidence lives under `experiments/results/job-official/`.

All assets are now verified: 113 queries, 21 CSV tables and 138 manifest files.
The 1,263,193,115-byte archive SHA-256 is
`25f9d893c54f903366e0c263f88db0d429dbc2b159d4987ebc1e203242a7e988`.
A reset interrupted the initial transfer after 819,003,051 bytes. An ETag-guarded
HTTP206 recovery into a separate file reconstructed an archive matching an
independent complete HTTPS retrieval. Both partial artifacts remain preserved.
The archive's additional `schematext.sql` is retained only inside the tar;
it is not extracted or executed. The pinned repository schema is used.

Both isolated imports are complete: **74,190,187 rows across 21 tables** and
**44 valid indexes per database**. Database sizes after loading were
9,122,890,255 bytes (primary) and 9,123,349,007 bytes (shadow); setup took
274.53 and 171.14 seconds respectively, not query-performance measurements.
Exact counts match across instances, original shop/synthetic fixture counts
are unchanged, and frozen optimizer/application/earlier experiment code matches
checkpoint `e6130df`. An initial preflight detected shadow autovacuum; the pilot
was held until a subsequent gate found no competing active queries. Read-only
enforcement and timeout rollback were verified on the isolated primary fixture.

The native-only pilot finished under
`experiments/results/job-official/native-pilot-2026-11-21/`.
All 113 queries were attempted in **253.36 seconds**: **112 completed**, while
**`26c` hit its 30-second statement timeout**. The checkpoint retains the failure;
it is not counted as a completed 30-second query.

Across the **112 successful queries only**, client query/fetch latency was:

| Metric | Latency |
|---|---:|
| Minimum | 7.12 ms |
| Median | 298.06 ms |
| P95 (nearest rank) | 7,235.28 ms |
| Maximum (`6d`) | 12,282.27 ms |

Successful query/fetch time sums to 163.22 seconds; separate successful
EXPLAIN time sums to 2.06 seconds. Block wall time additionally includes the
timeout, fresh Python workers/connections, result/plan processing and scheduling.
These are one-observation-per-query workload distributions, not repeated-query
latency estimates. They exclude the timeout and must not be presented as
unconditional full-workload percentiles. Cache state was uncontrolled/warming.
Every completed query returned one aggregate result row and a recorded hash;
this is not cross-plan correctness equivalence.

`diagnostic-summary.json` records the exact inventory, outcomes and timings.
Manifest-recorded runtime/runner source hashes and asset-manifest hash remain
unchanged. This establishes **local feasibility**, not optimization success.
Candidate evaluation and full-cost profitability remain unmeasured.
The initial native-only diagnostic is capped at 30 seconds per SQL statement,
45 seconds per client worker (including process startup), and a soft 30-minute
block launch deadline (a final worker can overrun by up to 45 seconds), with
per-query checkpoints. Timeouts remain failures, never speedups.
One pass does not establish statistical significance, correctness equivalence,
candidate benefit or full-cost profitability. Candidate evaluation requires a
separately approved protocol after the diagnostic.

The CWI HTTPS chain failed Python's trust check on this host; Windows
`curl.exe` successfully verified it using the OS trust store. No insecure TLS
flag or HTTP downgrade is allowed. Local archive SHA-256 records provenance;
it is not an independently published authentication checksum.

### Bounded frozen-controller comparison — not launched

The approved [design](superpowers/specs/2026-11-21-job-bounded-comparison-design.md)
and [implementation plan](superpowers/plans/2026-11-21-job-bounded-comparison.md)
define a new experiment under `experiments/job_bounded/`.
This replays the unchanged production first-round search, **not** Plan D's
two-arm action or the legacy six-arm JOB sweep.

The frozen production gate, portfolio8, validation limit3/repetitions3,
effect>5%, H20 decision horizon, whole-validation30-second timeout and policy
lifecycle are unchanged. Three new primary samples feed the gate; a promoted
policy receives three fresh paired primary observations. Frequency60/min is
an explicit hypothetical replay input, not measured traffic.

The parent enforces45-second primary-arm watchdogs, an opportunity watchdog
and a hard7,200-second collection cap, with separately recorded backend cleanup.
All113queries remain in the report even if the cap leaves work unfinished.
Deployment costP+S and study costP+S+E are distinct; E pays for fresh verification.
Any future H20/H100/H500 net benefit is a projection, not observed amortization.
The analyzer rejects missing/duplicated queries/samples, changed provenance,
inconsistent costs and unsupported whole-workload inference from partial coverage.

Implementation source gate:218unit/integration tests passed; scoped Ruff clean.
After the final freeze-clock and line-ending fixes,51focused bounded tests
passed with scoped Ruff clean.
The three new database diagnostics were read-only and did not execute candidate
search. Independent review and the final launch package precede a separate
explicit launch approval. No JOB candidate-performance result exists yet.

| Workload | Actual status |
|---|---|
| Scan-selectivity | Deterministic synthetic fixture; 200k and 1M historical runs |
| Join crossover | Synthetic selective/broad controls and size/seed sweeps |
| Cardinality misestimation | Controlled synthetic negative/correctness experiments |
| AdaptiveShop | 11-table application, six analytical templates, live storefront |
| TPC-H-compatible | Local synthetic loader and earlier baseline runs, not official TPC-H |
| JOB/IMDB | Official matching imports verified; native diagnostic112/113completed,1timeout; no optimization comparison |
| STATS, TPC-DS, JOB-Complex | Research references/backlog, not verified completed supported benchmark results |

`benchmarks/job/setup.py --check` checks local CSV/CSV.GZ files; it is **not**
a schema importer or proof that PostgreSQL contains the official data.
The external archive is `http://event.cwi.nl/da/job/imdb.tgz`. Loading requires
the corresponding official schema/import instructions and explicit approval.

Changing fixtures/statistics can invalidate cached policies and older comparisons.
Seed scripts can drop/truncate data; never run them during measurement or merely
to inspect the frontend.

## Historical candidate evidence

The selective-join controls replicated planner-cost false negatives across
sizes/seeds. Earlier five full-arm trials promoted the selective query while
the whole workload remained negative due to broad-query validation. Report
the candidate saving, rejection cost and workload net separately.

Legacy break-even about 16 executions is specific to its roughly 355 ms
candidate validation and roughly 23.3 ms per-repetition saving. Archived T1/T2
per-query values are console-derived/rounded; sweep native baselines were often
single observations. Do not upgrade them to precise independent measurements.

At 200k scan rows, worker-only configurations retained native nonparallel plans;
setup-cost variants sometimes changed the plan but were inconsistent net wins.
At 1M rows, scan_medium setup-cost and scan_common workers-4/8 configurations
showed repeated gross savings. A fresh 2026-11-19 sweep measured paired savings:

| Query / arm | Median paired saving | Script's pooled CI95 |
|---|---:|---:|
| scan_common / workers-4 | 6.423 ms | 6.278–7.066 ms |
| scan_common / workers-8 | 6.430 ms | 5.826–6.734 ms |
| scan_medium / setup-100:workers-4 | 22.101 ms | 21.316–22.437 ms |

These intervals are the script's pooled-trial bootstrap output. Its five
`process_runs` are connection blocks in one Python process, not five independent
process invocations. Its net field subtracts median **single-trial** overhead,
not full repeated confirmation or complete candidate search. Its `robust_winner`
flag cannot establish controller profitability. Even approximate ten-trial
cost makes the fresh scan_common workers-4 result negative at H=20.

Other historical observations:

- Shop sweep `customer_spending` 0.324 vs 0.369 ms and `inventory_turnover`
  0.655 vs 0.780 ms were candidate observations, not promotions.
- A synthetic TPC-H-compatible SF1 run reported +1.76% while gating/promoting
  nothing. Because execution remained native, this is not an optimization win.
- Old single-shot demo percentages (-34.5%, -10.3%, -3.4%, -61.8%) are stale
  pre-fix observations, never headline results.

The [archived optimization report](archive/2026-11-20/OPTIMIZATION_REPORT.md)
and research log retain original tables and provenance.

## A+B full-cost replay

Source: `experiments/validation_budget/`.
Frozen configuration: `experiments/validation_budget/protocol.json`.
Design: [approved A+B plan](superpowers/plans/2026-11-19-amortized-benefit-sequential-validation.md).

### Protocol and accounting

- Queries: scan_rare, scan_medium, scan_common, join_selective, join_broad.
- Methods: native, static-fixed3 (50 ms), fixed3, fixed10, budgeted.
- Five separate processes, seeds42–46; seeds randomize order, not data.
- Reference decision horizon100; evaluated fresh prefixes20/50/100/250/500.
- Canonical nonbaseline catalogue, exact configuration duplicates removed only.
- Shared 2,000 ms discovery cap, checked between whole pairs; charge overruns.
- Fixed policies and budgeted policy allocate round-robin.
- Budgeted rejects after at least three samples when median saving + twice MAD
  is nonpositive or its projected recurrence cannot cover another median pair.
  This is heuristic sequential rejection, not certified sequential acceptance.
- Shortlist at most one candidate; ten new confirmation pairs; no runner-up retry.
- Acceptance requires exact correctness/stable baseline, 9/10 positive pair
  savings, >5% effect and positive projected full net at the reference horizon.
- New primary observations—not discovery/confirmation samples—measure benefit.

Shadow pairs share a repeatable-read read-only snapshot. Each arm rolls back
its savepoint to undo SET LOCAL; releasing a savepoint alone would leak settings.
Native/candidate order is balanced. Query timings are client query/fetch timings,
not EXPLAIN server timings. Paid search includes settings, EXPLAIN, failed work,
hashing, scheduling and decisions. Shared initialization/metadata and artifact
persistence are disclosed harness exclusions.

Raw outputs checkpoint partial work; Windows transient atomic-replace locks have
bounded persistence retries. Complete manifests include SQL, source hashes,
dirty provenance, catalogue/commands, PostgreSQL settings and counts.
Analyzer rejects mixed protocols, duplicate block seeds and incomplete matrices.

### Final result

All **62,500 fresh executions** passed correctness across five complete blocks.
15 shortlists consumed 150 confirmation pairs; zero configurations were accepted.

At H=500 **for each of the five queries**, mean additional total elapsed time
against native was:

These values **sum the five query totals within each process block, then average
those workload totals across five blocks**. They are not per-query means.

| Method | Additional time |
|---|---:|
| static-fixed3 | 4,484.1 ms |
| fixed3 | 9,172.9 ms |
| fixed10 | 10,888.4 ms |
| budgeted | 10,163.5 ms |

Budgeted vs fixed10 saved 724.9 ms (exploratory block CI +166.8 to +1,316.4 ms),
but lost 990.6 ms vs fixed3, 5,679.4 ms vs static and 10,163.5 ms vs native.
The equal-query mixture lost against native at every declared horizon.
Intervals resample whole process blocks, 10,000 times at seed42; five blocks
remain a small exploratory sample. Prefixes are correlated.

**Diagnosis:** none of the expensive-query candidates received three discovery
pairs before the full-catalogue cap expired. Budgeted rejection could not activate
there. This is a negative result for the frozen broad round-robin protocol,
not proof that no cheaper/better-budgeted search could work.

Raw/report root:
`experiments/results/validation-budget/evaluation-2026-11-19/`.
No cap, horizon, catalogue or threshold was retuned afterward.

## Plan D learned-admission feasibility

Source: `experiments/learned_admission/`.
Design: [Plan D design](superpowers/specs/2026-11-19-plan-d-gate-feasibility-design.md).
Plan: [Plan D implementation](superpowers/plans/2026-11-19-plan-d-learned-admission.md).

### Frozen action and labels

Three primary native probes plus one native plan are acquired **before search**.
They are paid even when a gate abstains. Candidate measured runtime/correctness,
identities and filenames are forbidden model inputs.

Native join plans route to hash-only/nestloop-only; other plans route to
workers-4-only/setup-cost-100-only. Three discovery pairs per candidate share
2,000 ms; one candidate can receive ten independent confirmation pairs. The
same correctness, 9/10 wins, >5% effect and projected full-cost H100 requirements
apply. Routing/setup cost is charged and can reverse acceptance.

Each opportunity has 500 new native and 500 new action-result executions.
Rejected action-result branches remain unhinted, but retain search cost.
Primary H=100; H20/H500 are secondary, never pooled. Positive learning labels
require an accepted configuration **and** positive incremental action net;
noisy unhinted fallback differences are not profitable-search examples.

Readiness requires two positive template groups and two other negative groups.
Keep scan variants together, join-crossover variants together, each distinct
shop template separately: eight conservative groups across eleven queries.
Seed/horizon replicas never increase independent group count.
If readiness passes, at most two additional processes may run before grouped
logistic/tree evaluation. The 30-minute soft per-block deadline retains final
atomic-step overruns and rejects incomplete evidence.

### V1 attempts: preserve, do not pool

`protocol.json` is the original unordered-shop version.

1. `pilot-2026-11-20/run-42`: incomplete. One client query/fetch spanned96.6 min
   while PostgreSQL's max for that pattern was3.6 s. Consistent with a host/client
   interruption, exact cause unproven; deadline stopped further work.
2. Explicitly approved unchanged rerun:
   `pilot-2026-11-20-rerun-1/run-42` completed nine queries/9,000 correct
   fresh executions, then inventory_turnover failed ordered hashes.
   A diagnostic reproduced both exact hashes and equal multisets in a
   different order. No safety check was weakened.

The rerun's selective join had +412.33 ms after probes/search at H100 and first
observed break-even89; H20 was -2,215.80 ms and H500 +13,822.02 ms. This is one
partial-block observation, not replicated net superiority or readiness.
Full history remains in the [archived Plan D narrative](archive/2026-11-20/learned_admission_experiment.md).

### V2: complete feasibility stop

`protocol-v2.json` explicitly identifies `ordered-analytics-v2`. Its analytics
are experiment-only ordered copies; top_products uses a product-ID tie-break
before LIMIT. Live application SQL, v1 fixtures, all thresholds and the hash
checker remain unchanged. Sorting cost is part of measured SQL execution.
Old/new protocol evidence cannot be combined or continued as one study.

Completed in **273.32 seconds**, all eleven queries and **11,000 fresh
executions correct**. Readiness: **zero positive groups, eight negative groups,
no invalid opportunities**. No accepted configuration, replication or fitting.
`evaluate.py` is intentionally absent: the model stage was conditional.

scan_medium, scan_common and join_selective won all ten confirmation pairs,
but projected savings at H100 did not cover search/confirmation. All eleven
failed projected net profitability. The always-invoke-action mixture lost
**13,179.78 ms vs native at H100**; secondary H20/H500 totals were
-12,998.86/-13,776.31 ms. All action-result streams were unhinted fallback.

Root: `experiments/results/learned-admission/ordered-v2-pilot-2026-11-20/run-42/`;
`feasibility-summary.json` contains per-opportunity rows/rejection reasons.
This is **insufficient positive action diversity**, not a failed trained model.

## Reproducibility

These commands are references, not instructions to overwrite existing results.
Choose a new output root, freeze the configuration, and run serially on an idle,
awake host. Keep Docker running. Never seed, run tests or browse adaptive
workloads concurrently with a benchmark.

### Ordinary baseline/sweeps

```powershell
uv run python experiments/run_experiment.py --config experiments/configs/baseline.yaml
uv run python experiments/shop_sweep.py --trials 5
uv run python experiments/scan_parallel_sweep.py --trials 10 --process-runs 5 --output experiments/results/scan-parallel/new-study.json
uv run python experiments/analyze_scan_parallel.py --input experiments/results/scan-parallel/new-study.json --output experiments/results/scan-parallel/new-analysis.json
```

Inspect each script's cost boundary before interpreting its output. Existing
single-trial-cost sweep fields must not be called full controller net benefit.

### A+B

```powershell
$runRoot = "experiments/results/validation-budget/my-new-study"
foreach ($seed in 42..46) {
    uv run python -m experiments.validation_budget.runner --config experiments/validation_budget/protocol.json --seed $seed --output "$runRoot/run-$seed"
    if ($LASTEXITCODE -ne 0) { throw "Block failed; preserve partial evidence" }
}
uv run python -m experiments.validation_budget.analyze --runs $runRoot --output "$runRoot/report"
```

### Plan D v2

```powershell
$runRoot = "experiments/results/learned-admission/my-new-v2-study"
uv run python -m experiments.learned_admission.collect --protocol experiments/learned_admission/protocol-v2.json --seed 42 --output "$runRoot/run-42"
```

Check complete status **and** `readiness.json`; false means stop, not change
parameters or fit a one-class model. A new collection requires explicit approval.
Replication uses sibling `run-43` then `run-44` and verifies a complete passing
pilot, exact protocol, source/fixture hashes, identities and query inventory.

### External JOB, only after official data is installed

```powershell
uv run python benchmarks/job/setup.py --check
uv run python experiments/job_sweep.py --trials 5 --seed 42 --output experiments/results/job-sweep/new-study.json
```

The current JOB runner hashes complete estimated plan JSON, including estimates;
do not interpret all hash changes as structural divergence or its query timing
as a separated controller-overhead result. Audit its protocol before formal use.

### Figures

```powershell
uv run python experiments/make_figures.py
```

This regenerates six legacy evidence HTML figures plus `figures/index.html`
under gitignored results. It does **not** automatically include A+B/Plan D.
Do not present the legacy dashboard as the final complete experimental report.

## Artifact and verification index

| Local path | Purpose |
|---|---|
| `.superpowers/runs/traces-v4.jsonl` | Historical candidate trace freeze; audited, not ready for full-net training |
| `experiments/results/plan-d-audit-2026-11-19/audit.json` | Label/provenance audit |
| `experiments/results/scan-parallel/review-2026-11-19-1m.json` | Fresh gross scan measurements |
| `experiments/results/scan-parallel/review-2026-11-19-analysis.json` | Pooled-trial analysis, with limitations above |
| `experiments/results/controller-replay/review-2026-11-19.json` | Six native analytics replay executions, all screened out before validation |
| `experiments/results/validation-budget/evaluation-2026-11-19/report/summary.json` | Five-block A+B full-cost analysis |
| `experiments/results/learned-admission/ordered-v2-pilot-2026-11-20/run-42/feasibility-summary.json` | Final Plan D pilot |

Latest source verification: **218 unit/integration tests passed**, new scoped
Ruff clean. The prior Docker-backed shop suite passed30 tests; it was not
rerun after experiment-only changes because it reseeds data. Repository-wide
Ruff has inherited debt and is not claimed clean.

Artifacts are gitignored/local and may be absent in a clone. Keep hashes,
manifests, costs and protocol versions with any exported results. Archived
reports and [research log](research_log.md) preserve superseded snapshots;
this file is the single active experimental summary.
