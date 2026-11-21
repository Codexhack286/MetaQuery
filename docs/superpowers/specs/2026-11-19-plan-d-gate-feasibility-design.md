# Plan D: label audit and a bounded learned-admission experiment

Status: design approved in conversation; implementation plan drafted at
`docs/superpowers/plans/2026-11-19-plan-d-learned-admission.md`. Audit complete;
no training or validation collection has been launched.

## Intent

Test whether an interpretable model can decide **whether to run a fixed,
bounded optimization procedure**, improving full-cost realized net benefit
against never-search, static and simple economic baselines. Predicting which
configuration is fastest is not the objective.

The preceding A+B negative result is preserved. Its broad round-robin search
starved expensive candidates. A learned admission gate cannot repair that search
procedure; learning whether to invoke it would mostly learn abstention.

## Audit evidence

Audit artifact (gitignored):
`experiments/results/plan-d-audit-2026-11-19/audit.json`.

### Frozen v4

- 262 candidate rows, 96 marked promoted.
- 87 promoted rows have zero recorded validation cost and no positive recorded
  net benefit. `trace_builder` deliberately falls back to measured improvement
  for sweeps lacking net fields; these are gross-speedup labels, not profitable
  search labels. Historical files must not be silently relabeled.
- Only nine rows carry positive candidate net benefit; all derive from
  join_selective. Three profitable candidate rows from one opportunity are not
  three positive opportunities.
- The full-path matrix source is an exact byte duplicate of archived trial 5;
  remove this duplicate from any new dataset, without deleting either archive.
- 56 rows record nonzero validation cost; all 56 have an empty candidate-name
  field in the flattened trace. Raw hint commands still exist upstream.
- 178 rows have enriched plan features. Missing cost is unknown, never free.
- Sixteen source-prefix groups are not sixteen independent workload families.
  Seed/size replicas of the same query generator must stay together.

`experiments/analyze_traces.py` currently lists `correct_int` among pre-features;
correctness is post-validation and must be forbidden in new gate models. That
historical analyzer is not a safe whitelist to reuse verbatim.

### A+B

- 25 query/block opportunities; 100 non-native method decisions.
- 3,674 discovery pairs, 150 confirmation pairs.
- Zero accepted configurations. There is no positive evidence of a profitable
  full-search action to train a two-class profitability gate from this experiment.
- A positive realized difference between two unhinted evaluation streams is
  timing noise, not evidence that invoking search found a useful policy.
- Discovery plans/timings were purchased inside search. They cannot become free
  admission-time features.

### Scan-parallel archives

Useful repeated latency evidence and worker/plan observations, but their net
values subtract median single-trial cost rather than the full search procedure.
Raw per-trial overhead totals and independent deployed-policy results are absent.
Do not promote these labels into full-search profitability labels.

**Verdict:** existing data supports gross-signal diagnostics, not an honest
two-class test of Plan D's full-search-net claim.

## Recommended smallest viable next experiment

### 1. Define one learnable action

Use a new, explicitly versioned **two-configuration search action**. This is not
a post-hoc replacement for A+B.

- If the unhinted estimated plan contains a join: hash-only and nestloop-only.
- Otherwise: workers-4-only and parallel-setup-cost-100-only.
- Routing uses estimated plan structure, never query ID, prior winners, measured
  candidate latency or held-out labels.
- Three discovery pairs per candidate; shared 2,000 ms discovery cap.
- Same independent ten-pair confirmation and correctness/effect requirements as
  A+B; at most one shortlist and no runner-up retry.
- Reference horizon for the underlying search procedure is fixed at 100.
- Primary evaluation and pilot feasibility horizon is **H=100**. H=20 and H=500
  are separately reported secondary sensitivity analyses. Never sum overlapping
  prefix results or pick the headline horizon after observing outcomes.
- If the action itself still yields no independently confirmed profitable
  opportunities, stop: there is no useful positive class for this gate.

This constrained action does not test the full 25-arm catalogue, nor demonstrate
that learning fixed the production optimizer.

### 2. Collect only if the user approves

Trusted workloads: the five existing scan/join queries plus six AdaptiveShop
analytics queries. Use existing data; no seed/reload, new schema or external
benchmark download. Explicit submission avoids the unresolved registry mapping.

Pilot: one independent process block covering all 11 opportunities. Record
complete evidence even on failure. Continue to two further blocks only if the
pilot produces both:

- positive full-action net benefit at H=100 on at least two
  different normalized query templates with accepted configurations; and
- nonprofitable actions on at least two other normalized templates.

This is a feasibility stop, not a statistical sample-size guarantee. A single
positive family does not establish broad generalization. Replication seeds change
order, not workload identity. Do not change the route/thresholds after the pilot.

Each block measures a new native stream and a new action-result stream for
500 primary executions/query; report prefixes 20, 100 and 500 separately.
Maximum initial collection: 33 search opportunities and **33,000 fresh primary
executions**. This is not the complete SQL execution count: at most 99 additional
native-probe executions, 396 discovery executions and 660 confirmation executions
are allowed, for **34,155 workload executions** overall. Up to 1,089 plan-only
EXPLAIN calls (33 native feature probes plus 1,056 paired arm plans) are separate,
paid acquisition work; metadata/transaction/SET statements are recorded but not
called workload executions. Failures reduce these maxima; there are no retries.

