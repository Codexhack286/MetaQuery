# MetaQuery: Architecture, Evidence, and Future Opportunity

**Repository:** MetaQuery

**System:** AdaptiveDB external optimization controller with the AdaptiveShop
PostgreSQL demonstration application

**Document status:** Current evidence-oriented technical overview
**Important scope:** This document describes a proof of concept and research
prototype. It does not claim production readiness, universal PostgreSQL
speedup, a successful learned model, or realized deployed policy benefit.

## 1. Executive summary

MetaQuery is a database optimization framework that sits beside PostgreSQL
rather than replacing the PostgreSQL planner. PostgreSQL remains the
authoritative execution path. MetaQuery observes the workload, decides whether
an optimization attempt is economically plausible, searches a bounded set of
candidate plans or settings, validates candidates on a shadow database, and
only then considers an exact-query policy.

The central question is not “Can one candidate run faster?” It is:

> Is the recurring execution saving worth the complete cost of detecting,
> screening, validating, applying, monitoring, and potentially rolling back
> the optimization?

This framing is the main project novelty. The repository demonstrates that
individual query-plan alternatives can be substantially faster while a full
search or workload still loses when validation and rejected work are counted.
It therefore combines database engineering, systems measurement, correctness
checks, decision economics, and a user-visible application demonstration.

The strongest current evidence is mixed:

- Selective join and TPC-DS candidates showed large candidate-level or
  held-out gross improvements.
- Official JOB candidate and controller replay evidence did not produce a
  promotion or a whole-block positive result.
- TPC-H-compatible scale-10 evidence found only small, non-divergent wins.
- A+B full-cost replay was negative against native at every declared horizon.
- JOB-Complex showed many correctness-verified candidate winners, but only
  one-query/process candidate evidence, not a held-out profitability study.

The project is therefore valuable as a rigorous optimization measurement
system and proof of concept, not as a claim that AdaptiveDB is currently
universally faster than PostgreSQL.

## 2. System identity

### 2.1 MetaQuery

MetaQuery is the overall project name for the combined application and
research platform:

- **AdaptiveShop** provides an end-to-end PostgreSQL-backed commerce application.
- **AdaptiveDB** provides the observation, opportunity, search, validation,
  promotion, rollback, and knowledge-base components.
- **Experiments** provide reproducible synthetic and public-benchmark studies.
- **Frontend pages** demonstrate the application, architecture, schema,
  evidence, and optimization flow.

### 2.2 Native authority

The primary database always remains capable of executing native SQL without
AdaptiveDB policy. Candidate hints are not written globally through
`ALTER SYSTEM`. Promotion behavior is session/query-specific and applies
transaction-local settings when a matching exact SQL policy is executed.

No primary write is made by `/optimize`. It is a shadow-only display and
research demonstration. It can be used to compare candidates, but it does not
persist policy or promote a real system-wide change.

## 3. Architecture overview

The implementation has two major execution surfaces:

```text
AdaptiveShop
  -> primary PostgreSQL
  -> native planning and execution
  -> optional exact-query, transaction-local policy

AdaptiveDB control plane
  -> telemetry collection
  -> workload and drift classification
  -> opportunity gate
  -> family-aware candidate portfolio
  -> repeated shadow validation
  -> correctness and net-benefit checks
  -> promotion, reuse, expiry, or rollback
```

PostgreSQL remains responsible for parsing, planning, and executing SQL. The
control plane does not submit a replacement plan directly to the primary fast
path. It provides hints/configuration and evaluates whether that configuration
is safe and economically useful.

### 3.1 Telemetry

The telemetry layer collects PostgreSQL and system observations.

Current inputs include:

- `pg_stat_statements` latency and call data;
- process CPU and memory information;
- PostgreSQL workload snapshots;
- workload frequency and average latency;
- configurable opportunity thresholds.

Telemetry is evidence about workload patterns, but it is not enough to prove
physical plan benefit. A slow query may be slow because of cardinality
estimation, joins, sorts, aggregation, I/O, contention, statistics, or a
combination of all these factors.

The system also has no complete production query-registry/normalized-SQL
mapping. Some registered application queries differ from normalized
`pg_stat_statements` text, including placeholder and semicolon differences.
Replay experiments bypass this limitation by submitting explicitly trusted SQL
to the controller.

## 4. Workload classification and drift

