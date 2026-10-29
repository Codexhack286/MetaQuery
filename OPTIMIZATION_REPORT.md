# MetaQuery: Candidate Library Expansion & Demo Exploration Notes

**Branch:** `feature/expand-hint-candidates`  
**Date:** October 2026  
**Module:** AdaptiveDB Candidate Search (`adaptivedb/candidate_search`) & AdaptiveShop Lab (`shop/routers/optimize.py`)  
**Status:** Exploratory / Pre-experimentation Candidate Library Extension  

---

## Executive Summary

This note documents the expansion of MetaQuery's PostgreSQL planner candidate space from a restricted join-hint set to a **24-entry candidate catalogue** (23 hint configurations + 1 native baseline) spanning 8 PostgreSQL planner dimensions: join strategy, scan access paths, aggregation methods, memory limits, parallel worker scaling, hardware I/O cost calibration, and compound OLAP/OLTP templates.

These changes provide the prerequisite candidate library needed for subsequent research sweeps (Exp 2) and substantially improve the interactive demonstration lab in AdaptiveShop. In exploratory single-run trials on the demo page, the system revealed a promising candidate family for multi-family promotion: **`scan_common` + `parallel:workers-4` exhibiting a −34.5% gross latency reduction**, which is targeted for rigorous multi-trial validation in the research harness.

> [!NOTE]
> **Scope & Status:**  
> These commits extend the **candidate generation library** and **demonstration interface**. They do not modify the deep-loop orchestrator's candidate-ranking model (`CostBenefitEstimator._predict`), nor do they constitute formal multi-trial empirical research findings.

---

## 1. Initial State & Problem Context

### Background
The original `/optimize` demonstration route in AdaptiveShop evaluated only 4 join-only candidates (`default`, `hash-only`, `merge-only`, `nested-only`), while `HintSearcher` in `adaptivedb` contained an 8-template join/memory/cost list. 

Under this constrained space:
* Across almost all queries, PostgreSQL's native cost-based query optimizer already selects the optimal join algorithm, resulting in candidate rejections.
* The only query that exhibited a `PROMOTE` verdict was `join_selective`, where an edge-case 1% filter selectivity caused native PostgreSQL's cost estimator to favor a nested-loop join over a hash join.
* Other major PostgreSQL execution bottlenecks—such as single-threaded sequential scans on large tables, memory spills to disk during aggregations, and legacy HDD random page cost assumptions (`random_page_cost = 4.0`) on modern SSD storage—were completely absent from the candidate search space.

---

## 2. Technical Implementation

### A. Extended Planner Knob Data Model (`adaptivedb/candidate_search/models.py`)
Extended `HintSet` to support 9 core PostgreSQL GUC parameters with clean transaction-local serialization:
* **Parallel Execution:** `max_parallel_workers_per_gather`, `parallel_tuple_cost`, `parallel_setup_cost`
* **Memory Management:** `work_mem_kb` (e.g. 64MB, 256MB, 512MB)
* **Storage Cost Model:** `random_page_cost`, `seq_page_cost`
* **CPU Cost Calibration:** `cpu_tuple_cost`, `cpu_index_tuple_cost`
* **Buffer Cache Hints:** `effective_cache_size_kb`
* **Access Paths:** `enable_indexonlyscan`, `enable_bitmapscan`, `enable_seqscan`, `enable_indexscan`
* **Partitioning & Materialization:** `enable_material`, `enable_partitionwise_join`, `enable_partitionwise_aggregate` *(GUC name validated against PostgreSQL 17)*

### B. Single Canonical Candidate Catalogue (`adaptivedb/candidate_search/catalogue.py`)
To prevent catalogue drift between the research searcher and the web application:
* Created a shared module `adaptivedb.candidate_search.catalogue` defining `CANDIDATE_TEMPLATES`, `HINT_SETS`, and `CANDIDATE_GROUPS`.
* Replaced duplicate dictionary definitions in `HintSearcher` and `shop/routers/optimize.py` with direct imports from the shared catalogue.
* Added automated unit tests (`test_shared_catalogue_consistency`) ensuring both components remain strictly synchronized.

