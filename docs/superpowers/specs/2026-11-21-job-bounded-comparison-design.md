# Official JOB: bounded frozen-controller comparison

**Status:** Design approved in conversation; implementation plan pending review.
No candidate runs are authorized until the separate launch gate.
**Budget chosen by user:** bounded comparison, approximately 1–2 hours.
**Proposed operational default:** one process block, seed42, hard7,200-second
collection limit. Implementation/testing time is separate from idle benchmark time.

## Intent and boundaries

Test whether the existing **production controller's first search opportunity**
can select useful configurations on official JOB, paying for the complete action.
This is a controlled direct replay, not a telemetry-driven deployment or a
reproduction of Bao/Lero. No model is fitted.

Compare against native PostgreSQL using the original113SQL files, pinned JOB
revision `a39603662e023e449cb2121997a5034df9e02ebf`, the authenticated IMDb
archive and the two already verified isolated JOB databases.
Do not modify `adaptivedb/`, `shop/`, catalogue ordering, SQL, statistics,
indexes, earlier protocols, safety rules or prior artifacts.

**Scope distinction:** use the unchanged production controller, not Plan D's
experimental two-arm action, A+B's full catalogue or the legacy JOB six-arm
sweep. Their search rules differ and their evidence cannot be pooled.

## Frozen decision path

Pin the runtime source hashes at current checkpoint `15beb27` and effective
settings before implementation. Benchmark-specific connection destinations and
output/log/SQLite paths may be overridden; decision settings may not.

Required production defaults:

- Rule-based latency threshold500ms; frequency threshold5/min.
- Synthetic replay frequency60/min for every query, explicitly assumed rather
  than measured production recurrence.
- Production estimated optimization cost100ms.
- Portfolio8, at most3 validation candidates,3 repeated validations per candidate.
- Measured effect strictly greater than5% and positive projected net at
  **H=20**, the unchanged production decision horizon.
- Production30-second **whole-shadow-validation asynchronous deadline**, including
  connection, native EXPLAIN/full fetch and candidate EXPLAIN/full fetch. Each
  SQL statement also retains the existing30-second server timeout. These are
  different clocks, not30seconds allowed independently for each shadow arm.
  Policy TTL600seconds and existing three-consecutive-observation rollback
  behavior remain unchanged.
- Fresh controller/search state per exact SQL, first search round only. Do not
  silently perform additional rotation rounds after observing rejections.

Call the existing rule gate with constructed trusted telemetry, then call the
unchanged `_process_opportunity` for admitted queries. Do not start warm/deep
background loops. Registration/telemetry matching is bypassed openly for trusted
replay, not reported as fixed or tested.

The production predictor currently ties candidates using placeholder estimates.
Preserve stable ranking/catalogue order: no runtime-driven reranking or
replacement of initial families to improve the outcome. Capture the emitted
portfolio, commands, ranks, validations and policy decision. Report the narrow
first-round coverage, not a best-of-25 search.

## Collection schedule and baselines

1. Validate asset hashes, exact113query inventory, both fixture markers,
   matching21table counts/index inventory, frozen source/settings and idle host.
   Verify disk/memory availability; no resource/GUC tuning.
2. Begin a7,200-second monotonic collection clock. Use a new output root; never
   overwrite/continue the earlier native pilot.
3. Shuffle the canonical113query IDs once with `random.Random(42)`.
4. Acquire **three new native primary query/fetch samples per query**, keeping
   exact row counts/hashes and full client-wall cost. Each30-second statement
   has a45-second client watchdog including worker startup/connect/cleanup.
   Finish this admission pass before candidate search so coverage is visible
   even if later search reaches the cap. Do not reuse the earlier pilot's
   observations as admission/confirmation/evaluation samples.
5. Admit using the existing rule gate and the arithmetic mean of the three
   **query/fetch-only** primary latencies: start immediately before SQL execute,
   stop after fetching all rows, exclude worker startup, connect, transaction/
   settings, hashing and persistence. All excluded acquisition work still entersP.
   This average is a controlled proxy for the production gate's average latency,
   not a claim of reproducing pg_stat_statements server timing.
   Pass the actual resulting
   Opportunity, including its unchanged heuristic fields, into the controller.
6. Process admitted queries in the same predeclared order. Each opportunity
   runs the unchanged complete first-round search/validation/decision. Promotion
   is only in the worker's isolated controller and run-local knowledge base,
   never application/runtime policy storage.
7. Immediately after each promotion, run **three new primary native/policy
   pairs**, balanced native-first/policy-first according to `(seed+pair_index)%2`.
   These samples were not available for candidate selection. Use the unchanged
   attributed execution path for policy observations, and an independent
   no-policy controller for native observations.
