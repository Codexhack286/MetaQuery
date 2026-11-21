# Official JOB Preparation and Native Pilot Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Prepare the canonical IMDb/JOB dataset in isolated benchmark databases and measure bounded native feasibility without changing the frozen optimizer or existing data.

**Architecture:** Pin the published JOB schema, indexes and all 113 SQL files to an upstream revision; download the original May 2013 IMDb snapshot with provenance. Import into new databases on the existing primary/shadow PostgreSQL instances, then run a serial read-only native timing pilot. Candidate/full-cost evaluation is a separate approval gate informed by the pilot.

**Tech Stack:** Python, existing psycopg, PostgreSQL 17, Docker Desktop, Windows PowerShell.

**Spec:** User-approved conversation scope: official research benchmarks runnable on this machine; JOB first, separate benchmark databases, preserve existing data and frozen optimizer. This plan specifies preparation only, not Bao/Lero reproduction or a performance claim.

## Global Constraints

- No changes to `adaptivedb/`, `shop/`, existing experimental protocols, safety thresholds or the legacy `experiments/job_sweep.py`.
- Preserve dirty implementation work, original results, existing databases and volumes. Never use DROP DATABASE, shop seed or volume deletion.
- New database names: `metaquery_job_primary_v1` on primary and `metaquery_job_shadow_v1` on shadow. Refuse to import into an existing/nonempty destination; partial runs remain available for diagnosis.
- No new PostgreSQL servers or Docker resource changes. Existing Docker allocation is about 11.2 GiB, host RAM 23 GiB, CPU 8 cores/16 threads, host free disk about 368 GiB as observed before setup.
- Official source repository: https://github.com/gregrahn/join-order-benchmark ; original dataset link: http://event.cwi.nl/da/job/imdb.tgz .
- Prefer HTTPS with verified certificates. If only HTTP is usable and no independently authenticated checksum is available, stop and request approval for the disclosed integrity limitation. Never disable certificate validation.
- No dependency installation, data download or import until this plan is approved. No automatic commits/pushes.
- Native pilot is diagnostic only: no candidate settings, fitting, policy promotion, full-cost profitability inference or cherry-picked query selection.

## Review Focus

- Mistyped destination points at application data: name/instance allowlist and refusal of existing destinations must precede writes.
- Interrupted download/import: retain partial evidence, refuse silent overwrite or duplicate append.
- Archive traversal/links or SQL injection through asset names: restrict extraction to expected regular CSV files, quote identifiers and pin upstream assets.
- Expensive queries/timeouts: enforce server and client limits, record failures and checkpoint each query.
- Claimed official workload is incomplete: enforce exact 113-query inventory and 21-table inventory; exclude `sample_heavy_join`.

---

### Task 1: Provenance-pinned, safe JOB asset preparation

**Files:**
- Create: `benchmarks/job/official.py`
- Create: `tests/unit/test_job_official.py`
- Preserve: `benchmarks/job/setup.py`, `benchmarks/job/queries/sample.json`

**Interfaces:**
- `validate_database_name(name: str, role: str) -> None`: exact two-name allowlist.
- `validate_query_inventory(paths: list[Path]) -> None`: exact upstream JOB 113-file inventory, not arbitrary count alone.
- `prepare_assets(destination: Path, revision: str) -> dict`: pinned schema, FK-index SQL, 113 unmodified queries, dataset and manifest.
- CLI: `uv run python -m benchmarks.job.official assets --output data/job-official-v1 --revision <pinned-commit>`.

- [ ] Write offline tests for destination name rejection, incomplete/duplicate query inventory, synthetic placeholder exclusion, unsafe archive members and interrupted-file refusal.
- [ ] Run `uv run pytest tests/unit/test_job_official.py -q`; confirm the tests fail for missing implementation.
- [ ] Implement provenance-first preparation with stdlib HTTP/TLS, streaming SHA-256, `.partial` downloads and atomic finalization. Resolve/pin the upstream commit before downloading assets. Parse the approved schema into the expected 21 table names; never execute unpinned remote SQL.
- [ ] Record upstream URL/revision, each asset hash, archive hash/size, retrieval date, transport and license/readme references in `data/job-official-v1/manifest.json`. A locally calculated hash is provenance, not independent authentication.
- [ ] Validate CSV extraction inventory, path containment and regular-file types without retaining two full extracted copies. Fail on unexpected entries rather than silently importing them.
- [ ] Run the offline tests and scoped Ruff; retain the original setup checker/legacy query file unchanged.

### Task 2: Isolated primary/shadow import with verification