### C. Robustness & Integrity Improvements in Demo Route (`shop/routers/optimize.py`)
* **Fail-Fast Baseline:** The `baseline:native` candidate is evaluated first. If shadow execution fails (e.g., missing fixture table or connection timeout), execution aborts immediately rather than executing 23 doomed candidates.
* **Non-Positional Baseline Resolution:** Baseline candidate lookup uses explicit key matching (`e["name"] == "baseline:native"`), eliminating fragility from list ordering.
* **Plan-Hash Deduplication:** Uses structural plan signature hashing (`EXPLAIN (FORMAT JSON)` node structure) in `ShadowExecutor` to determine `is_same_plan`. Candidates that generate identical plan trees to native PostgreSQL are flagged as `(identical plan)` and excluded from promotion to avoid mistaking run-to-run timing jitter for algorithmic improvement.
* **Consistent Percentage Metrics:** Unified latency delta formulas across Python and Jinja templates (`delta_pct = (native - cand) / native * 100`), removing the `max(native, 1)` artificial floor that distorted sub-millisecond queries.

---

## 3. Preliminary Demo Observations & Caveats

### Exploratory Single-Run Observations

The following single-run exploratory measurements were observed during interactive testing on the demonstration sandbox:

| Query Workload | Target Dimension | Best Performing Candidate | Gross Latency Change | Caveats & Plan Analysis |
| :--- | :--- | :--- | :--- | :--- |
| **`scan_common`** (40% table scan) | Parallel Gathering | **`parallel:workers-4`** | **−34.5%** | **Strong research candidate.** Generates a distinct `Gather` parallel scan plan. |
| **`scan_rare`** (0.1% lookup) | Cost Calibration | `cost:ssd-random-page` | −10.3% | High measurement noise. Query runs in ~0.08 ms; variance is on the order of the signal. |
| **`revenue_by_category`** (Shop Analytics) | CPU Calibration | `cost:low-cpu-tuple` | −3.4% | Marginal improvement; requires multi-trial testing to confirm statistical significance. |
| **`join_selective`** (Selective crossover) | Index Scan Paths | `scan:index-only-scan` | −61.8% | High gain; plan hashes collapse to a smaller set of distinct execution plans. |

### Critical Measurement Caveats
1. **Plan-Hash Collapse:** Multiple hint candidates frequently generate the *exact same plan tree* as native PostgreSQL (e.g., `cost:hdd-random-page` sets `random_page_cost=4.0`, which is already the PostgreSQL default). Marking identical plans as "wins" is a known trap; the updated route now detects and filters identical plans.
2. **Sub-Millisecond Jitter:** On very fast queries (< 0.2 ms like `scan_rare`), operating system scheduling, CPU frequency scaling, and background noise dwarf planner differences.
3. **Selection Bias (Best of 23):** Drawing 23 single-shot candidate executions against a single native baseline introduces substantial best-of-N selection bias.
4. **Validation Overhead vs. Query Runtime:** Shadow execution takes 5–30 ms per candidate. For sub-millisecond queries, validation cost is orders of magnitude larger than query execution time, underscoring the necessity of AdaptiveDB's net-benefit gating.
5. **Shared Host Contention:** In local testing, primary and shadow databases share the host machine's physical CPU cores, RAM, and disk I/O.

---

## 4. Next Steps for Research Validation

1. **Exp 2 Research Harness Validation:** Run multi-trial experiments (5 trials across multiple seeds) using `experiments/run_experiment.py` specifically for `scan_common` with `parallel:workers-4` to establish statistically sound net-benefit evidence.
2. **Orchestrator Ranking Model:** In Phase 2, wire candidate feature extraction into `CostBenefitEstimator._predict` so the deep loop can dynamically rank and select candidates from the 24-entry space based on learned workload patterns.
3. **Candidate Pruning:** Use plan cost estimation to prune non-divergent or higher-cost plans before invoking full shadow execution.
