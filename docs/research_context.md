# MetaQuery: research context and current conclusions

**Canonical research guide. Updated 2026-11-20.**
See [experiment evidence](experiments.md), [implementation](architecture.md)
and the [historical log](research_log.md) for provenance.

## Identity and research question

- **MetaQuery**: the whole project.
- **AdaptiveDB** (`adaptivedb/`): external PostgreSQL observation, bounded
  configuration search, shadow validation and policy lifecycle.
- **AdaptiveShop** (`shop/`): PostgreSQL-backed e-commerce application and demo.

The research question is **when optimization effort is worth spending**, not
whether an ML model can replace PostgreSQL's optimizer.

> MetaQuery investigates optimization as a resource-allocation decision:
> purchase evidence about bounded alternatives only when recurring execution
> savings can justify acquisition cost and risk.

This is the framing of an investigation, not a demonstrated novel algorithm.
PostgreSQL remains the query planner/executor. There is no implemented or
evaluated learned admission policy; the production ML gate remains a stub and
the estimator remains heuristic.

## Current conclusions

| Finding | What the evidence supports |
|---|---|
| Controlled selective joins can run faster under alternative hints | Repeatable query-level phenomenon, including planner-estimated-worse alternatives |
| 1M-row scan configurations can improve measured latency | Size- and configuration-dependent candidate evidence; not full-controller profitability |
| A+B full-cost replay | Negative against native across all declared mixture horizons; budgeted search beat fixed-ten but lost to fixed-three/static/native |
| Plan D complete ordered v2 pilot | 11 queries, 11,000 correct fresh executions; no accepted profitable groups at H=100; training stopped by design |
| Earlier Plan D v1 selective-join observation | Single-run +412.33 ms after probe/search at H=100; not replicated as an accepted profitable action in v2 |
| Safety/application implementation | Working application, conservative validation and tested lifecycle primitives; not production-ready autonomy |

The v2 pilot is **a completed feasibility stop**, not evidence that a fitted
ML model failed: no model was fitted. Neither a classifier that always abstains
nor fewer validations alone establishes improvement over native execution.

The project remains useful as a course/system deliverable and an honest
measurement study. It does not establish benchmark-wide optimizer superiority,
production economics or publication novelty.

## Decision and cost model

For information available before search, the conceptual rule is:

```text
EV(search | context)
  = P(useful accepted result | context)
    * E[saving per execution | useful result, context]
    * expected future executions
    - E[complete search and confirmation cost | context]
    - risk penalty

search only if EV exceeds a declared margin
```

The cost is the **whole action**, including failures and rejected alternatives,
not just its winning candidate. Admission probes and inference also cost money
or time even when search is rejected. If candidate EXPLAIN features are used
before admission, their acquisition is paid work, not free features.

This is a conceptual expected-value model. Probability calibration, uncertainty
bounds and regime-lifetime estimation are not demonstrated current capabilities.
The sequential median/MAD screen used by A+B is a heuristic rejection rule,
not a confidence sequence or formal value-of-information guarantee.

For measured evaluation:

```text
total_method_time(H) = complete method-specific optimization cost
                     + actual subsequent execution time through H
realized_net_ms(H)   = matched native time(H) - total_method_time(H)
```

Plan D separates acquisition from the search action:

```text
action_net(H) = native_time(H) - action_execution_time(H) - complete_search_cost
admitted_gate_net(H) = action_net(H) - paid_probe_cost - inference_cost
abstained_gate_net(H) = -paid_probe_cost - inference_cost
```

For a constant saving `s > 0` and complete upfront cost `K`, cost recovery is
`ceil(K/s)` executions; strictly positive profit requires `floor(K/s)+1`.
Empirical break-even should use actual cumulative observed times. H=20/100/500
prefixes share executions and must not be summed or treated as independent.

