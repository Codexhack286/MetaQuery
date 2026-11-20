# MetaQuery Optimization Report

> Archived source snapshot, consolidated 2026-11-20. Gross scan improvements
> and legacy sweep flags below are not proof of full-search profitability.
> See [current experiment evidence](../../experiments.md).

**Branch:** `fix/optimize-demo-measurement`
**Date:** November 1, 2026
**Status:** Measurement-integrity fixes implemented; new scan sweep added.

## Architecture follow-up

The production deep loop now separates screening from confirmation. Candidate
search returns a bounded portfolio of at most eight candidates, with no more
than one candidate per planner family (join, scan, aggregation, memory,
parallel, cost, compound, and native baseline). The estimator may still rank
the portfolio, but the orchestrator confirms the top three candidates rather
than trusting one placeholder estimate.

Each confirmed candidate receives three validation repetitions by default.
The aggregate uses median native and candidate latency, requires every
repetition to pass correctness, and rejects unstable native baseline hashes or
row counts. Promotion additionally requires the existing measured-speedup
threshold and positive benefit after validation overhead over a configurable
20-repetition horizon. These changes do not alter the `/optimize` display-only
route or relax AdaptiveDB correctness criteria. They are intended to prevent a
single predicted winner from suppressing evidence from other candidate
families.

## Scope

The candidate catalogue now contains 26 entries: 25 hint configurations and
the `baseline:native` reference. The catalogue covers join, scan,
aggregation, memory, parallel, cost, and compound planner dimensions.

The `/optimize` page remains shadow-only and display-only. It does not write
to the primary database, persist policy, or alter AdaptiveDB promotion
criteria.

## Wrap-up benchmark evidence

The reproducible AdaptiveShop sweep was run with five interleaved trials per
arm after restoring the deterministic seed. All six queries and all candidate
arms returned matching row counts and result hashes. Candidate-level plan
divergence was observed, including hash-join improvement for
`customer_spending` (median 0.324 ms versus native 0.369 ms) and
`inventory_turnover` (0.655 ms versus 0.780 ms). These are measured candidate
observations, not promotions; the sweep does not execute the controller
promotion path.

The TPC-H-compatible scale-1 fixture was also run through the existing
baseline runner. Native total latency was 48.376 ms for 15 executions; the
heuristic arm measured 47.524 ms with negligible overhead, for a 1.76% net
speedup, but gated zero queries and promoted zero candidates. This fixture is
synthetic and TPC-H-compatible rather than the official TPC-H distribution.
The official JOB/IMDB run remains pending until its external dataset is
loaded.

## Measurement protocol

The demo now:

- runs three validation repetitions per candidate by default;
- randomizes candidate order for every repetition;
- builds one native reference from the initial native baseline, its native
  shadow execution, and every candidate validation's native baseline sample;
- compares medians rather than single observations;
- requires a candidate effect greater than
  `max(5%, 2 × native-reference MAD)` and positive net benefit over the
  configured 20-repetition horizon;
- reports validation overhead and break-even repetitions;
- rejects failed or incorrect candidates before calculating a latency gain;
- counts unique structural plan hashes rather than candidate configurations.

The verdict is `DISPLAY CANDIDATE`, never `PROMOTE`, because this route is a
research display and not a promotion decision.

## Structural plan identity

Plan hashes include node type, join type, strategy, index name, relation name,
alias, sort key, group key, parallel awareness, filter, index condition, hash
condition, subplan name, and recursively hashed child plans. This prevents
different relations and different sort/group keys from collapsing into one
plan identity.

## Parallel-arm separation

The worker-only arms set only
`max_parallel_workers_per_gather` for workers 2, 4, and 8. The
`parallel:setup-cost-100` arm changes only `parallel_setup_cost`, and
`parallel:workers-4-setup-100` is the explicit combination arm. The old
single-shot `parallel:workers-4` result that changed multiple cost settings
is not a worker-scaling result.

## Historical observations (stale, pre-fix)

The following values came from the predecessor's single-shot demo and are
retained only for provenance. They are not evidence and must not be used as
current findings:

