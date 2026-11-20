# MetaQuery — Benchmark & Future Research Context

> Archived source snapshot, 2026-11-20. See [current research context](../../research_context.md)
> and [experiment evidence](../../experiments.md). Earlier readiness/novelty claims
> below are historical, not current conclusions.

This file captures the benchmark discussion and recommended next steps for the future course of the MetaQuery research. It is intended to give the research/coding agent context without repeating the full project history.

## 1. Current Research Position

MetaQuery should not be framed as "an AI optimizer that replaces PostgreSQL."

Core position:

> MetaQuery is an external, asynchronous, risk-aware meta-optimizer that decides **when optimization effort is worth spending**, explores a bounded set of alternatives, validates them safely, and promotes only candidates whose measured recurring benefit justifies optimization cost.

The central research phenomenon is:

```text
PostgreSQL planner estimate
        vs.
actual execution behavior
```

A controlled join workload has already demonstrated a planner-cost false negative: a structurally different nested-loop plan had a higher estimated cost but substantially lower measured runtime, and the candidate was promoted repeatedly after correctness and amortization checks.

The next goal is to determine whether this behavior generalizes beyond the current controlled workload.

---

## 2. Why Use Standard Benchmarks?

Standard benchmarks are needed to test whether the MetaQuery idea generalizes beyond handcrafted workloads.

The evaluation should answer:

1. Can MetaQuery improve query performance relative to native PostgreSQL?
2. Does it avoid unnecessary exploration when no useful alternative exists?
3. How often does planner-cost ranking miss empirically beneficial candidates?
4. How much optimization/search/validation overhead does MetaQuery introduce?
5. Can recurring savings amortize that overhead?
6. Does the behavior persist across different query structures, data distributions and scales?
7. Does it remain useful under workload/data changes?

A benchmark speedup alone is not the research contribution.

---

## 3. Lero as an Evaluation Reference

The current reference paper is:

**Lero: A Learning-to-Rank Query Optimizer (PVLDB 2023).**

Lero evaluates:

- query execution performance;
- optimization cost;
- adaptation to dynamic data;
- plan exploration;
- resource constraints.

It compares against PostgreSQL's native optimizer and uses workload families including:

- IMDB + JOB;
- STATS / STATS-CEB;
- TPC-H;
- TPC-DS.

It also reports a conceptual **Fastest Found Plan** produced by exhaustive candidate search.

The useful lesson for MetaQuery is the **evaluation structure**, not Lero's algorithm.

MetaQuery's research question remains different:

> Lero asks how to select/rank plans better.

> MetaQuery asks whether optimization effort itself is worth spending, which alternatives deserve exploration, and whether recurring measured benefit justifies that effort.

---

## 4. Benchmark Families

### 4.1 TPC-H

Useful for controlled analytical scaling.

Common research scale interpretation:

```text
SF1    ~1 GB
SF10   ~10 GB
SF100  ~100 GB
```

Treat these as approximate planning targets and verify actual generated footprint before formal claims.

Recommended use:

- SF1: development/CI;
- SF10: main practical research scale;
- larger scales such as SF50/SF100: optional stress experiments if hardware allows.

Important: the existing MetaQuery fixture is **TPC-H-compatible**, not official TPC-H. Do not call the current synthetic data official TPC-H.

### 4.2 JOB / IMDB

JOB is a realistic multi-join workload over the IMDB schema.

Its value is query complexity and join behavior rather than extreme database size.

Use it to test:

- multi-table joins;
- join-order/plan alternatives;
- realistic query structure;
- planner behavior under less artificial workloads.

### 4.3 STATS / STATS-CEB

STATS has more complex/non-uniform data characteristics than simple synthetic data.

Use it to test:

- cardinality estimation;
- distribution complexity;
- plan robustness;
- planner-cost false negatives outside the current synthetic workload.

### 4.4 TPC-DS

TPC-DS is a complex analytical benchmark.

Important caveat:

Official TPC-DS spans roughly 1 GB (scale factor 1) to 100 TB. Research implementations often use much smaller subscale configurations.

Therefore:

- only use official TPC-DS claims when the official methodology is actually followed;
- otherwise call them subscale/research TPC-DS configurations;
- do not force TPC-DS into the project if the required scale is impractical.

---

## 5. Scale Strategy for MetaQuery

MetaQuery does not need a huge database just for the sake of size.

The important economic relationship is:

```text
Optimization Value approx= Savings per execution x Recurrence
```

For example:

```text
5 ms query × 10 executions
→ very little optimization value

2 s query × 10,000 executions
→ very large potential value
```

Because MetaQuery pays an exploration/validation cost, scale should be treated as an experimental variable.

Suggested tiers:

### Small
~1 GB class

Use for:

- debugging;
- CI;
- fast iteration.

### Medium
~10 GB class

Use for:

- primary research experiments;
- meaningful query costs;
- practical local evaluation.

### Large
~50–100 GB if feasible

Use for:

- stress testing;
- scaling analysis;
- checking whether candidate benefits persist with increasing cardinality.