The detector classifies workload state and identifies drift signals. Drift
events mark knowledge entries stale and expire active policies.

The warm loop:

1. collects telemetry;
2. classifies workload state;
3. detects regime drift;
4. marks stale policies/entries;
5. invalidates active policies after an explicit drift signal.

The deep loop runs on a longer interval and processes optimization
opportunities.

The drift mechanism is useful as a safety control, but current implementation
is still largely heuristic. It does not prove that drift was predicted before
it occurred, that the stale policy was rolled back in time, or that a regime
fingerprint is sufficiently precise for automatic reuse.

## 5. Opportunity gate

The opportunity gate determines whether a query is worth an optimization
search.

The rule-based gate uses:

- query frequency;
- observed latency;
- latency and frequency thresholds;
- fixed or estimated recurrence assumptions;
- estimated net-benefit configuration.

The gate may skip rare or fast queries even if a candidate could be technically
faster. This is deliberate: search and validation may cost more than the
candidate could recover.

The gate is a rule-based cost decision, not a trained ML model. A candidate
must be worth finding and validating in the workload context.

## 6. Candidate catalogue

The canonical catalogue contains candidate hint/configuration families:

- join methods;
- scan methods;
- aggregation behavior;
- memory settings;
- parallel worker settings;
- setup-cost and cost-model parameters;
- compound combinations;
- native baseline.

The current catalogue supports 26 entries: 25 candidate configurations plus
the native baseline.

Important properties:

- candidate generation is bounded;
- one candidate per family is prioritized in the family-aware portfolio;
- baseline/native is never treated as a promotable candidate;
- candidate descriptions use a stable family prefix;
- candidate settings are applied transaction-locally.

The catalogue is broader than the original join-only view, but a larger
catalogue does not automatically improve results. Every additional candidate
can increase search and validation cost.

## 7. Candidate search and estimation

The candidate searcher creates a family-diverse portfolio. The orchestrator
estimates net benefit for candidates and ranks the portfolio.

The current estimator is heuristic, not learned. A placeholder benefit
prediction is used for every candidate rather than a calibrated model based on
reliable opportunity-level full-cost labels.

Consequently:

- candidate ranking is not an ML contribution;
- estimated cost is not assumed to predict measured benefit;
- exact plan divergence is more useful than estimated cost in several
  candidate studies;
- planner cost may be anti-predictive for false-negative join/scan cases.

The architecture is designed for future admission and ranking models, but such
models are not yet implemented or validated in production.

## 8. Shadow validation

Shadow validation is the main safety mechanism.

For a candidate:

1. native and candidate plans are explained;
2. native and candidate SQL are executed;
3. exact fetched row counts are compared;
4. exact result hashes are compared;
5. structural plan hashes are compared;
6. repeated timings are measured;
7. median and noise properties are used;
8. validation overhead is charged.

The correctness checker is intentionally conservative. It does not accept:

- a wrong row count;
- a different result hash;
- an unstable native baseline;
- a candidate without a completed, valid measurement;
- a failed or timed-out candidate as a gain.

Structural plan hashes include:

- node type;
- join type;
- strategy;
- index name;
- relation name;
- alias;
- sort key;
- group key;
- parallel awareness;
- filter;
- index condition;
- hash condition;
- subplan name;
- workers planned;
- child plans.

Structural divergence is useful evidence, but structural divergence alone does
not prove runtime benefit.

## 9. Promotion and amortization

Candidate promotion is only considered if:

- the result is correct;
- the candidate effect exceeds the configured threshold;
- the measured or projected benefit is positive;
- validation overhead is recovered over a declared recurrence horizon;
- the exact query policy remains active and consistent.

The default controller horizon is 20 executions. H100 and H500 are separate
sensitivity horizons, not independent realizations of the same H20 result.

The net-benefit formula is conceptually:

```text
net benefit = recurring saving per execution
              × expected future executions
              - complete search, validation, and setup cost
              - risk or infrastructure cost
```

Current experiment protocols report P/S/E boundaries:

- **P:** admission and acquisition cost;
- **S:** gate and complete search cost;
- **E:** held-out evaluation cost.

This prevents a one-shot candidate speedup from being represented as a
whole-workload benefit.

## 10. Policy lifecycle

The promotion controller maintains exact-query policies in memory.

An active policy includes:

