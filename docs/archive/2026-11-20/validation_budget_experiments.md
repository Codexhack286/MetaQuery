# A+B: full-cost replay and budget-aware sequential rejection

> Archived protocol/results narrative, consolidated 2026-11-20. The canonical
> current summary and reproducibility commands are in [experiments](../../experiments.md#ab-full-cost-replay).

## Scope

This is an **experiment-only submitted replay**, not an online controller rollout.
Production promotion, rollback, query registration, storefront and checkout are
unchanged. Existing controller edits were already present and remain uncommitted.

Implementation: `experiments/validation_budget/`.
Approved plan: `docs/superpowers/plans/2026-11-19-amortized-benefit-sequential-validation.md`.

## Frozen protocol

`experiments/validation_budget/protocol.json` has SHA-256
`a95cb80f38a745cd08503dfecfe5b2f25df21bdb368a53c5fcd723326b3cb190`.

- Methods: native, static-fixed3 (50 ms threshold), fixed3, fixed10, budgeted.
- Queries: scan_rare, scan_medium, scan_common, join_selective, join_broad.
- Dataset: existing deterministic 1M-row scan and 1M-order join fixture.
- Seeds 42–46 are five separate process invocations and change order, not data.
- Reference recurrence for decisions: 100; evaluated prefixes: 20/50/100/250/500.
- Discovery: 2,000 ms wall-time cap, checked between complete pairs. Overruns
  count in full; no shrinking candidate catalogue or post-hoc threshold changes.
- Same candidate configuration order per query/block across methods; fixed
  methods also allocate round-robin. Exact configuration duplicates are merged,
  not configurations sharing an operator tree.
- Ten fresh confirmation pairs for at most one shortlisted candidate: exact
  correctness, stable hashes, at least nine positive pair savings, effect strictly
  above 5%, projected 100-repetition saving above all optimization cost.
- Failed confirmation falls back to native; there are no runner-up retries.

Budgeted screening uses the frozen median-saving + twice-MAD rejection heuristic
after three pairs. This is **not a sequential confidence bound**. All survivors
still require independent fixed confirmation.

## Measurement and cost boundary

Each shadow pair shares a repeatable-read read-only snapshot; each arm uses an
explicitly rolled-back savepoint to undo `SET LOCAL` before the next arm.
Native/candidate first order alternates per candidate/phase with seeded offset.
Raw server plans are captured separately from client query/fetch timings.
Failed second arms retain completed first-arm evidence, failure identity and
total cost. PostgreSQL statement timeout is 30 seconds.

Fresh primary executions use balanced rotated method order and the same
transaction/timeout path. All five methods execute the actual future stream.
No discovery sample enters confirmation; neither phase supplies evaluation data.
Results are conservatively order-sensitive.

Headline total is:

```
method_total(H) = complete screening/search/confirmation wall time
                + actual primary execution wall times through H
net_ms(H)       = matched native_total(H) - method_total(H)
```

Optimization wall time includes failed work, settings, EXPLAIN, query/fetch,
hashing, scheduling and decision overhead. It excludes shared harness connection
initialization/metadata and artifact serialization/checkpoint I/O, which are
explicitly identified in the manifest. Fresh execution time includes settings,
query/fetch, hashing and transaction overhead, including selected-policy lookup.
No method-specific connection is opened outside its accounting; primary/shadow
connections are common to the block.

This is elapsed-time economics, not a financial/resource model. Shadow storage,
replication, continuous infrastructure cost and production concurrency are not
priced here.

## Running

Do not run alongside tests, seed scripts, benchmarks, web requests, or adaptive
background loops. No fixture loader is called by this runner.

```powershell
uv run pytest tests/unit tests/integration -q
uv run ruff check experiments/validation_budget tests/unit/test_validation_budget.py tests/integration/test_validation_budget_db.py

# Invoke separately and sequentially for each seed 42,43,44,45,46:
uv run python -m experiments.validation_budget.runner `
  --config experiments/validation_budget/protocol.json --seed 42 `
  --output experiments/results/validation-budget/evaluation-2026-11-19/run-42

uv run python -m experiments.validation_budget.analyze `
  --runs experiments/results/validation-budget/evaluation-2026-11-19 `
  --output experiments/results/validation-budget/evaluation-2026-11-19/report
```

Every output directory must be new. The runner checkpoints completed observations,
current method cost and interruptions. A transient Windows atomic-replace lock
has bounded retries outside method timing; persistent failures propagate.

Manifests contain SQL, catalogue/aliases/commands, source hashes, dirty diff digest,
git revision/status, PostgreSQL settings/version, fixture counts, ordering seed
and frozen configuration. The analyzer rejects duplicate seeds, incompatible
protocol fingerprints and incomplete query/method matrices, and excludes explicitly
marked smoke runs. Keep all raw files gitignored.

## Analysis

`summary.json` and `per-block.csv` include all methods, workloads and horizons:
optimization cost, validation count, gross saving, full-cost net benefit,
confirmation rejection, first observed break-even, primary regressions, and the
fixed10 selection reference. Fixed10 is a reference, not an oracle.

The equal-query mixture gives each fixture the same number of executions.
Comparisons include native/static for all methods, and fixed3/fixed10 for budgeted.
Bootstrap intervals resample **whole process blocks**, 10,000 times at seed 42;
with only five blocks they are exploratory. Prefix horizons are correlated.

Search cost reduction alone is not success. A must show cost recovery on fresh
execution; B must improve fresh net benefit without hiding missed opportunities,
failures or regressions. Report recurrence-dependent wins as such. Do not extend
horizons or retune rules until a positive result appears.

## Verification and run status (2026-11-19)

- Baseline unit suite: 62 passed.
- New implementation plus existing unit/integration suites: **93 passed**.
- New scoped Ruff: clean.
- `SELECT 1` + scan_rare smoke completed with independent fresh observations.
  Smoke artifacts are outside the evaluation root and are not research evidence.
- First smoke uncovered a transient Windows checkpoint replacement failure;
  the original failed run was preserved, a regression test was added, and a
  subsequent smoke completed.
- Fresh-context review found protocol-mixing and partial-ledger defects; each
  was reproduced with failing tests and corrected before freezing final runs.
- Final five-process evaluation and analysis completed under the root above.
- All 62,500 fresh executions passed correctness checks. There were 15
  shortlisted query/method/block cases and 150 independent confirmation pairs;
  **no configuration passed acceptance**, so every fresh execution used native
  settings. This does not mean every configuration is intrinsically unhelpful.
- Shop suite was not rerun: no shop/production code changed, and that suite
  destructively reseeds fixtures. Its prior review result was 30 passed.
- Secondary six-query shop replication is deferred until the primary matrix
  can be followed by a separately declared generalization study; it was not
  run in this initial evaluation.

## Final primary result: negative

Five complete blocks, no excluded blocks. At H=500 (500 executions of **each**
of the five queries), mean elapsed-time net disadvantage against native was:

| Method | Additional total time vs native |
|---|---:|
| static-fixed3 | 4,484.1 ms |
| fixed3 | 9,172.9 ms |
| fixed10 | 10,888.4 ms |
| budgeted | 10,163.5 ms |

Budgeted saved 724.9 ms relative to fixed10, but cost 990.6 ms more than fixed3,
5,679.4 ms more than static, and 10,163.5 ms more than native. Exploratory
block-bootstrap intervals for budgeted's net advantages at H=500 were:

- vs fixed10: +166.8 to +1,316.4 ms; 4/5 positive blocks.
- vs fixed3: -1,285.0 to -696.2 ms; 0/5 positive blocks.
- vs static: -6,211.4 to -5,143.3 ms; 0/5 positive blocks.
- vs native: -10,606.5 to -9,720.6 ms; 0/5 positive blocks.

The equal-query mixture was negative versus native at **every** preregistered
horizon. Because all methods fell back to native, any isolated positive
per-query prefix is timing variation, not evidence of an optimized policy.
Cost-saving against fixed10 alone does not meet B's success criterion.

### Diagnosis (not a post-hoc protocol change)

For scan_medium, scan_common, join_selective and join_broad, **no candidate**
received three discovery pairs in any method/block. The full round-robin
catalogue consumed the 2-second cap before the minimum evidence requirement.
Budgeted performed only 17–18, 27–28, 37–39 and 10–13 pairs respectively
across those queries in its five blocks; spread over 25 configurations, that
cannot give any candidate three samples. Therefore its early-rejection rule
could not activate on the expensive queries. Most search policies simply spent
their budget and declined to select.

scan_rare did reach repeated discovery and generated the 15 shortlists across
methods/blocks, but none passed independent confirmation. Budgeted discovery
hit its cap in 22/25 cases and exhausted candidates in 3/25; fixed10 hit the cap
in all 25 cases. Static skipped 15/25 cases at its screening threshold.

**Conclusion:** this protocol tests an overly broad round-robin search under
a tight budget. It does not establish that adaptive validation is generally
ineffective, but neither A nor B is supported here. A new small-portfolio or
candidate-major protocol would require a separately approved, preregistered
experiment; do not replace these results or change the frozen cap.

## Prior art and claim boundary

Sequential elimination/racing is established. A focused check of the
[CRAN irace documentation](https://cran.r-project.org/web/packages/irace/index.html)
confirms iterated racing/F-race for automatic configuration and cites
López-Ibáñez et al. (2016), DOI `10.1016/j.orp.2016.09.002`.
This small check is not an exhaustive novelty review. Do not label the median/MAD
screen novel or statistically certified; the potential contribution is an honest
evaluation of optimization expenditure and recurrence-dependent realized benefit.
