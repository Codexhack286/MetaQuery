# Budgeted Single-Challenger Experiment Implementation Plan

**Goal:** Implement a separate, testable research prototype that spends a
bounded amount selecting and validating one structurally distinct plan, and
measure its complete cost against native without changing existing protocols.

**Architecture:** A separate `experiments/challenger` module uses trusted
literal fixtures, read-only PostgreSQL transactions, existing `HintSet` and
`PairSample` contracts, and a conservative abstain-by-default policy. It does
not register a production policy. A separate runner must retain failed and
timed-out operations and count admission, planning, validation and execution
wall times.

**Stack:** Python, psycopg, PostgreSQL, pytest.

## Constraints and review focus

- Preserve uncommitted frontend work, existing experiment code, fixtures, data,
  and production controller; no seeding, schema reset or overwriting results.
- Use existing query fixtures only with explicit read-only transactions and
  statement deadlines; identify and expose failures rather than hiding them.
- Admission cost and every attempted plan/validation operation count against the
  projected net; the boundary is total client elapsed wall time.
- Enforce an actual client deadline, not merely a loop check or SQL timeout;
  never promote after budget exhaustion, mismatched results, or incomplete pairs.
- Rank structurally distinct plans deterministically; select at most one
  challenger. Estimate-based ranking is a heuristic, not a runtime prediction.
- Cache/reuse is only in the experimental workload scope and exact SQL; no
  claim of production TTL/rollback without implementing and testing it.
- Fixed seeds, independent blocks, query order, fixture/config/source identities,
  primary/shadow agreement and a native baseline are necessary for a benchmark
  claim. A pilot is not evidence of generalization.

## Tasks

1. **Policy and contracts:** Test and implement deterministic plan selection,
   budget derivation and strict multi-pair correctness/profitability decisions,
   including malformed/timed-out/non-finite inputs and charged admission.
2. **Safe PostgreSQL adapter:** Test and implement read-only, deadline-aware
   planning and paired execution; preserve settings across savepoint rollback
   and include all attempted work. Keep trusted literal SQL separate from
   arbitrary user input.
3. **Evaluation runner:** Test and implement a new-output-only native/v2
   comparison using the selective/broad fixtures and fresh primary executions,
   preserving ordered samples and charging all work, failures, deadlines,
   fixture identities and configuration. Do not reuse search observations for
   evaluation.
4. **Verification and evidence:** Run non-destructive tests, scoped lint, and
   update the graph. Before a real benchmark confirm isolation, fixture identity,
   idle database and available resources; never invoke a seeder. Report
   explicitly if these gates or a fair baseline cannot be met.