- a policy ID;
- exact query pattern and digest;
- hint commands;
- shadow speedup;
- expected latency;
- expiry;
- status;
- estimated net benefit.

Policies are exact-SQL/parameter scoped where query parameters are available.
They use `SET LOCAL` inside read-only primary transactions and expire after
600 seconds by default.

Regression monitoring requires three consecutive observations beyond 10% worse
than the policy reference before rollback. The policy reference is the first
hinted execution, not an independently matched native control.

Current lifecycle limitations include:

- active policies are not fully recovered after process restart;
- workload regime and statistics fingerprinting are incomplete;
- knowledge-base confidence and workload-regime fields are placeholder values;
- policy reuse is exact-query focused;
- drift invalidation may be broader than necessary;
- no persistent challenger experiment is attached to every active policy;
- resource contention, shadow cost, and synchronization cost are not fully
  modeled.

## 11. AdaptiveShop application

AdaptiveShop is a working e-commerce application:

- product catalog and search;
- product details;
- inventory and stock;
- customer and address management;
- cart and transactional checkout;
- order history;
- reviews;
- analytics;
- optimize demonstration;
- Prometheus metrics.

Checkout is one atomic database transaction spanning order creation, order
items, stock reduction, total update, and payment creation. If insufficient
stock or another failure occurs, the entire transaction rolls back.

The `/optimize` page executes candidates on the shadow database. It is
display-only: it does not persist policy, change primary state, or replace
the native path.

The background optimizer is opt-in through `SHOP_ADAPTIVE=1`. It uses
registered trusted SQL and the same exact-query policy controller. It must not
be assumed to provide automatic online promotion unless telemetry matching,
drift, resource state, and policy lifecycle are separately verified.

## 12. Architecture relevance

MetaQuery is relevant because it addresses a different problem from a learned
query optimizer or PostgreSQL tuning tool.

It asks:

- should the system spend work on a query;
- which candidate family to test;
- whether the result is correct;
- whether the result survives repetition;
- whether the recurring saving exceeds complete acquisition cost;
- whether a policy should be reused or rolled back;
- how to avoid turning candidate evidence into false promotion claims.

This separates the project from:

- direct plan replacement;
- one-shot speedup demos;
- candidate-only benchmarks;
- a model that predicts latency but not policy value;
- an optimizer that reports `PROMOTE` without evidence cost.

The strongest future contribution would be a measured, cost-aware policy
lifecycle system that can reuse policies safely by exact workload regime.

## 13. Evidence taxonomy

It is essential to classify evidence accurately.

### 13.1 Candidate-only evidence

Candidate-only evidence means:

- native/candidate medians were measured;
- rows and hashes matched;
- a plan may have diverged;
- no held-out policy was promoted;
- no whole-workload search-cost result exists.

Candidate-only evidence is useful for proving plan false negatives and
candidate diversity, but it cannot prove deployed benefit.

### 13.2 Held-out confirmation

Held-out confirmation means:

- fresh observations were measured after candidate selection;
- native/candidate arms were balanced;
- all rows and hashes matched;
- plan divergence was verified;
- no policy result is claimed if conditions are incomplete.

Held-out confirmation is stronger than candidate-only evidence, but it still
does not include full search/amortization unless separately accounted.

### 13.3 Negative full-cost replay

A negative full-cost replay means:

- native, gate, search, and candidate work were compared;
- complete acquisition cost was recorded;
- the declared result lost to native;
- timeouts and censored rows were retained;
- no false promotion was manufactured.

A negative replay is valid publishable evidence for the controller and
economics, even if no policy wins.

### 13.4 Verified promotion

A verified promotion requires:

- exact correctness;
- repeated stable measurements;
- a structural or tested plan difference;
- effect above threshold;
- positive net benefit after complete cost;
- held-out evidence where the protocol requires it;
- persistent/replay evidence for policy reuse;
- no contradicted policy state.

No result in this repository should be called a verified production promotion
unless all applicable gates are met.

## 14. Benchmark evidence

### 14.1 Official JOB native diagnostic

The latest official JOB native-only diagnostic attempted all 113 published
queries:

- 112 completed;
- `26c` timed out at 30 seconds;
- successful median latency was 323.33 ms;
- successful P95 was 7.575 s;
- successful query/fetch sum was 179.377 s;
- complete block elapsed 272.959 s.