**Files:**
- Extend: `benchmarks/job/official.py`
- Extend: `tests/unit/test_job_official.py`

**Interfaces:**
- `load_database(admin_dsn: str, database_name: str, assets: Path, role: str) -> dict`: create only a new allowlisted database, import verified assets, index/analyze, return evidence.
- CLI subcommand: `load --role primary|shadow --assets data/job-official-v1`. Connection credentials come from existing environment/configuration, never persisted in manifests.

- [ ] Write mocked unit tests proving existing/unapproved destinations fail before schema writes, primary/shadow routing is explicit, import interruption cannot append on rerun, and connection secrets are redacted.
- [ ] Run tests and confirm new cases fail.
- [ ] Implement create-if-absent with identifier quoting, verified schema, streaming COPY using the dataset's documented CSV escaping/null conventions, then pinned FK indexes and ANALYZE. Validate conventions against small real CSV samples before the full load; do not rewrite malformed records silently.
- [ ] Check host/Docker disk headroom before loading. Use a conservative 100 GiB free-host-space floor and inspect Docker backing filesystem capacity; if either is insufficient, stop. This is a safety reserve, not an exact expected footprint.
- [ ] Run unit tests/Ruff. Record existing database identities/sizes before writes; do not run tests that reseed fixtures.
- [ ] Prepare assets and load the two destinations serially. Checkpoint phases under `experiments/results/job-official/preparation-2026-11-21/`; preserve partial databases on errors.
- [ ] Verify exact counts for all 21 tables match across the two imports, indexes are valid, and query assets total exactly 113. Record import times, database sizes, PostgreSQL version/configuration, CSV hashes and source hashes. These are fixture checks, not optimizer results.

### Task 3: Bounded native feasibility pilot

**Files:**
- Create: `experiments/job_native_pilot.py`
- Create: `tests/unit/test_job_native_pilot.py`
- Update: `docs/experiments.md` with setup status and diagnostic results only

**Interfaces:**
- `run_native_pilot(dsn: str, assets: Path, output: Path) -> dict`.
- CLI: `uv run python -m experiments.job_native_pilot --role primary --assets data/job-official-v1 --output experiments/results/job-official/native-pilot-2026-11-21`.

- [ ] Write mocked tests for database guard, no GUC hint application, read-only transactions, statement/client deadline, query timeout retention, existing-output refusal, per-query atomic checkpoint and exact query inventory.
- [ ] Run tests and confirm new cases fail.
- [ ] Implement a serial native-only pass over all 113 queries in natural filename order, one observation per query, 30-second server statement timeout, 45-second client deadline and a 30-minute block deadline. These are declared diagnostic limits, not inherited acceptance thresholds.
- [ ] Collect separate estimated EXPLAIN time and query/fetch time, result count/hash, structural plan hash, complete plan JSON, timeout/error and total wall time. On a statement timeout roll back, record it and continue; on connection loss/client deadline or block deadline preserve an incomplete checkpoint and stop. Never report timeouts as completed timings.
- [ ] Use read-only transactions and an autocommit connection between them; fetch every result for correctness evidence. No browser traffic, concurrent benchmarks, seeding, shop tests or background adaptation during the pilot. Record cache state as uncontrolled/warming rather than claiming cold-cache execution.
- [ ] Run unit tests and scoped Ruff; verify optimizer/source hashes are unchanged before executing the pilot.
- [ ] Execute the pilot only after verified imports. Report coverage, timeouts, elapsed time, storage and timing range; explicitly state that one pass cannot establish speedup or statistical significance.
- [ ] Present a separately frozen candidate/full-cost evaluation proposal for approval. Do not blindly repeat every query 500 times or run the legacy six-arm sweep; its timing/cost boundary is not full controller net benefit.

## Verification and handoff

- [ ] Run all new offline unit tests and `git diff --check`.
- [ ] Run existing Dockerless unit tests; do not run destructive shop tests.
- [ ] Review staged/unstaged scope; leave unrelated work intact.
- [ ] After code changes run `graphify update .`; disclose missing parser/semantic-refresh warnings rather than treating graph output as experimental evidence.
- [ ] Summarize asset provenance, exact query/table counts, isolated destinations and diagnostic completion status. Preserve every failed run and do not claim positive optimization results.

## Self-review

Scope covers preparation, isolation, provenance, verification and a bounded diagnostic pilot. It deliberately does not choose candidate winners or alter production architecture. Proposed operational defaults (database names, reserve and pilot limits) are assistant recommendations subject to plan approval. Existing dirty code means the source identity must include working-tree hashes, not HEAD alone.