Historical worked example: selective validation about 355 ms, saving about
23.3 ms/rep, implied candidate-path break-even about 16 repetitions. The **whole
workload** still lost because rejected broad-join validation was expensive.
It is not the break-even for every new protocol.

## Why cheaper overhead could help

Real candidate speedups can exist while validation costs exceed their recurring
value. Reducing redundant search, connection/setup, planning, measurement or
confirmation expense can lower break-even. Reuse and better candidate budgeting
are plausible engineering directions, not proven improvements here.

Illustration, not a result: saving 10 ms/query repays 3,000 ms at 300 executions,
but repays 300 ms at 30. Profit is strictly positive only beyond those exact
recovery points.

Lower overhead cannot make a bad configuration useful. Fewer checks are not a
valid improvement if they raise false selections or weaken correctness.
The project shows this dependency; it has not shown that an overhead breakthrough
would automatically outperform native PostgreSQL.

### Cost boundaries

Current full-cost experiments measure elapsed-time economics with explicit
exclusions for shared harness initialization and result persistence. They do not
price shadow storage, continuous compute/RAM, data synchronization, monitoring,
replication traffic or all contention/resource opportunity costs. Some older
sweeps record only median single-trial overhead; those are not full-search costs.

Infrastructure omissions cannot be called negligible merely because data is
small. Production-scale profitability needs an explicit measured model.
Ephemeral shadows/copy-on-write branches may reduce infrastructure cost, but
restore latency, changed pages, compute, cache state and sync are not free and
remain unimplemented/unvalidated here.

## Safety and measurement rules

- Matching exact fetched row counts and nonempty SHA-256 hashes before acceptance.
- Read-only trusted SQL, statement timeouts and transaction-local settings;
  reversed pair order must not contaminate native measurements.
- No lower correctness/promotion thresholds to manufacture a win.
- `/optimize` is display-only, not an online policy promotion.
- No global `ALTER SYSTEM` changes; runtime policies use `SET LOCAL`.
- Keep identical operator-tree configurations when execution GUCs can change
  memory/spill behavior; a structural plan hash does not prove equal runtime.
- Repeat and balance measurements. Separate discovery, confirmation and fresh
  evaluation. Do not select and report on the same sample.
- Preserve failed work, deadlines, raw commands, plans, rows/hashes and costs.
- Unordered result sequences can hash differently despite equal multisets.
  Plan D v2 uses explicit SQL ordering/tie-breaks instead of weakening hashes.
- Treat read-only SQL as an execution restriction, not a general security sandbox
  for untrusted functions or external side effects.

## Trace validity and ML scope

The legacy v4 freeze contains 262 candidate rows and 96 `promoted` flags.
87 flags are gross-speedup fallbacks without validation cost. The nine
positive candidate-net rows all derive from selective joins, and an archived
matrix source duplicates trial 5. Candidate rows are not independent search
opportunities; missing cost is unknown, not zero.

`experiments/analyze_traces.py` still includes post-validation `correct_int` in
its historical feature list. Do not reuse that whitelist for admission learning.
No source-code repair was silently included in this documentation pass.
Estimated-cost-ratio AUC around 0.31 is an exploratory, workload-dependent signal,
not calibrated profitability prediction or proof that cost is always inverted.

Future training requires:

1. Reliable opportunity-level full-cost labels with actual positive and negative
   examples across distinct templates.
2. Admission-time-only features; no candidate measured time, actual rows,
   correctness, result hash, outcome, source filename or query identity.
3. Held-out canonical template/generator groups: keep seeds, sizes, selectivity
   variants and horizons together. Source-file prefixes alone are insufficient.
4. Training-only preprocessing and model selection, explicit constant fallbacks
   for uninformative folds, and net-benefit—not accuracy—as the primary metric.

Contextual bandits are allowed as a future light-RL direction. Deep/full RL,
direct plan prediction and replacement of the native optimizer are outside the
agreed initial scope. The contradictory blanket RL ban in the old backlog is
superseded by this distinction.