| Query | Old observation | Caveat |
|---|---|---|
| `scan_common` | `parallel:workers-4`, -34.5% | Single shot; worker count was confounded with cost settings. |
| `scan_rare` | `cost:ssd-random-page`, -10.3% | Sub-millisecond timing noise dominated the signal. |
| `revenue_by_category` | `cost:low-cpu-tuple`, -3.4% | No repeated-trial evidence. |
| `join_selective` | `scan:index-only-scan`, -61.8% | Single shot; not a promotion result. |

No replacement numbers are fabricated here. New results must include process
run count, replicated medians, validation overhead, net benefit, break-even
repetitions, and correctness-hash verification.

## Scan-family research sweep

`experiments/scan_parallel_sweep.py` is a new scan-family experiment, not
Exp 2. It measures `scan_rare`, `scan_medium`, and `scan_common` with ten
interleaved trials per arm and five independent process runs by default. Its
factorial arms cross native/2/4/8 workers with default/setup cost, alongside
the historical seven-arm comparison set. It runs on the shadow database with
`SET LOCAL`, verifies rows and result hashes, records plan hash, estimated
cost, planner/execution/fetch timing, and worker evidence, and writes raw JSON
to the gitignored path
`experiments/results/scan-parallel/results.json`.

The scan fixture is deterministic; process seeds randomize measurement order
but do not change fixture contents. `experiments/analyze_scan_parallel.py`
computes paired deltas and deterministic bootstrap confidence intervals.

### Earlier five-trial sweep (superseded)

Command: `uv run python benchmarks/scan_selectivity/setup.py` followed by
`uv run python experiments/scan_parallel_sweep.py`. Each value is a five-trial
median and net benefit in milliseconds over 20 expected repetitions. All rows
and result hashes verified. Validation overhead is included in net benefit.

| Query/run | baseline | workers-2 | workers-4 | workers-8 | setup-cost-100 | workers-4-setup-100 |
|---|---:|---:|---:|---:|---:|---:|
| `scan_rare`/1 | 0.072 / -3.583 | 0.070 / -4.660 | 0.073 / -4.881 | 0.070 / -4.270 | 0.079 / -4.718 | 0.115 / -7.181 |
| `scan_medium`/1 | 3.538 / -10.285 | 4.037 / -22.894 | 3.798 / -18.109 | 3.542 / -11.767 | 3.209 / -5.002 | 3.757 / -17.389 |
| `scan_common`/1 | 14.377 / -30.185 | 14.443 / -32.474 | 17.186 / -92.195 | 14.683 / -37.762 | 11.427 / 29.738 | 11.226 / 34.732 |
| `scan_rare`/2 | 0.072 / -4.098 | 0.162 / -7.300 | 0.088 / -4.691 | 0.115 / -5.889 | 0.069 / -4.275 | 0.086 / -5.561 |
| `scan_medium`/2 | 3.852 / -12.711 | 3.242 / 0.594 | 3.940 / -14.410 | 4.011 / -16.034 | 4.036 / -16.377 | 3.586 / -7.448 |
| `scan_common`/2 | 14.591 / -31.092 | 14.121 / -21.902 | 13.736 / -14.130 | 13.847 / -16.041 | 11.076 / 42.050 | 10.989 / 41.109 |
| `scan_rare`/3 | 0.064 / -3.218 | 0.085 / -4.660 | 0.062 / -4.101 | 0.119 / -5.863 | 0.074 / -4.329 | 0.120 / -6.739 |
| `scan_medium`/3 | 3.731 / -10.800 | 3.579 / -8.290 | 3.530 / -7.324 | 3.442 / -5.553 | 3.494 / -6.073 | 3.379 / -5.735 |
| `scan_common`/3 | 13.720 / -30.724 | 13.742 / -30.775 | 13.369 / -24.017 | 13.547 / -26.885 | 11.359 / 19.135 | 11.293 / 19.144 |

That earlier result was exploratory and is superseded by the replicated
factorial run below.

### Replicated factorial result