This is a million-row-scale feasibility result, not a candidate or
optimization comparison.

### 14.2 Official JOB bounded-controller replay

The complete 113-query first-round replay used a frozen H20 decision.

Outcomes:

- 72 gate skips;
- 36 rejections;
- 4 heuristic skips;
- 1 admission timeout;
- 0 promotions.

Costs:

- admission P: 710.188 s;
- gate/search S: 3965.843 s;
- held-out evaluation E: 0 s;
- attributed total: 4676.031 s.

The replay had 324 candidate-validation records. Of those, 194 were positive
and 107 exceeded 5%, but these remained candidate measurements. No held-out
policy saving was established.

This is a strong negative full-controller result for the selected protocol,
not proof that all JOB configurations or longer horizons can never pay.

### 14.3 JOB-Complex candidate pilot

The public 30-query JOB-Complex workload is a more likely optimization-family
test because it includes complex joins, string filters, and non-primary-key
relations.

Native pilot:

- 28/30 native queries completed;
- queries `5` and `12` timed out.

The complete r3 candidate sweep used 30 queries and seven arms:

- 210 arm evaluations;
- 192 correctness-verified arms;
- 64 positive correct arm/query pairs;
- 14 queries had at least one positive correct arm;
- native trials had at least one timeout for `11`, `12`, and `22`.

The strongest candidate-only observation was `q22 + hash-only`:

- native median: 20.092 s;
- candidate median: 0.970 s;
- median paired saving: 19.122 s.

This is strong evidence of native-plan false negatives, but it is not a
whole-workload or held-out policy result.

### 14.4 TPC-DS scale 1

The TPC-DS scale-1 fixture was generated by DuckDB and loaded identically into
isolated PostgreSQL databases.

The 10-query pilot found that TPC-DS query `95` + hash-only was a strong
candidate:

- pilot native median: 11.343 s;
- pilot candidate median: 2.251 s;
- pilot saving: 9.092 s.

Five fresh balanced held-out pairs measured:

| Pair | Saving |
|---:|---:|
| 1 | 9.137 s |
| 2 | 8.918 s |
| 3 | 9.015 s |
| 4 | 9.110 s |
| 5 | 9.181 s |

Median held-out saving: **9.110 s**.

All five pairs:

- matched exact row counts;
- matched exact result hashes;
- changed the structural plan hash.

This is currently the strongest potential-promotion candidate in the repository.
It is not yet an accepted policy. Search cost, full confirmation, repetition,
amortization, process replication, and policy lifetime remain required.

### 14.5 TPC-H-compatible scale 10

The local synthetic TPC-H-compatible fixture is not official TPC-H dbgen data.
At scale 10 it had 30,000 orders and 150,000 lineitems.

Three analytical queries were run with five trials per arm:

| Query | Fastest correct arm | Native median | Arm median | Saving |
|---|---|---:|---:|---:|
| revenue_by_nation | default/hash-only | 37.897 ms | 35.344/35.823 ms | 2.553/2.074 ms |
| customer_orders | hash-only | 12.998 ms | 12.058 ms | 0.940 ms |
| part_supplier | seq-only | 29.514 ms | 29.355 ms | 0.158 ms |

The faster non-divergent/default arms did not prove a different plan.
Divergent merge/nested/index/bitmap candidates were slower. The run is a
negative specificity control, not a full official TPC-H or promotion result.

### 14.6 Selective join controls

The join-crossover suite showed repeated false-negative behavior: nested-loop
plans were measured faster despite estimated costs being higher.

This evidence supported the central resource-allocation thesis:

- native plan cost is not perfectly predictive;
- distinct plans can provide real benefit;
- broad joins can reject alternatives;
- broad-rejected search can dominate the workload economics.

The evidence was repeated enough to establish candidate behavior, but it did
not prove broad native-postgres defeat or a full learned policy.

### 14.7 Scan-selectivity sweeps

The scan studies showed scale- and configuration-dependent behavior.

Worker-only arms often did not change the plan or launch additional workers.
Setup-cost and worker/setup combinations sometimes changed plans and measured
latency.

At 1M rows, candidate gross savings appeared, but full-search net benefit was
not established. The scan results illustrate that candidate family, fixture
size, data distribution, and overhead all interact.

### 14.8 A+B full-cost replay