## Evaluation and claims

Compare identical SQL/data against **native PostgreSQL**, not an undefined
"base SQL." Baselines should include never-search, static threshold, fixed search,
and any proposed gate under the same cost boundary.

Report median/P95 latency, cumulative workload time, full optimization overhead,
net speedup, break-even, validations/acceptances, correctness failures/timeouts
and uncertainty. P95 is not established by every existing script; add it only
from adequate raw samples and label missing metrics honestly.

Keep candidate-level speedups separate from system-level net results. A
Fastest-Found reference is retrospective, bounded by the tested candidate set,
and not a free deployable oracle. Fresh measurements are required after selection.
Published Bao/Lero numbers can provide context but are not head-to-head
comparisons across different hardware/workloads. Full Bao/Lero reproduction was
explicitly opted out unless separately requested.

Standard benchmark names require actual corresponding data/methodology.
The repository's synthetic TPC-H-compatible loader is not official TPC-H.
JOB/IMDB data remains external and missing locally. More bytes alone do not
prove optimizer difficulty; vary query structure, selectivity, distributions,
statistics and recurrence.

Do not claim universal PostgreSQL superiority, production readiness, multi-engine
support, energy/resource savings, successful learned gating or formal safety
guarantees from current results.

## Related work

Background reading, not verified novelty/exclusivity claims:

| Work | Relevance |
|---|---|
| Bao (Marcus et al., SIGMOD 2021) | Native-optimizer steering and contextual bandit hints |
| Lero (PVLDB 2023) | Learning to rank plans; useful evaluation structure |
| OtterTune (SIGMOD 2017) | Workload-driven configuration tuning |
| Self-driving DBMS vision (CIDR 2017) | Observe/decide/act architecture |
| DBA Bandits | Bandit/safety framing for physical design |
| CherryPick (NSDI 2017), Tuneful | Search budgets, noisy measurements and parameter significance |
| AutoSteer | Automated steering-space discovery and engine-specific hints |
| Learned-optimizer re-evaluation literature | Native baselines, train/test leakage and generalization |
| irace / iterated F-race | Sequential rejection/configuration racing is established, not new here |

Focused checked reference: [irace](https://cran.r-project.org/web/packages/irace/index.html),
López-Ibáñez et al. (2016), DOI `10.1016/j.orp.2016.09.002`.
Verify primary papers before formal bibliographic or novelty claims. The
[original review](../prd.md) and [archived background](archive/README.md) retain
the broader literature discussion.

## Next steps and optional backlog

**Current recommendation: wrap up**, not keep retuning until a win appears.

1. Consolidate native/candidate/full-cost metrics and protocol-specific figures.
2. Present the working shop/schema/atomic checkout and honest safety boundaries.
3. State the negative A+B result and Plan D feasibility stop explicitly.
4. Folder restructuring is a separate next task; do not move evidence/source now.

Optional, separately approved research:

- A smaller or better-ranked search portfolio with a preregistered budget.
- Instrumentation/overhead reductions with unchanged correctness and fresh tests.
- AdaptiveShop full-path replication; cost-constant grids (`random_page_cost`
  1.1/2/4/8, cache 1/4/16 GB, CPU-index cost .0025/.005/.01, work_mem
  default/16/64/256 MB) only as bounded local candidate experiments.
- Statistics-quality changes (targets 10/100/500), explicit stale-statistics
  workloads, and multi-transition selective/broad regimes with attributed rollback.
- Official JOB, official TPC-H, STATS, or TPC-DS only when feasible and fully
  identified; synthetic JOB-style queries are not the official suite.
- A repaired label freeze and grouped learned/bandit trial only after independent
  positive opportunity diversity exists.

Each is an optional backlog item, not an authorized action. Keep the original
negative runs and source versions, freeze decisions before testing, and never
extend horizons or tune on held-out outcomes merely to obtain positivity.