Each process block has a proposed 30-minute soft elapsed-time limit, checked
between atomic measurement steps. Charge any final-step overrun, preserve partial
artifacts, and do not fit/report a complete-prefix result from an incomplete block.
Do not increase this limit automatically. Thus the pilot can stop after one block;
the maximum three-block study has a nominal 90-minute envelope plus final-step
overruns. These are proposed scope limits, not measured runtime estimates.
Independent native/action order is balanced. For rejected candidates,
action-result execution remains unhinted.

### 3. Features and costs

Proposed admission-time feature set:

- median of three native probe executions;
- expected repetition horizon;
- native estimated cost/rows;
- native estimated join/sort/aggregate counts and parallel-plan flag.

Collect these **before** search, with timestamp/phase provenance. The learned,
static and economic gates share the same paid probe and feature-acquisition
boundary; never-search bypasses that boundary.

No candidate performance, correctness, result/plan hash identifiers, SQL text,
query identity, seed, source filename or measured search cost may enter the model.
Preprocessing/imputation/normalization must fit on training folds only.

For an opportunity at horizon H:

```
incremental_action_net(H)
  = matched_native_execution_total(H)
  - action_result_execution_total(H)
  - complete_search_and_confirmation_cost

gate_policy_net(H)
  = -paid_probe_and_feature_cost + incremental_action_net(H)  [if admitted]
  = -paid_probe_and_feature_cost                             [if abstained]
```

Probe acquisition is charged even if a learned/static/economic gate abstains.
Do not subtract it twice from admitted actions. Rejecting search is not a free
victory against native. Shared initialization and result persistence remain
explicitly disclosed exclusions, consistent with A+B.

Record the realized net as an economic target and acceptance/correctness evidence
separately. For binary learning, positive requires accepted configuration plus
positive incremental action net; an unhinted noisy fallback cannot create a
profitable-search positive. Evaluate policies using the observed continuous net
target, so rejected actions' real search costs remain visible.

### 4. Fit only after the feasibility check

Models: logistic regression and a shallow decision tree. No bandit, boosting,
deep learning or production integration.

Baselines:

- never search/native;
- always invoke this same bounded action;
- static native-latency threshold;
- simple recurrence-aware economic rule.

Thresholds, model complexity and economic-rule assumptions must be declared in
the implementation plan before fitting. Select between the two models and tune
any admission threshold using training-only grouped validation; never optimize
on outer held-out net benefit.

### 5. Grouping and honest interpretation

Canonicalize query templates across seeds, source copies, fixture sizes and
constant/selectivity variants. Keep all horizons from one opportunity and all
replicas of its query skeleton in the same outer group. Do not use the existing
source-prefix split as a family-generalization claim.

Primary diagnostic: leave-template-group-out. Additional stress test:
leave-generator-family-out (scan-selectivity, join-crossover, AdaptiveShop).
Report the small number of independent groups; duplicated horizon rows do not
increase independent sample size.

If a training fold has only one class, use an explicitly reported constant
fallback and mark that fold uninformative for two-class learning; do not discard
it or leak held-out examples into training. If effective groups/classes are too
few for train-only model selection, report insufficient evidence rather than
choosing a model from outer-test results.

Primary metric: total realized net benefit at **H=100** on held-out opportunities after gate
inference/probe/search costs, versus native and the economic rule. Secondary:
searches avoided, profitable opportunities missed, accepted-policy regressions,
correctness failures, net versus static/always-search and gross savings.

## Outputs and stop conditions

- Immutable raw dataset and provenance in a new gitignored run directory.
- Audited schema separating opportunity labels from candidate measurements.
- Group assignments and train/test exclusions saved before model fitting.
- All baseline/model outcomes reported, including constant fallback folds.
- No full benefit claim from gross prediction accuracy or fewer searches alone.
- If collection lacks positive opportunity diversity, stop before training.
- If held-out learning cannot outperform the economic rule, preserve the result
  and proceed to the native-versus-system project wrap-up.

## Non-goals and authority

No model training or collection in the current audit task. No production semantic
changes, normalization fix, safety relaxation, automatic deployment, fixture
reload, broad benchmark expansion, historical-label overwrite or novelty claim.
User approval is needed before the implementation plan and bounded collection.
Existing uncommitted work and raw archives remain intact; no commits/pushes.

## Builder check and proposed defaults

A fresh ML-systems reviewer identified two important ambiguities: primary-horizon
selection and the collection ceiling. Both are resolved above as proposed author
defaults: H=100 is primary, overlapping prefixes are never pooled; 33,000 counts
fresh primary executions only, all additional paid workload/plan calls have
explicit ceilings, and collection has a soft time limit. The user may change
these before approving the implementation plan. No other important builder
questions remained from that review.