A+B replay used five process blocks and 62,500 correct fresh executions across
scan and join queries. Methods included native, static-fixed, fixed search,
and budgeted search.

No configuration was accepted. Native won the equal-query mixture at every
declared horizon.

The main finding was not that every candidate is bad. It was that search
procedures can remain profitable at the candidate level while the complete
method loses after acquisition and failed search cost.

### 14.9 Plan D feasibility

The ordered Plan D v2 pilot completed 11 queries and 11,000 correct fresh
executions. It found zero profitable accepted groups at H=100.

This completed a feasibility stop, not a learned-model failure. No model was
trained, and no admission policy was established.

### 14.10 AdaptiveShop

AdaptiveShop provides application-level safety and evidence, not optimizer
superiority.

The application suite and shop routes verify:

- transactional checkout;
- inventory and stock constraints;
- customer/cart/order behavior;
- analytics rendering;
- shadow-only optimize display;
- pool and server startup behavior;
- result rendering and route availability.

Candidate shop sweeps have found some small gross differences, but they are
candidate demonstrations rather than promotions or whole-store workload wins.

## 15. What is currently proven

The repository currently establishes:

1. **Correctness infrastructure is implementable.** Exact row counts and
   result hashes can be used to reject incorrect candidate executions.

2. **Plan identity can be structurally distinguished.** Relation, sort,
   predicate, join, and worker fields can be included in plan hashes.

3. **Candidate plans can outperform native plans on selected queries.**
   Selective joins, some scan cases, JOB-Complex queries, and TPC-DS query 95
   provide candidate-level evidence.

4. **Candidate wins do not imply system wins.** Official JOB, A+B, and
   historical full-arm studies show expensive search and broad rejected work
   can dominate the workload.

5. **TPC-DS query 95 has a strong potential promotion candidate.** It has
   five fresh balanced held-out pairs, exact result correctness, plan
   divergence, and a 9.110-second median saving.

6. **Timeouts and failures must remain censored.** PostgreSQL 30-second
   statements are not successful 30-second measurements.

7. **The application can display and control shadow-only experiments.**
   AdaptiveShop restores and serves the application while isolated research
   fixtures remain separated.

8. **Full-cost evidence is more informative than speedup alone.** Search,
   validation, recurrence horizon, and held-out cost change interpretation.

## 16. What is not proven

The repository does not prove:

- that AdaptiveDB improves every workload;
- that the 26-entry catalogue is complete;
- that estimated cost predicts realized benefit;
- that a trained admission model improves native execution;
- that TPC-DS query 95 should be promoted in production;
- that the TPC-DS result replicates across processes or hardware;
- that JOB-Complex large gains form a profitable whole workload;
- that policy reuse survives regime drift;
- that policy rollout is production-ready;
- that the system works safely on heterogeneous DBMS engines;
- that resource, network, storage synchronization, or cloud cost is reduced;
- that P95/P99 latency improves at workload level.

The central publication and project opportunity remains open.

## 17. Opportunity for future projects

### 17.1 Promotion protocol for TPC-DS query 95

The immediate next project is to turn the TPC-DS candidate signal into a fully
qualified promotion study.

Required steps:

1. repeat the pilot in at least three independent processes;
2. include native and seven candidate arms;
3. use a separate discovery and held-out confirmation sample;
4. run at least 5-10 balanced confirmation pairs;
5. charge complete search and all failed candidates;
6. require exact rows, hash correctness, and plan divergence;
7. test H20, H100, and H500 projections without pooling horizons;
8. evaluate policy TTL and whether repetition exceeds 600 seconds;
9. report paired confidence intervals and worst-case pairs;
10. record a clear promoted, rejected, or inconclusive outcome.

This could provide the first genuinely held-out potential promotion in the
repository. It must not lower thresholds or include uncorrected setup cost.

### 17.2 Policy lifecycle and reuse

The next major engineering opportunity is an exact-query, regime-aware policy
registry.

Features:

- exact SQL and parameter identity;
- data/statistics fingerprint;
- native plan hash;
- candidate plan hash;
- promotion evidence;
- validation cost;
- expected recurrence;
- expiry;
- reuse count;
- regression count;
- stale-state reason;
- challenger schedule.

The registry should:

- reuse policies only under matching regime fingerprints;
- avoid re-search for identical known plans;
- amortize search cost across repeated executions;
- trigger challenger evaluation after drift;
- roll back after consecutive paired regressions;
- restart safely from SQLite or another durable store.