8. If the controller rejects/skips a query, its deployed branch is native:
   projected recurring saving is zero, with paid admission/search cost retained.
   Do not fabricate a native-vs-native timing win or execute unused runner-ups.

**Baselines:** native/never-search; frozen rule-gated production controller.
The rule gate is already the static threshold baseline—do not label a third
identical method as independent evidence. No always-search or learned-gate claim.

Three held-out pairs are a small diagnostic check, **not** new promotion criteria
or a replacement for the production3repetitions. Record whether fresh savings
persist, without changing the policy or retrying selection based on them.

## Costs and reported quantities

For each query record:

- `P`: complete elapsed admission acquisition cost, including failed probes,
  process/connection setup, settings, fetch, hashing and checkpoints.
- `S`: rule-gate invocation cost (also for skips) plus complete admitted-search
  action wall cost, including worker/controller setup,
  native and candidate EXPLAIN ANALYZE/full fetch, all rejected/failed candidates,
  hashing, ranking, decisions, isolated knowledge-base writes and checkpoints.
- `K_deployment=P+S`; skipped queries still payP. Never use only the winner's validation
  cost or the controller's narrower internal cost field as whole-method cost.
- `E`: complete held-out measurement wall cost, including all six executions,
  failed attempts, connection/setup, results, hashing and evaluation checkpoints.
  Evaluation is purchased experimental evidence, not free optimization work.
  Report **both** boundaries: deployment-path cost `K_deployment` and conservative
  whole-study acquisition cost `K_study=P+S+E`. Skipped/rejected queries payE=0
  because no selected-policy evaluation is run.
- Make clocks non-overlapping: admission workers produceP through their exit;
  the opportunity worker reports timestamped `search_start`, `search_end` and
  evaluation-phase boundaries. Charge process startup, controller construction,
  isolated persistence and final worker cleanup once toS; exclude only measured
  evaluation-phase wall segments fromS and put those intoE. Parent checkpoint/
  scheduling cost is also attributed once to the corresponding phase. Thus
  P+S+E reconciles to per-query attributed active collection wall, not time spent
  processing other queries between its phases, and not a sum of overlapping
  native/candidate/server timings. Separate admission/evaluation cost is not
  retroactively included in the frozen controller's internal decision.
- Shared asset/count/health preflight and final report generation are setup/
  harness exclusions disclosed separately. Collection wall time is also reported.
- Held-out paired client-wall observations include connection/settings/fetch/
  policy overhead. Report query-only timing separately; never subtract clocks
  with different boundaries.
- `s`: median of the three held-out **paired differences** between primary
  native wall time and policy wall time, only when all six results are correct
  and all policy observations actually use the selected policy.
- Primary descriptive projection
  `projected_net_deployment(H20)=20*s-K_deployment`; also report
  `projected_net_study(H20)=20*s-K_study`. The latter treats the diagnostic
  experiment's extra measurements as an upfront investment for a separate
  hypothetical future horizon; do not double-count held-out executions as
  realized future deployment savings.
  H100/H500 are separately labeled sensitivity projections for both costs.
  Decision horizon remains20;
  a secondary positive projection must never relabel a rejected action accepted.
- For s>0, first strictly profitable integer horizon is `floor(K/s)+1`, computed
  separately for K_deployment and K_study.
  For s<=0, no finite projected break-even. This assumes unchanged future
  context/policy; it is not observed recovery.

Use the external full wall cost for economic reporting even if a production
promotion becomes negative after admission/outer costs. Do not silently veto,
retune or redefine the production decision. Never sum correlated horizon results.
Fixed recurrence projections are hypothetical: this run does not execute20/100/
500future queries, establish a live arrival rate, or prove the600-second policy
lifetime covers a projected horizon. In particular H100/H500 can exceed TTL
under the assumed60/min rate and must be marked outside that fixed-policy
lifetime model; no refresh/search cost is invented as zero.

For stable unpromoted queries, projected controller/native delta is
`-K_deployment=-K_study`.
If every query is fully evaluable, summarize equal-weight per-SQL projections;
otherwise use clearly named **coverage-qualified subsets** and do not claim
whole-JOB net benefit. Summarize the33JOB template families descriptively
(e.g.1a–1d together);113queries are not113independent workload families.

## Timeout, integrity and cap rules

- Retain26c and every other query. A native admission timeout produces a
  censored/unevaluable query, retains paid cost and prevents search for that
  query. Stop its remaining admission probes, mark those not attempted due to
  timeout, then continue to the next query. Do not substitute30seconds as its
  completed native runtime.