Commands:

```powershell
uv run python benchmarks/scan_selectivity/setup.py
uv run python experiments/scan_parallel_sweep.py --trials 10 --process-runs 5
uv run python experiments/analyze_scan_parallel.py
```

The raw output is
`experiments/results/scan-parallel/results.json`; the paired analysis is
`experiments/results/scan-parallel/analysis.json`. There were 50 paired trials
per query/arm across five process runs. Every arm passed row and result-hash
verification.

| Query | Worker-only plan divergence | Worker-only net-positive runs | Setup-arm plan divergence | Setup-arm net-positive runs |
|---|---:|---:|---:|---:|
| `scan_rare` | 0/15 | 0/15 | 0/20 | 0/20 |
| `scan_medium` | 0/15 | 1/15 | 0/20 | 3/20 |
| `scan_common` | 0/15 | 1/15 | 20/20 | 6/20 |

Worker-only scaling is a negative result: PostgreSQL retained the native
non-parallel plan and launched zero workers for all worker-only arms. The
setup-cost arms caused `scan_common` to use two workers, but positive net
benefit was inconsistent. The analyzer marked no arm as a robust winner:
paired bootstrap intervals and all-process net-benefit criteria were not both
satisfied. This is evidence for further fixture-size/generalization work, not
a promotion recommendation.

### 1M-row replication

The same protocol was repeated after loading a deterministic 1,000,000-row
fixture:

```powershell
uv run python benchmarks/scan_selectivity/setup.py --rows 1000000
uv run python experiments/scan_parallel_sweep.py --trials 10 --process-runs 5 `
  --output experiments/results/scan-parallel/results-1m.json
uv run python experiments/analyze_scan_parallel.py `
  --input experiments/results/scan-parallel/results-1m.json `
  --output experiments/results/scan-parallel/analysis-1m.json
```

The 1M result is size-dependent and more informative. The result below uses
the corrected plan hash that includes `Workers Planned`:

| Query | Arm | Median paired improvement | Bootstrap 95% CI | Positive-net runs | Robust |
|---|---|---:|---:|---:|---:|
| `scan_medium` | `setup-100:native` | 26.03 ms | 22.62–28.40 ms | 5/5 | yes |
| `scan_medium` | `setup-100:workers-2` | 23.74 ms | 20.43–27.73 ms | 5/5 | yes |
| `scan_medium` | `setup-100:workers-4` | 26.24 ms | 20.91–30.32 ms | 5/5 | yes |
| `scan_medium` | `setup-100:workers-8` | 24.93 ms | 20.56–28.51 ms | 5/5 | yes |
| `scan_common` | `workers-4` | 10.29 ms | 8.63–12.88 ms | 5/5 | yes |
| `scan_common` | `workers-8` | 9.48 ms | 8.73–11.44 ms | 5/5 | yes |

The `scan_common` worker-only arms launched workers at 1M rows and are robust
under the corrected structural hash. This does not generalize to 200k rows,
where PostgreSQL retained a non-parallel plan. All arms remained
correctness-safe.

The mixed-workload gate benchmark at 1M rows produced:

| Query | Median native | P95 native | Gate decision |
|---|---:|---:|---|
| `scan_rare` | 1.592 ms | 3.484 ms | skip: expected savings below validation budget |
| `scan_medium` | 98.687 ms | 136.058 ms | search |
| `scan_common` | 53.382 ms | 64.856 ms | search |

This is the first concrete end-to-end gate result: short rare scans are
skipped while recurring expensive scans are eligible for search.

## Pruning recommendation

Do not prune candidates by estimated cost. Current evidence indicates planner
estimated cost is anti-predictive (AUC approximately 0.31). In the
selective-join regime, prune by plan divergence from cheap `EXPLAIN`, then
validate correctness and measured benefit.

## Provenance

The implementation was based on base commit `7cfb16b` and was developed on
the `fix/optimize-demo-measurement` branch. The historical report values above
are explicitly marked stale; live measurements belong in the raw sweep JSON
and a dated entry in `docs/research_log.md`.