This would convert the current in-memory demonstration into a lifecycle
controller and create a new systems contribution beyond candidate search.

### 17.3 Data and statistics fingerprinting

The current system does not know enough about the data regime to reuse a policy
reliably.

Future fingerprints should include:

- table cardinalities;
- predicate-selectivity estimates;
- actual versus estimated rows;
- statistics freshness;
- relation size and I/O cache state;
- native plan hash;
- candidate plan hash;
- table growth and distribution drift.

A policy proven for one selectivity range should not be assumed valid for a
broader range or stale statistics. The fingerprint is an important bridge
between candidate validation and safe reuse.

### 17.4 Better opportunity gate

The opportunity gate is currently rule-based.

A future project could implement a calibrated gate using only
admission-time features:

- frequency;
- native latency;
- workload regime;
- estimated recurrence;
- candidate portfolio size;
- historical hit rate;
- historical full-search cost;
- candidate family uncertainty;
- baseline plan shape;
- estimated row cardinality;
- drift state.

No post-validation latency, result hash, or promotion outcome can be used as a
training feature. The label must be a full-cost positive/negative opportunity
outcome.

Suitable approaches include:

- calibrated logistic regression;
- histogram/boosted trees;
- cost-sensitive ranking;
- sequential rejection;
- contextual bandits;
- abstention-aware classifiers.

The primary metric should be realized net benefit or regret, not accuracy.

### 17.5 Search-budget control

The current catalogue may validate too much work for small recurrence.

Future search controllers should:

- cap candidate count;
- stop on sufficiently strong repeated evidence;
- reject low-value families early;
- preserve plan-divergence evidence;
- budget EXPLAIN and shadow wall time;
- compare candidate families rather than candidate count;
- report search ablation at every budget.

Candidate search can be measured as paid information. The question is how much
uncertainty to purchase before choosing native.

### 17.6 Shadow infrastructure optimization

A production shadow could be:

- copy-on-write;
- ephemeral;
- warm-cache isolated;
- resource-capped;
- geographically close;
- synchronized asynchronously;
- reused for multiple adjacent candidates.

Infrastructure cost must be priced in:

- shadow startup;
- cache warming;
- storage synchronization;
- memory/CPU/I/O;
- network transfer;
- contention;
- candidate isolation.

A candidate result that saves query latency but consumes the shadow infrastructure
for hours may still be uneconomic.

### 17.7 Policy-aware primary execution

The exact-query policy path can be improved by separating:

- policy lookup;
- policy applicability;
- policy execution;
- observation;
- rollback;
- policy expiry.

Future work should persist policy state between processes and provide:

- exact primary/shadow digest matching;
- parameterized query templates;
- policy version;
- data fingerprint;
- observed versus expected latency;
- consecutive bad observations;
- challenger state;
- rollback history.

## 18. Future benchmark opportunity

### 18.1 JO-BComplex

JOB-Complex is a promising candidate benchmark because it explicitly challenges
native and learned optimizers with complex predicates and non-key/string joins.

Future protocol:

- run all 30 queries;
- use multiple process runs;
- require native and candidate result hashes;
- use 5-10 held-out repetitions;
- distinguish candidate-only and held-out policy effects;
- run frozen search without retuning against results;
- compare native, static hints, candidate portfolio, and an overhead-aware gate.

The strongest candidate families should be derived from fresh evidence, not
assumed from the 3-query pilot.

### 18.2 TPC-DS

TPC-DS is currently the strongest held-out opportunity.

The next step is:

- repeat TPC-DS query 95 in multiple processes;
- test hash-only and alternate candidates;
- measure complete confirmation cost;
- execute at larger scale factors;
- test drift and cache state;
- add process-level confidence intervals;
- run a whole 10/99-query controller replay.

TPC-DS query 95 can become the strongest publication figure if it survives
complete search cost and independent replication.

### 18.3 TPC-H

TPC-H is useful as a negative-specificity and reproducibility control.

It may be useful for:

- standard comparability;
- full workload method economics;
- no-divergence controls;
- official dbgen scale-factor validation;
- testing that the system does not promote arbitrary faster-looking arms.

The repository's synthetic TPC-H-compatible fixture should never be described
as official TPC-H.

### 18.4 AdaptiveShop