- A whole-shadow-validation asynchronous timeout or caught SQL statement timeout
  returned by the unchanged validator is an expected failed validation, retained
  and paid for, **not** a45-second client-watchdog failure. Let the controller
  finish its predeclared repeats/selected candidates, preserving its existing
  rejection behavior; do not expand the selected set or retry additional rounds.
  Log `FAILED_TIMEOUT`/`FAILED_ERROR`, elapsed time and any completed partial-arm
  observations. Missing fields remain missing, never zero-cost correct samples.
  Nonmutating experiment wrappers may checkpoint successfully returned
  `_run_query` calls, but must delegate arguments/returns unchanged and cannot
  extend the validation deadline or synthesize results.
- A held-out **server statement timeout** ends evaluation for that query:
  retain any incomplete pair/all paidE, do not run its remaining pairs, keep
  the production promotion decision as recorded, mark primary savings and both
  net projections **unevaluable**, and continue to the next query. A timeout is
  neither zero saving nor positive/negative measured benefit. Actual returned
  correctness mismatches instead stop the entire collection as below.
- A primary/shadow native reference mismatch, unstable native results or any
  successful candidate/policy row/hash mismatch stops collection immediately.
  Never normalize hashes, alter SQL, or weaken checks to continue.
- Native primary samples must match each other; every successful shadow native
  result and held-out result must match that exact primary reference. Count
  parity alone or shadow self-parity is insufficient.
- Give an opportunity worker a1,800-second watchdog including setup/search/
  held-out pairs, shortened to remaining collection time. Its live sidecar
  checkpoints allow the parent to retain the last atomic evidence if killed.
- The external45-second client deadline applies to each primary admission or
  held-out execution, not a shadow validation or entire search. Parent watchdog
  monitors checkpointed primary-arm boundaries and terminates the worker if that
  limit is exceeded; it must not rely solely on cooperative cancellation.
  Query client deadline/connection failure/worker crash stops the block. A
  server/validator timeout instead has the query/arm handling above.
- At the7,200-second cap terminate active work, checkpoint incomplete status,
  and mark remaining queries `not_attempted_budget` or
  `search_not_attempted_budget`. Never label incomplete opportunities accepted
  or assign them zero cost/zero loss. Do not automatically extend or rerun.
- SQL statements retain the30-second bound even on parent termination. After
  killing a worker, confirm its tagged backend has stopped before any other
  work; cleanup time is recorded separately and can extend beyond the hard
  collection cap. If backend quiescence cannot be established, stop and report.
- No concurrent tests, app browsing, adaptation, seeding, graph refresh or
  benchmark jobs while collecting. Record incidental autovacuum/resource
  interference if seen; do not disable maintenance mid-run.

All113queries stay in the report; **completion within two hours is not promised**.
The cap is an honest stop condition, not permission to skip expensive queries,
increase timeouts, lower repetitions or shrink the search after seeing results.

## Evidence and deliverables

New experiment-only harness/analyzer and offline tests; no production changes.
Before launch freeze protocol JSON and source/SQL/settings hashes, candidate
catalogue/order, dataset manifest hash, seed, watchdogs and sample boundaries.
Source identities include working-tree hashes, not HEAD alone.

Durable records: per-arm raw times, exact hashes/counts, estimated/actual plans
where supplied, paired order/sample IDs, emitted candidate commands, every
decision/timeout, partial costs, policy identity/expiry/rollback, setup exclusions
and total elapsed. Manifest and checkpoints contain no connection secrets.

Final report separates: coverage; censored/failed queries; candidate correctness;
controller decisions; held-out gross savings; complete paid overhead; projected
net/break-even; missing evidence. No inferential confidence intervals from one
process block and three held-out pairs; no realized-profitability, publication
novelty, resource/energy savings or production-readiness claims.

## Choices made for approval

Use the production first-round search (not Plan D), H20decision horizon,
three admission samples, three fresh verification pairs, seeded query order,
one block and hardtwo-hour collection limit. Gate on mean query/fetch time;
report both deployment and whole-study acquisition costs. Preserve the
whole-validation30-second limit; ordinary validator timeouts reject through the
frozen controller, while held-out statement timeouts leave that query's primary
economics unevaluable and collection continues. All are proposed choices; approving
the bounded option alone did not silently approve a different search algorithm.
After design approval, write the implementation plan and implement/test/review
the harness. Freeze final hashes before a separately explicit launch approval.

## Builder-check disposition

A fresh read-only review identified four questions: whole-validation versus
per-arm timeout handling; gate latency boundary; accounting for held-out work;
and held-out timeouts. Source inspection confirmed the whole-validation timeout.
The explicit rules above resolve all four as proposed design choices for user
approval. No implementation, benchmark execution or source-code modification
was performed during this design step.