The shadow database means large experiments cost more because candidate validation requires another PostgreSQL instance.

Do not make 100 GB a mandatory target for every benchmark.

---

## 6. Dataset Size Is Not the Same as Query Difficulty

Do not assume the largest benchmark automatically gives the strongest research evidence.

A smaller but complex/non-uniform benchmark can be more useful for optimizer research than a very large regular synthetic dataset.

Therefore vary:

- data size;
- query complexity;
- selectivity;
- join cardinality;
- data distribution;
- workload frequency.

A good combination is:

```text
AdaptiveShop
    ↓
integrated application workload

JOB / IMDB
    ↓
realistic multi-join workload

TPC-H
    ↓
controlled scalable analytical workload
```

Add STATS and TPC-DS when practical.

---

## 7. Recommended Evaluation Structure

### A. Standard benchmark performance

Compare:

```text
Native PostgreSQL
Static policy
MetaQuery
```

Measure:

- total execution time;
- mean/median latency;
- variance;
- relative improvement.

Do not use a single benchmark as proof of universal superiority.

### B. Fastest-Found reference

Where feasible, exhaustively evaluate a bounded candidate space to obtain:

```text
Fastest Found Plan
```

Example:

```text
Native       = 100
MetaQuery     = 82
FastestFound  = 76
```

This tells us how much of the available candidate-space improvement MetaQuery recovers without exhaustive execution.

### C. Optimization cost

Measure separately:

```text
candidate generation
planner/EXPLAIN time
shadow execution
correctness validation
decision overhead
```

### D. Net-benefit / amortization

Measure:

```text
recurring runtime savings
-
optimization/search/validation cost
```

and calculate break-even executions.

Example:

```text
Validation cost = 300 ms
Saving/execution = 27 ms

Break-even ≈ 12 executions
```

Then evaluate beyond break-even.

### E. Opportunity-selection quality

Track:

```text
Queries observed
      ↓
Queries gated
      ↓
Candidates generated
      ↓
Candidates validated
      ↓
Beneficial candidates
      ↓
Promotions
```

This evaluates whether MetaQuery spends optimization resources selectively.

### F. Planner-cost false negatives

Classify candidate outcomes:

```text
                         Actually beneficial?
                       YES              NO

Planner says cheaper   TP               FP

Planner says worse     FN               TN
```

The **FN quadrant** is especially important to MetaQuery:

```text
estimated_cost(candidate)
>
estimated_cost(native)

but

runtime(candidate)
<
runtime(native)
```

The current controlled join sweep already demonstrates this phenomenon.

---

## 8. Controlled Workloads Must Remain

Do not replace the current controlled workloads with standard benchmarks.

They serve different purposes:

```text
Controlled workloads
        ↓
mechanism / causal evidence

Standard benchmarks
        ↓
realism / generalization

AdaptiveShop
        ↓
integrated application workload
```

Recommended controlled workloads:

- join-strategy crossover;
- cardinality misestimation;
- scan selectivity;
- memory-sensitive operations;
- parallelism where useful;
- workload drift.

The selective join should remain the positive-control workload.

---

## 9. Positive and Negative Controls

A convincing evaluation should contain both.

### Positive

```text
Alternative plan
→ correctness passes
→ runtime improves
→ recurring savings amortize cost
→ PROMOTE
```

### Alternative exists but is worse

```text
Plan diverges
→ correctness passes
→ runtime worse
→ REJECT
```

### No meaningful divergence

```text
Same plan
→ skip expensive validation
```

### Not economically worthwhile

```text
Potential improvement
but low recurrence / high experimentation cost
→ DO NOT OPTIMIZE / REJECT
```

Success should not be defined as maximizing promotion count.

---

## 10. The Negative End-to-End Result Is Useful

Current MetaQuery runs can show negative end-to-end net performance inside a short repetition window because validation overhead is paid immediately.

Do not artificially hide or eliminate this.

Instead test increasing recurrence:

```text
20
50
100
500
1000
...
```

and plot cumulative net benefit.

Conceptually:

```text
Net benefit
    ↑
    │                /
    │              /
    │           __/
────┼──────────/────────→ executions
    │        /
    │_______/
            ↑
         break-even
```

The existing selective-join experiment already has a documented break-even point of about 16 repetitions under its experimental setup.

---

## 11. Shadow Database Cost

The full economic model should eventually distinguish:

### Candidate-level cost

```text
Search
Planning/filtering
Shadow execution
Correctness validation
Measurement
```

### Shared system-level cost

```text
Shadow PostgreSQL
Storage
CPU/RAM
Data synchronization
Monitoring
```

The current research does not need a full shadow-infrastructure cost model immediately.

Later, shared shadow cost can be:

- amortized across candidate evaluations; or
- estimated from actual resource consumption.

This should become part of the system-level economics if deployment cost is evaluated.

---

## 12. Recommended Research Sequence After AdaptiveShop

### Step 1 — Integrate AdaptiveShop

Use its transactional + analytical workload as an application-level trace source.

### Step 2 — Finish controlled validation — DONE (2026-09-22/23, see `docs/research_log.md`)

