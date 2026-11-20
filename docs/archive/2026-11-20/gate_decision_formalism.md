# Opportunity-Gate Decision Formalism (Phase 2)

> Archived proposal, consolidated 2026-11-20. See
> [current decision and cost model](../../research_context.md#decision-and-cost-model).
> Earlier label-readiness and same-plan assumptions below have been superseded.

Status: proposal, 2026-10-04. Implements the "expected value" step of the
research sequence. No code changes — this doc defines the decision rule that
Phase 3 trains against and Phase 5 executes live.

## 1. What the gate decides

For each query pattern `p` with telemetry `(freq, latency)` and a bounded
candidate set `C`, the gate answers one question:

> Given what we know *before* validating anything, is the expected net
> benefit of searching strictly positive — with margin?

Searching means: generate candidates, EXPLAIN-filter them, shadow-validate
survivors, correctness-check, and promote-or-reject. Every step has a cost.

## 2. Decision rule

```
EV(search | p) = max over c in C of [
      P(improve | c, context(p))
    × E[savings_per_rep | improve, c, p]
    × E[reps | p]
    − E[validation_cost | c, p]
] − risk_penalty(p)

SEARCH iff EV(search | p) > gate_margin, else SKIP.
```

Terms:

- `P(improve | c, context)`: calibrated probability the candidate is both
  correct and faster. Phase 1 result: this must be learned to *distrust*
  planner cost (est-cost AUC 0.36 against promotion), not follow it.
- `E[savings_per_rep]`: expected per-execution latency delta conditional on
  improvement. Measured reference: 23.3 ± 1.6 ms/rep (selective join, n=5).
- `E[reps | p]`: expected recurrence = `frequency_per_min × regime_lifetime`.
  Regime lifetime comes from the drift detector: time until the workload
  regime is expected to change. A fast query seen 10,000× beats a slow query
  seen 3× — recurrence dominates latency in this product.
- `E[validation_cost | c, p]`: expected shadow + EXPLAIN + correctness cost.
  Measured reference: ~355 ms (selective), ~1.8 s (broad, mostly rejected
  candidates). Candidates with identical plans to native cost ~0 (skipped
  pre-validation — already implemented as the divergence filter).
- `risk_penalty(p)`: regression severity × P(regression). Bounded above by
  the rollback machinery (Phase 4 hardens the bound).
- `gate_margin > 0`: hysteresis against noise. Calibrated in Phase 3; the
  current heuristic (`min_net_benefit_ratio`, `min_expected_savings_ms`)
  is the uncalibrated special case of this rule.

## 3. Value-of-information reading

Each shadow validation is a purchased observation. Validate candidate `c`
iff its expected value of information is positive:

```
EVI(c) = P(promote | c, info) × E[net | promote] − validation_cost(c) > 0
```

Stopping rule (fixed budget, no sequential peeking needed at our scale):
evaluate candidates in estimated-net order, stop early when the remaining
candidates' upper-confidence EVI is negative. Same-plan candidates are
pruned before costing (already implemented).

## 4. Worked example (measured numbers, selective join)

```
P(improve) ≈ 1.0 (nested-only promoted 5/5; calibrated model will say < 1)
E[savings] ≈ 23.3 ms/rep,  E[reps] = 20 (configured window)
E[validation] ≈ 355 ms,    risk ≈ small (hash-verified, rollback armed)

EV ≈ 1.0 × 23.3 × 20 − 355 = +111 ms  →  SEARCH (promote path taken)
Break-even reps = 355 / 23.3 ≈ 16.
```

Broad join, same math: ~2.2 s validation, no measured improvement on any
candidate → EV negative → SKIP after cheap EXPLAIN filtering (this is the
-0.52 end-to-end lesson: the gate must reject *before* paying validation).

## 5. Training label for Phase 3 (frozen)

From frozen traces, for each (pattern, candidate) row with net benefit `nb`
and validation cost `vc`, both measured:

```
y = 1  iff  nb > 0        (realized net benefit positive)
```

Features: pre-validation only (est cost, candidate kind, selectivity,
template identity + enriched plan-shape features after the enrichment
pass). `measured_ms`, hashes, speedups are label-adjacent and excluded by
the assertion guardrail in `experiments/analyze_traces.py`.

Model comparison metric (held-out templates): total realized net benefit
of the policy "validate top-k by predicted EV, promote iff measured net >
0" versus static-threshold and planner-cost-only policies — never raw
accuracy, never per-execution latency alone.

## 6. Mapping to existing code models

- `Opportunity.expected_net_benefit` becomes the EV estimate above (today:
  rough heuristic in `OpportunityGate._rule_based_gate`).
- `NetBenefitEstimate` gains `prob_improvement` as a *calibrated*
  probability (today: placeholder) and `expected_savings_ms` conditioned
  on improvement rather than unconditional.
- `E[reps]` needs a regime-lifetime estimator — new, fed by the drift
  detector (Phase 4). Until then: configured horizon with a documented
  assumption (current: 20-rep window).

## 7. Open parameters (Phase 3 calibrates, Phase 5 executes)

`gate_margin`, risk_penalty weights, regime_lifetime estimator, candidate
ordering under the fixed budget. None are tuned here — tuning them on the
same traces that define them without held-out templates would be leakage.
