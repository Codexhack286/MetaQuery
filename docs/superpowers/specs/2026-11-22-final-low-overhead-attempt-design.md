# Final low-overhead adaptation attempt

## Purpose and limits

Make one final bounded attempt to obtain a cost-complete win over native
PostgreSQL. This is a **new exploratory experiment**, not a modification or
rerun of the previous frozen JOB or H20 crossover protocols. The existing
fixtures were used during development; even a positive result on them is not
independent evidence of broad optimizer superiority.

## Protocol

- Use the existing crossover databases without reseeding or modifying data,
  schema, indexes, production controller, prior experiment sources or results.
- Study three fixed trusted SELECTs: the existing selective and broad joins,
  plus a new selective range variant restricted to `customer_id <= 50000`.
  The new variant uses the same data and is not a genuinely independent
  workload. The broad query remains a guard against regressions.
- Run **three blocks**, seeds 52–54. Each block processes all three query
  identities in a fixed seeded order. Each query has separately acquired,
  independent **H20 and H100 decision opportunities**. These are separate
  decisions, not H100 projections of an H20 rejection.
- Use the existing three join-strategy candidates, rank distinct plans by
  estimated cost, and validate only the best one. Keep three balanced
  native/candidate shadow pairs, exact row counts and hashes, the existing
  conservative minimum observed saving and strict positive projected net
  decision. Both decision horizons must pay all admission, planning,
  validation, process startup, journaling, and cleanup costs.
- Set a **5,000 ms whole-opportunity watchdog**, including process startup;
  each SQL statement retains a 3,000 ms server timeout. No deadline, candidate
  selection, correctness rule or horizon will be changed after results.
- For each completed decision, perform fresh primary native and selected
  configuration executions: 20 balanced pairs for H20 and 100 balanced pairs
  for H100. An unpromoted decision executes native on both branches but still
  pays its optimization cost. Policy observations use the same transaction-
  local settings path as the selected candidate, not the production policy
  registry; this is an experimental replay, not production policy telemetry.
- Use **one supervised evaluation worker and persistent primary connection per
  query/horizon** rather than one process per sample. Native and policy arms
  share the same connection and have equal transaction boundaries. Charge all
  worker startup, connection, journal/checkpoint, and cleanup wall time to
  the method/study; never treat a prewarmed connection as free. The parent
  enforces an independently declared **120-second evaluation watchdog** per
  query/horizon; abort and retain partial events on timeout or cleanup failure.
  These watchdogs limit experiment execution; they are not PostgreSQL tuning.

## Accounting and interpretation

Use parent monotonic-clock boundaries and non-overlapping intervals to
calculate native execution cost, challenger execution cost and acquisition/
infrastructure expense. Record every attempted operation, failure and timeout.
The comparison is `native wall − challenger wall − acquisition expense`.
Report separately any shared setup or preflight exclusions, including the
fixture scans that warm caches, and experimental measurement/journaling
overhead. When overhead cannot be attributed exactly, report it as additional
study cost rather than claiming it is free.

A query/horizon is evaluable only if the opportunity completes without an
integrity/cleanup failure, all fresh samples complete, and every result agrees
with the preflight reference. Preserve censored and unattempted queries.
Never infer a measured policy gain from unpromoted native/native samples.
H20 and H100 results are not additive. No trained model, JOB-wide result,
realized production saving, or Bao/Lero reproduction is claimed.

The primary question is whether the **H100 selected policy**, after full
one-time and recurring costs, improves on native in the selective case without
an unacceptable broad-query loss. Show all blocks, all query outcomes and both
horizons; a single favorable observation is not sufficient. If there is no
robust, cost-complete improvement, stop optimization work and proceed to
polishing the proof of concept, as requested.

## Safety, evidence and verification

- Use new source files and a new output root; do not overwrite earlier evidence
  or stage untracked report artifacts. Freeze source/config/query hashes before
  collection and stop if they change.
- Preflight checks distinct endpoints, idle databases, fixture fingerprints,
  required valid indexes, optimizer settings and primary/shadow results.
  Fingerprints do not prove exact table equality. Verify uniquely tagged
  sessions are quiescent after workers terminate.
- An append-only fsynced journal records operation start/end and terminal
  results. Compare successful child output against durable evidence. On
  incomplete, malformed, mismatched or absent checkpoints, do not promote.
- TDD covers horizon-specific decisions, balanced order, source freeze,
  full-cost accounting, mismatches, timeouts, partial journals, cleanup failure,
  and refusal to overwrite outputs. Run non-destructive tests and a small
  end-to-end smoke before the bounded collection.
- Do not run destructive shop tests or seed scripts. Do not claim a successful
  benchmark until saved journals, coverage, correctness and cost reconciliation
  have been checked. Results remain gitignored local evidence.