The selective join was extended with:

- independent data sizes (small 10k/100k, medium 100k/1M, large 200k/2M);
- multiple seeds/distributions (seeds 42/43);
- repeated full-arm trials (5 trials, fixture reloaded per trial);
- confidence intervals (95% CIs on net speedup, per-rep saving, overhead).

Result: planner-cost false negative replicated in 15/15 sweep cells; selective join promoted 5/5 trials (~23 ms/rep saving, break-even 16 reps); scan/misestimation controls promoted 0. Do not redo — extend only (e.g. large sweep is at 5 trials; add selectivity levels or seeds if new questions arise).

### Step 3 — Start feasible standard benchmarks

Priority:

1. TPC-H around SF10 or similar manageable scale;
2. JOB/IMDB;
3. STATS if feasible.

Add TPC-DS only if an evaluation at a meaningful scale is practical.

### Step 4 — Establish baselines

At minimum:

```text
Native PostgreSQL
Static policy
MetaQuery
```

Optionally add the Fastest-Found reference for a bounded candidate space.

### Step 5 — Evaluate optimization economics

For each benchmark record:

- search cost;
- validation cost;
- total optimization overhead;
- recurring savings;
- break-even point;
- net benefit.

### Step 6 — Analyze planner-cost false negatives

Measure how often planner-cost ranking would reject candidates that are empirically worthwhile.

### Step 7 — Dynamic workload experiments

Change data distribution and/or workload composition and test whether MetaQuery can reconsider optimization decisions.

### Step 8 — ML only after the heuristic baseline is solid

The future ML task should be:

> **Can a learned model better decide which optimization opportunities are worth validating?**

or:

> **Can a learned model improve candidate ranking under a fixed optimization budget?**

Do not initially frame the ML work as replacing PostgreSQL's optimizer.

---

## 13. What Would Count as a Strong Publication Result?

Do not use only:

> "MetaQuery beats PostgreSQL by X%."

A stronger result is:

```text
1. MetaQuery improves performance on multiple workload families
        +
2. It identifies cases missed by planner-cost ranking
        +
3. It avoids unnecessary exploration on negative controls
        +
4. Optimization cost is explicitly measured
        +
5. Recurring benefit amortizes search/validation cost
        +
6. Results survive repeated trials / workload variants
        +
7. AdaptiveShop demonstrates the mechanism in a realistic application
```

An especially strong result would demonstrate:

```text
Native PostgreSQL
       ↓
planner-selected plan

MetaQuery
       ↓
selectively explores divergent alternatives
       ↓
finds better empirical plan
       ↓
validates
       ↓
promotes
```

while showing that the system does not waste resources when the opportunity is weak.

---

## 14. Important Claims to Avoid

Do not claim:

- MetaQuery universally outperforms PostgreSQL.
- MetaQuery is production-ready.
- MetaQuery supports multiple database engines.
- ML improves optimization performance before a proper model study.
- The current TPC-H-compatible fixture is official TPC-H.
- One successful promotion proves general superiority.
- Large database size alone guarantees MetaQuery will perform better.

Every such claim needs independent evidence.

---

## 15. Final Research Framing

The strongest eventual framing is:

> **MetaQuery investigates database optimization as a resource-allocation problem. Instead of assuming that every expensive query should be optimized or that planner cost is sufficient to identify useful alternatives, it selectively spends optimization resources, experimentally validates bounded alternatives, and evaluates whether recurring measured benefit justifies the cost and risk of obtaining it.**

Standard benchmarks should test whether this principle generalizes beyond controlled workloads.

The evaluation should therefore answer both:

> **Can MetaQuery find better execution behavior?**

and the more important question:

> **Can MetaQuery determine when finding that better behavior is worth the cost?**

---

## 16. Evaluation Scope and Sequencing (decided 2026-10-04, kept for later phases)

Primary claim: beat native PostgreSQL + static threshold on **net** benefit. Stretch claims handled without full reproductions:

- **Fastest-Found reference (nearly free):** sweeps already exhaust the bounded candidate space, so report "MetaQuery recovers X% of available improvement" against this oracle. This is Lero's own yardstick and costs no extra compute.
- **Published-numbers comparison:** cite Lero/Bao reported speedups alongside ours with explicit "different workloads, not head-to-head" framing. Zero compute.
- **Full Bao/Lero reproduction:** explicitly opted OUT unless a venue demands it (weeks of fragile work: training pipelines, GPU needs, pg_hint_plan surgery). Scope on request only.

Phase 3 scoreboard (when reached): native, static, planner-cost-only, MetaQuery-heuristic, MetaQuery-learned, Fastest-Found.

Rough part-time time sketch: Phase 1 feature signal 0.5-1 day (+1-2 if plan-feature enrichment needed); Phase 2 formalism 0.5 day; Phase 3 bake-off 1-3 days; Phase 4 safety 3-7 days; Phase 5 online pilot 2-4 days; Phase 6 eval + writeup 1-2 weeks (TPC-H data-gen dominates).