AdaptiveShop can provide:

- realistic application SQL;
- store transactions;
- customer/order workload regimes;
- analytics recurrence;
- a visible user-facing demonstration.

Future work should separate:

- candidate benchmark;
- full controller replay;
- primary policy application;
- web request latency;
- checkout correctness;
- monitoring overhead.

The shop app is a systems demonstration, not evidence of universal optimization.

## 19. Publication opportunity

### 19.1 Possible claim

A careful research claim could be:

> MetaQuery provides a correctness-preserving, cost-accounted framework for
> deciding when to investigate alternative query plans, and it distinguishes
> candidate plan benefit from end-to-end adaptation economics. In a controlled
> workload, it can expose substantial false-negative alternatives, while
> full-cost replay shows that search and rejected work can prevent the system
> from outperforming native PostgreSQL.

This claim is supported by the current architecture and measurement scripts.

### 19.2 Unsupported claims

Do not claim:

- benchmark-wide optimizer superiority;
- universal PostgreSQL false-negative reduction;
- successful learned admission;
- a single candidate improves the whole workload;
- TPC-DS query 95 is promoted;
- JOB-Complex candidate wins imply production gains;
- policy reuse is production-safe;
- resource/energy efficiency was measured;
- formal correctness beyond the read-only benchmark SQL.

### 19.3 Strongest future paper contribution

The strongest future paper would combine:

1. exact shadow correctness;
2. repeated balanced candidate evaluation;
3. explicit plan divergence;
4. complete opportunity/search/validation cost;
5. policy lifecycle and rollback;
6. regime-aware reuse;
7. negative and positive benchmark sections;
8. candidate heterogeneity and hysteresis;
9. robust process replication;
10. native and static baselines.

The result may be:

- positive at a narrow TPC-DS query/policy level;
- negative at official JOB or complete workload level;
- mixed across candidate families;
- a cost-accounted no-advantage result.

All outcomes are publishable if reproduced and scoped honestly.

## 20. Recommended next project sequence

### Phase A: Turn TPC-DS query 95 into a promotion candidate

Goal:

- independently replicate query 95 hash-only benefit;
- run complete held-out confirmation;
- evaluate H20/H100/H500 net benefit;
- record exact policy/amortization cost.

Stop condition:

- no robust held-out benefit;
- cost of search exceeds recurrence;
- correctness or plan divergence fails;
- process replication disagrees.

### Phase B: Implement policy lifecycle

Goal:

- persist exact policies;
- reuse only matching fingerprints;
- monitor and roll back regressions;
- report policy hits and stale invalidations.

Stop condition:

- reuse creates incorrect or negative-policy behavior;
- no repeatable net benefit;
- lifecycle overhead exceeds gain.

### Phase C: Add calibrated opportunity admission

Goal:

- predict whether the complete search action is worthwhile;
- learn from full-cost labels;
- abstain under uncertainty;
- compare against native, static gate, and always-search baselines.

Stop condition:

- no held-out improvement over a simple gate;
- model inference adds more cost than it saves;
- data is insufficient for template generalization.

### Phase D: Add drift and resource-aware controls

Goal:

- separate workload regimes;
- fingerprint data/statistics;
- account for CPU/memory/IO;
- challenge stale policies safely.

Stop condition:

- fingerprints cannot generalize;
- resource cost cannot be measured reliably;
- rollback latency exceeds recovery benefit.

## 21. Final conclusion

MetaQuery currently presents a credible systems opportunity:

> A database meta-optimizer should decide whether optimization is worth doing,
> not merely find a faster plan in a benchmark sample.

The strongest existing candidate evidence is TPC-DS query 95 with hash-only
configuration, supported by fresh held-out exact-result pairs and plan
divergence. JOB-Complex also shows broad candidate false-negative potential,
while official JOB replay and TPC-H-compatible testing show that optimization
effort can lose after search cost or remain weak.

The future project is therefore not simply “add a better plan predictor.”
The higher-value opportunity is to combine:

- correct candidate evidence;
- process replication;
- exact policy identity;
- drift-aware reuse;
- full-cost gate decisions;
- rollback and policy lifecycle;
- held-out workload economics;
- native, static, and always-search baselines.

That combination would make MetaQuery more than a demo and more than a plan
catalogue. It could become a rigorous study of when database optimization effort
actually deserves to be spent.
