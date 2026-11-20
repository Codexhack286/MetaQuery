# AdaptiveDB Architecture

> Pre-consolidation source snapshot, preserved 2026-11-20. See
> [current architecture](../../architecture.md). ML/session-setting descriptions
> below include historical design intent, not current implementation claims.

## Overview

AdaptiveDB operates as a **slow-path control loop** alongside a standard DBMS.
The native optimizer handles every query; AdaptiveDB only intervenes when it is confident that a change will produce measurable *net* benefit.

## Three-Tier Control Loop

| Tier | Interval | Responsibility |
|---|---|---|
| Fast path | Every query | Native DBMS optimizer + cached policy hints |
| Warm loop | 10s (configurable) | Telemetry collection, drift detection |
| Deep loop | 60s (configurable) | Opportunity gating, candidate search, shadow validation, promote/reject |

## Component Map

```
adaptivedb/
├── telemetry/
│   ├── collector.py         ← pg_stat_statements + psutil
│   └── prometheus_exporter  ← Metrics → Prometheus
├── detector/
│   ├── workload_classifier  ← Heuristic regime classification
│   └── drift_detector       ← Sliding window z-score + regime change
├── opportunity/
│   ├── gate.py              ← Rule-based / ML gate (THE CORE NOVELTY)
│   └── net_benefit_estimator← P(gain) × savings − cost − risk
├── cost_model/
│   ├── estimator.py         ← XGBoost relative benefit model (Phase 2)
│   └── feature_extractor    ← EXPLAIN JSON → feature vector
├── candidate_search/
│   ├── hint_searcher        ← PostgreSQL hint enumeration (Phase 1)
│   └── config_searcher      ← Parallelism / work_mem search (Phase 2)
├── validator/
│   ├── shadow_executor      ← Runs candidate on shadow DB
│   └── correctness_checker  ← Row count / result equivalence check
├── controller/
│   ├── promotion_controller ← Active policy management
│   └── rollback_manager     ← Regression detection + automatic rollback
└── knowledge_base/
    └── store.py             ← SQLite policy/condition store
```

## Data Flow

```
Warm loop (every 10s):
  TelemetryCollector.collect()
    → WorkloadClassifier.classify()
    → DriftDetector.update()
    → If drift: KnowledgeBaseStore.mark_stale()

Deep loop (every 60s):
  TelemetryCollector.collect()
    → OpportunityGate.evaluate()           ← "Is this worth optimizing?"
    → HintSearcher.search()                ← "What candidates exist?"
    → CostBenefitEstimator.estimate()      ← "How much do we expect to gain?"
    → If net_benefit > threshold:
        ShadowExecutor.validate()          ← "Does it actually work?"
        CorrectnessChecker.check()         ← "Is it still correct?"
        If speedup > threshold:
          PromotionController.promote()    ← "Apply the change"
          KnowledgeBaseStore.record()      ← "Remember this for next time"
        Else:
          reject
```

## Key Design Decisions

### 1. Fast path is never touched
The native DBMS optimizer runs on every query. AdaptiveDB only applies
pre-validated hint SET commands (via pg_hint_plan or session-level SET)
to well-understood patterns.

### 2. Rule-based gate first, ML gate second
Phase 1 uses a simple frequency+latency threshold to identify candidates.
This is the baseline policy in PRD §4.2. The ML gate is scaffolded in
`gate.py` but not activated until Phase 2.

### 3. Net benefit, not raw speedup
The promotion criterion is:
```
Expected Net Benefit = P(improvement) × savings − optimization_cost − risk_penalty
```
This prevents spending 100ms of optimization to save 10ms of query time.

### 4. Shadow validation before any promotion
Every candidate runs on the shadow PostgreSQL container before touching
the primary. Correctness (exact fetched row counts and matching nonempty hashes) is checked before
speed is evaluated.

### 5. Automatic rollback
The attributed execution path checks promoted policies for consecutive latency
regressions. Aggregate telemetry is not used to infer policy regressions. See
[controller implementation](controller_implementation.md) for calibration,
expiry, opt-in shop integration, replay, and current verification limits.
