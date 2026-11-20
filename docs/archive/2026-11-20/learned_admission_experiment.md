# Plan D: bounded admission-gate feasibility

> Archived complete pilot history, consolidated 2026-11-20. The final v2
> feasibility result supersedes earlier pending/incomplete statuses below.
> See [current Plan D evidence](../../experiments.md#plan-d-learned-admission-feasibility).

## Scope and protocol

This experiment is separate from A+B. It does not change production behavior or
overwrite the historical gross-speedup labels. The audited v4 traces cannot
justify a full-cost learned gate: 87/96 promoted flags lack validation cost, the
nine positive candidate-net rows come only from selective joins, and one archived
run is duplicated.

Approved plan:
`docs/superpowers/plans/2026-11-19-plan-d-learned-admission.md`.
Design:
`docs/superpowers/specs/2026-11-19-plan-d-gate-feasibility-design.md`.

`experiments/learned_admission/protocol.json` freezes:

- Three paid native probes plus one paid native plan acquisition.
- Join plans route to hash-only/nestloop-only; other plans route to
  workers-4-only/setup-cost-100-only. No query winner lookup.
- Two arms, three discovery pairs each under a 2,000 ms total discovery cap;
  one shortlist and ten new confirmation pairs; no runner-up retry.
- Correctness, nine positive confirmation pairs, >5% effect and positive
  100-repetition projected action net are required for acceptance.
- Primary H=100; separate secondary H=20 and H=500.
- One pilot covering 11 queries and eight conservative template groups. Further
  process blocks are forbidden unless pilot evidence passes readiness.
- At most three process blocks (seeds 42–44), with a 30-minute soft limit each.

The learning feasibility gate requires accepted, positive incremental action net
at H=100 in two distinct template groups, and nonprofitable actions in two other
groups. Repetitions and horizons do not count as independent groups. Rejected
actions cannot acquire positive labels merely from unhinted timing noise.

## Measurement

Reuse A+B's read-only, repeatable-read paired measurements and rollback-isolated
settings without editing those helpers. Admission probes precede search. Every
phase has distinct sample IDs, and primary/shadow native results must match.
Fresh native and action-result streams each contain 500 new primary executions;
method order alternates. The action-result stream stays native when confirmation
fails.

```
action_net(H) = matched_native_total(H) - action_execution_total(H) - action_search_cost
admitted_gate_net(H) = action_net(H) - probe_cost - gate_inference_cost
abstained_gate_net(H) = -probe_cost - gate_inference_cost
native_gate_net(H) = 0
```

Action setup/routing and all failed search work are charged; adding setup cost
can reverse acceptance. Probe cost is charged once, even when the gate abstains.
Shared connection/metadata initialization and artifact persistence remain
disclosed harness exclusions. No financial infrastructure or online throughput
claim follows from these offline policy values.

Partial probes, interrupted search and failed/partial fresh streams retain
observations/cost and cannot become complete training rows. The deadline includes
harness wall time; final-step overrun is retained rather than censored.

## Commands

Do not seed, serve adaptive traffic, run tests or run other benchmarks concurrently
with the pilot.

```powershell
uv run pytest tests/unit tests/integration -q
uv run ruff check experiments/learned_admission tests/unit/test_learned_admission.py tests/integration/test_learned_admission_db.py

# Diagnostic only, excluded from readiness:
uv run python -m experiments.learned_admission.collect `
  --protocol experiments/learned_admission/protocol.json --seed 42 `
  --output experiments/results/learned-admission/smoke-2026-11-20 --smoke

# Pilot, unique directory:
uv run python -m experiments.learned_admission.collect `
  --protocol experiments/learned_admission/protocol.json --seed 42 `
  --output experiments/results/learned-admission/pilot-2026-11-20/run-42
```

Read `readiness.json` only after `results.json` is complete. If false, stop before
replication or model fitting. If true, use the same protocol and sibling run-43
and run-44 output directories sequentially. The collector verifies a completed,
passing pilot and matching source hashes before allowing replication.

## Implementation status

- **116 unit/integration tests passed** before the frozen pilot.
- New scoped Ruff clean.
- Marked SELECT-1 smoke completed; not evidence of benefit.
- Review findings were reproduced and corrected before collection: complete
  registered inventory, independent phase IDs, supported confirmation, immutable
  fixture/source identities, validated predecessor seeds/purposes, and immediate
  halt before another measurement after an integrity failure.
- A read-only guard test initially entered collection in a pytest temp directory
  because the guard was missing. That owned subprocess was canceled; no data was
  mutated. The test now denies database access at the boundary and catches the
  missing guard without Docker; the guard is implemented.
- Revised SELECT-1 smoke-v2 also completed, explicitly excluded.
- `evaluate.py` is intentionally absent until readiness passes. Logistic
  regression/tree fitting is conditional, not a required artifact of a failed
  feasibility pilot.

No shop reseeding, production changes, commits, pushes or novelty claims.

## Pilot outcome: incomplete because of elapsed-time interruption

The frozen seed42 pilot was launched under
`experiments/results/learned-admission/pilot-2026-11-20/run-42`.
It stopped at its declared soft deadline; seeds43/44 and real model fitting were
not run.

- scan_rare completed 500 native + 500 action executions, all correctness checks
  passing, with no accepted configuration. Search cost was 451.95 ms and paid
  probe cost was 85.97 ms.
- scan_medium was interrupted after 157 observations per branch. Its confirmation
  had 10/10 positive pairs and ~39.92 ms median saving, but the full search cost
  (~5,203.12 ms) exceeded projected savings at the fixed H=100, so it was correctly
  rejected before fresh evaluation. This is not an accepted profitable label.
- Total saved block elapsed time was 5,890.37 seconds. One scan_medium native
  client query/fetch measurement alone recorded 5,798,375.99 ms (~96.6 minutes);
  the corresponding full execution was 5,798,575.90 ms.
- A post-run `pg_stat_statements` check on primary reported max server execution
  of 3,599.32 ms for the corresponding parameterized scan pattern, not 97 minutes.
  The discrepancy is consistent with client/host suspension or another client
  scheduling/transport interruption. The precise environmental cause is unproven.
- The soft deadline was checked immediately after that atomic execution returned;
  all elapsed overrun is retained. It was not censored, subtracted or retried.
- Only 1 of 11 opportunities completed. Readiness is **unassessed**, not a
  negative model result and not evidence of insufficient class diversity across
  all workloads. Partial streams cannot enter fitting.

The original manifest/results are preserved. A new pilot, with unchanged protocol
and a new study root, requires explicit approval; do not expand the deadline or
silently replace this run. Keep the host awake and avoid Docker/host pauses for
any approved rerun. This interruption does not invalidate the separately completed
A+B experiment.

## Authorized unchanged rerun: useful partial evidence, integrity stop

With explicit user approval, the exact protocol and source hashes were checked
against the first manifest and rerun under
`experiments/results/learned-admission/pilot-2026-11-20-rerun-1/run-42`.
The original interrupted run was preserved.

The rerun completed nine opportunities and **9,000 fresh executions, all correct**.
It stopped on the tenth query, inventory_turnover, when its first nested-loop
candidate produced a different ordered result hash despite 120 rows on both arms.
The failure was preserved and no further pair was acquired.

A separate read-only diagnostic reproduced the *exact* native and candidate
hashes from the failure, with equal row multisets but different row order.
`inventory-order-diagnostic.json` records this evidence; it is not training data.
Thus this is an order-sensitivity limitation of the conservative checker on an
unordered GROUP BY result, not evidence of a different row multiset. No checker,
SQL fixture or protocol was changed to bypass the failure.

### Single-opportunity positive (not a complete pilot/model result)

join_selective accepted `join:nestloop-only` after independent confirmation.
Its search cost was 2,487.0 ms and paid native probe cost 319.6 ms. Fresh primary
prefix net benefit after **both** costs was:

| Horizon | Net after paid probes/search |
|---|---:|
| 20 | -2,215.80 ms |
| **100 (primary)** | **+412.33 ms** |
| 500 | +13,822.02 ms |

First observed break-even was 89 executions. This is one process block and one
template group; no cross-block uncertainty or broad superiority is established.
The other eight complete opportunities accepted no configuration and were
negative at H=100 after paid probes/search.

Full rows for completed opportunities are in `completed-opportunity-audit.json`,
marked partial-block diagnostics. They must not be silently substituted for the
missing eleven-query pilot.

**Readiness remains unassessed:** nine of eleven opportunities completed, with
only one positive template group observed. No replication or model fitting ran.
Any order-aware comparison or deterministic-order fixture change requires tests,
a separately versioned/approved protocol and a new pilot—not a silent rerun of
this failed evidence.

## V2 deterministic-order fixture follow-up (2026-11-20)

User approved preparing/testing a new fixture version. Added:

- `experiments/learned_admission/fixtures/analytics-ordered-v2.json`
- `experiments/learned_admission/protocol-v2.json`

V2 orders each unordered aggregate by its unique grouping key. top_products now
orders by `sold DESC, product_id ASC` before LIMIT, so both membership and output
order are deterministic on ties. sales_trend already orders by its unique group
key and is unchanged. Ordering/sort work remains in measured query cost; it is not
stripped out or charged away.

The live application SQL, frozen v1 protocol, timing thresholds and correctness
checker are unchanged. Hashes were checked against the previous v1 manifest.
V2 has explicit identity `ordered-analytics-v2` and a distinct fixture path;
existing protocol/fixture checks prevent continuation of v1 evidence as v2.

TDD: 14 expected missing-feature failures before implementation, then all 15
new tests passed. Live tests verify exact ordered hashes under hash/nested-loop
hints, unchanged full row multisets for non-LIMIT queries, and deterministic
LIMIT membership using tied VALUES data (no table mutations).
Final unit/integration suite: **131 passed**; scoped Ruff clean.
Fresh-context review found no important issues. Graph updated to 1,232 nodes;
SQL parser and semantic-label refresh warnings remain.

**No full v2 pilot has been launched.** With explicit approval, start a new study:

```powershell
uv run python -m experiments.learned_admission.collect `
  --protocol experiments/learned_admission/protocol-v2.json --seed 42 `
  --output experiments/results/learned-admission/ordered-v2-pilot-2026-11-20/run-42
```

Never combine v1 and v2 rows. Replication/training remains conditional on a
complete v2 pilot passing the original H100 template-diversity gate.

## V2 pilot completed: feasibility stop, no model fitted

User approved collection. All eleven opportunities completed in **273.32 seconds**
under `experiments/results/learned-admission/ordered-v2-pilot-2026-11-20/run-42`.
All **11,000 fresh executions** passed strict correctness checks. The deterministic
fixture change resolved the prior ordered-hash obstruction without relaxing the
checker.

Pilot readiness at H=100:

- Zero positive template groups.
- Eight negative template groups.
- No invalid opportunities.
- Stop reason: `fewer_than_two_positive_template_groups_at_H100`.
- No configurations accepted; seeds43/44 and model fitting were not run.

Every shortlist received ten independent confirmation pairs. scan_medium,
scan_common and join_selective each won all ten pairs, but projected savings at
the frozen H=100 did not cover complete search/confirmation cost. Eight other
queries failed the nine-wins rule. All eleven failed projected net profitability.
This is not a trained-model failure: the prescribed action failed to supply the
required diverse profitable labels, so learning was not attempted.

The measured always-invoke-action workload (including paid acquisition) lost
13,179.78 ms against native at H=100 across all eleven queries. Secondary H=20
and H=500 totals were -12,998.86 ms and -13,776.31 ms. Because all actions rejected
their candidates, the fresh action streams were unhinted; differences between
their execution times and native streams are not configuration benefits.
Horizon totals are separate and must not be added together.

`feasibility-summary.json` preserves per-opportunity rows and rejection reasons.
The earlier v1 +412.33 ms selective-join observation was a single-run finding and
did not recur as an accepted profitable action in this complete pilot; do not
present it as replicated net superiority.

**Plan D endpoint:** valid completed feasibility study, insufficient positive
opportunity diversity for learned-gate evaluation. No threshold, budget, horizon
or route was retuned. The recommended next step is the project wrap-up with
separate gross latency and full-cost system tables, not more post-hoc tuning.
