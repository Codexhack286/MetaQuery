# When Does Query-Plan Adaptation Pay for Itself? A Bounded JOB Case Study

**Workshop-style proof-of-concept draft — not a submission-ready paper.**

Authors and affiliations: to be supplied.

## Abstract

Alternative query plans can improve individual queries, but finding and validating
them consumes time. We study that trade-off using a frozen, rule-gated adaptive
controller and the official Join Order Benchmark (JOB). In one bounded replay
covering all 113 queries, the controller made no promotions at its unchanged
20-execution decision horizon: 74 queries were gate-skipped, three were
heuristic-skipped, 35 were rejected after search, and one timed out during
admission. Across 105 selected validation results, 34 reported speedups above
5%; these are candidate measurements, not deployed-policy results. The run
incurred 652.6 seconds of admission acquisition and 3,731.0 seconds of search
and gate work, with no held-out evaluation because no policy was promoted.
This single-block case study demonstrates a reproducible measurement workflow
and illustrates the cost of adaptation; it does not establish optimizer
superiority, realized savings, or a whole-workload benefit.

## 1. Introduction

Database query optimizers must choose plans despite uncertain cardinalities and
cost estimates. Adaptive methods can test alternatives, but their evaluation
expense may exceed the savings available over a query's remaining lifetime.
Reporting only the fastest observed plan overlooks this acquisition cost and
the cost of unsuccessful searches.

We present a proof-of-concept cost-complete replay of MetaQuery's existing
AdaptiveDB controller on JOB [1]. Our question is narrow: **under its frozen
first-round decision procedure and a 20-execution horizon, what does the
controller select, and what does the attempt cost?** Our contribution is the
measurement and a negative result for this configuration, not a new optimizer
or a head-to-head reproduction of learned systems.

## 2. Method

We use the original 113 JOB SQL queries across 33 families and the IMDb
dataset at JOB revision `a39603662e023e449cb2121997a5034df9e02ebf`. Primary
and shadow PostgreSQL instances contain isolated JOB databases. The frozen
production controller receives constructed trusted telemetry rather than a live
telemetry stream: each query is assigned a synthetic frequency of 60/minute,
and the average of three newly acquired primary query-and-fetch timings is
used as its latency proxy. This does not evaluate telemetry collection.

Queries are shuffled once with seed 42. The admission pass precedes search.
For each eligible query the existing gate and controller execute one catalogue
round, preserving candidate order, with at most three candidates selected for
repeated shadow validation. The frozen decision requires a measured effect
above 5% and positive estimated net benefit at horizon 20. The decision's
internal cost is narrower than our full acquisition accounting. We did not
change thresholds, timeouts, or the horizon in response to results.

Successful sample results are checked using row counts and hashes; errors and
timeouts are retained. The collection records non-overlapping elapsed intervals:
**P**, admission acquisition including overhead; **S**, gate and complete search
including rejected work; and **E**, held-out evaluation. Had a policy been
promoted, three fresh primary native/policy pairs would have been measured; no
such pairs were collected in this run. For unpromoted queries the deployed
branch is native and projected recurring saving is zero. Thus 112 *evaluable*
queries means their no-promotion outcome can be accounted for, not that 112
policies or held-out speedups were measured.

The proposed deployment projection is `H × s − (P + S)`, where `s` is the
median held-out paired saving for an evaluable promotion, or zero for an
unpromoted query. The study projection also subtracts E. These are hypothetical,
not realized, returns. The timeout prevents a whole-workload projection.
Preflight and offline reporting are outside the collection clock.

## 3. Results

The collection completed in 4,383.5 seconds, below the 7,200-second cap.
The paid intervals reconcile to the collection clock.

| Outcome | Queries |
|---|---:|
| Gate skip | 74 |
| Heuristic skip | 3 |
| Rejected | 35 |
| Admission timeout (`26c`) | 1 |
| Promoted | 0 |
| **Total** | **113** |

| Cost boundary | Seconds |
|---|---:|
| P: admission | 652.6 |
| S: gate and search | 3,731.0 |
| E: held-out evaluation | 0.0 |
| **Total** | **4,383.5** |

There were 105 selected validation results; 69 had a positive measured
speedup and 34 exceeded 5%, with a maximum of 81.1%. These are results for
candidate validations, not 34 distinct queries or 34 deployed policies.
Candidate measurements are selected, in-sample shadow observations and must
not be interpreted as unbiased future savings.

For illustration, query `15c` had a correct candidate with a reported 44.5%
speedup against a roughly 1.02-second validation baseline. Its measured
difference suggests approximately 9.0 seconds gross saving across 20
executions, compared with approximately 31.0 seconds of the controller's
internal search cost; the recorded internal net was approximately −22.0
seconds. The ratio of internal cost to this measured per-execution difference
is about 68.7 executions. This descriptive ratio is neither a validated
deployment break-even point nor a result for a controller run at a different
horizon: it excludes other deployment-path costs and relies on the selection
measurement.

## 4. Limitations and interpretation

This is one process block, one shuffled order, and one environment; it provides
no inferential confidence interval. Search is limited to the first catalogue
round and a small validation portfolio, not all possible plans. Shadow server
timings and primary client timings have different boundaries. Fixed frequency
and timing proxies are not production workload observations. Policy TTL and
rollback behavior constrain future reuse, and no promoted policy exists here
to test reuse or held-out savings. `26c` timed out during admission, so its
outcome and economics are censored; we do not substitute zero for it.

Before the successful run, the WSL VM's page cache was dropped to satisfy the
unchanged host-memory preflight. The admission pass consequently began from
that cold-cache condition; later queries could warm the cache, so this is not
an exclusively cold-cache experiment. An earlier separate run aborted because
of a durable-event snapshot defect; its artifacts were preserved, the defect
was fixed, and the completed run used a fresh output root. These facts limit
comparisons with earlier warm-cache measurements.

The results do not show that adaptation cannot pay at longer horizons, on
other workloads, or with other search budgets. H100/H500 projections from the
same outcomes are not new controller decisions. Testing alternative decision
horizons or budgets requires separately specified future experiments.

## 5. Reproducibility and availability

The protocol and implementation are in `experiments/job_bounded/`; the
approved design is in
`docs/superpowers/specs/2026-11-21-job-bounded-comparison-design.md`.
The completed local evidence is
`experiments/results/job-official/bounded-2026-11-21-r2/`, with the offline
summary in the sibling `bounded-2026-11-21-r2-analysis/` directory. These
results and the imported data are gitignored and must be preserved and shared
separately for independent reproduction; they are not guaranteed to exist in a
fresh clone. The analyzer authenticates the raw pinned asset manifest when
given `--assets`, then verifies the normalized snapshot, source hashes other
than its own post-collection analyzer source, records, and cost reconciliation.
Its own current code should therefore be reviewed independently.

## References

[1] V. Leis et al. “How Good Are Query Optimizers, Really?” *Proceedings of
the VLDB Endowment*, 9(3), 2015, pp. 204–215.

[2] PostgreSQL Global Development Group. *PostgreSQL Documentation*.
https://www.postgresql.org/docs/
