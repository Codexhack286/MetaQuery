# AdaptiveDB: Risk-Aware Autonomous Optimization of PostgreSQL Workloads

> Original course proposal, retained for intent/schema context. Proposed ML,
> hypotheses and timelines below are not completed results. Current status:
> [research context](research_context.md), [experiments](experiments.md),
> [architecture](architecture.md). In particular, no learned gate was fitted;
> broad end-to-end superiority over native PostgreSQL is unproven.

### An Integrated Relational Database Application and Autonomous Optimization Framework

**Application:** AdaptiveShop — a relational e-commerce and order-management system
**Database:** PostgreSQL
**Optimization Layer:** AdaptiveDB

---

## 1. Abstract

Modern relational database systems select execution plans automatically, but the optimizer's cost model relies on statistics and assumptions that do not always match real execution behavior — particularly under skewed data, correlated attributes, or cardinality misestimation. This project proposes **AdaptiveDB**, an external, asynchronous meta-optimization layer for PostgreSQL that treats optimization itself as a resource-allocation decision: rather than replacing PostgreSQL's optimizer, it decides *when* optimization effort is worth spending, searches a bounded set of alternative configurations, validates candidates safely on a shadow database, and promotes only those with measured — not merely estimated — benefit.

To ground this research in a realistic workload and to satisfy core DBMS learning objectives, the project also proposes **AdaptiveShop**, a normalized e-commerce application backed by PostgreSQL. AdaptiveShop provides the relational schema, transactional operations, and analytical queries that give AdaptiveDB something real to observe and optimize.

The project therefore has two complementary layers: a conventional relational database application demonstrating standard DBMS concepts, and a research layer investigating whether a risk-aware external controller can find optimization opportunities that PostgreSQL's own cost model misses, without introducing correctness risk or spending more on validation than the optimization is worth.

---

## 2. Motivation and Problem Statement

Query optimizers make decisions based on estimated, not measured, cost. Estimation error arises from:

- inaccurate cardinality estimates,
- skewed or correlated data distributions,
- changing workload characteristics and frequencies,
- gaps between estimated and actual execution cost,
- variation in hardware and system load.

An autonomous system that tries to correct these errors by exhaustively testing alternatives would itself be expensive and risky — it could consume more resources than it saves, or promote a regression. Conversely, a system that trusts planner estimates unconditionally will miss real opportunities the planner scores incorrectly.

The problem this project addresses:

> **How can a PostgreSQL-backed system autonomously identify worthwhile optimization opportunities, safely explore a bounded set of alternatives, validate their correctness, and promote only genuinely beneficial configurations — while accounting for the cost of optimization itself and for workload drift?**

---

## 3. Research Question and Hypotheses

**Primary question:** Can a risk-aware external meta-optimizer improve PostgreSQL workload performance by selectively exploring execution alternatives that planner cost estimates may undervalue, while keeping optimization cost and correctness risk bounded?

**Hypotheses to be tested:**

| ID | Hypothesis |
|---|---|
| H1 | High-frequency, expensive queries offer more optimization value than low-frequency ones, making frequency/latency a reasonable gating signal. |
| H2 | Cheap planner-cost prefiltering can substantially reduce unnecessary shadow-validation overhead. |
| H3 | Some data distributions produce beneficial plan alternatives that PostgreSQL's own cost model does not prefer (a "planner-cost false negative"). |
| H4 | Shadow execution with result-hash equivalence checking can catch correctness regressions before promotion. |
| H5 | Optimization overhead can be amortized profitably when a validated improvement applies to a sufficiently recurring workload. |

---

## 4. Proposed System

```text
┌─────────────────────────────────────────┐
│              AdaptiveShop                │
│   Customers | Products | Orders | Analytics │
└──────────────────┬────────────────────────┘
                   ▼
┌─────────────────────────────────────────┐
│               PostgreSQL                 │
│  Relational Schema + Transactions + SQL  │
└──────────────────┬────────────────────────┘
                   │ Telemetry
                   ▼
┌─────────────────────────────────────────┐
│               AdaptiveDB                 │
│ Observe → Gate → Search → Shadow Validate │
│ → Measure → Promote → Monitor → Rollback  │
└─────────────────────────────────────────┘
```

PostgreSQL remains authoritative for all normal query execution. AdaptiveDB operates externally and asynchronously; it never sits on the query's critical path.

---

## 5. AdaptiveShop: Application and Schema

AdaptiveShop is a normalized e-commerce and order-management application whose purpose is to provide realistic, varied relational workloads (transactional and analytical) rather than to compete with production e-commerce systems.

**Core entities:** Customer, Address, Product, Category, Supplier, Warehouse, Inventory, Order, OrderItem, Payment, Review.

**Representative schema notes:**

- `Order.shipping_address_id` is a foreign key into `Address` (not a free-text field), keeping the schema in Third Normal Form.
- `Order.total_amount` is a derived value, computable from `OrderItem`; it is deliberately denormalized and maintained via trigger or application logic as a documented read-performance tradeoff, not an oversight.
- `OrderItem` has a composite primary key `(order_id, product_id)`; `Inventory` similarly keys on `(warehouse_id, product_id)`.
- Constraints planned: `UNIQUE` on `Customer.email`, `CHECK (rating BETWEEN 1 AND 5)` on `Review`, `CHECK (quantity > 0)` on `OrderItem`, `CHECK (stock_quantity >= 0)` on `Inventory`.
- Data types span `INTEGER`, `NUMERIC`, `TEXT`/`VARCHAR`, `BOOLEAN`, `DATE`/`TIMESTAMP`, and `JSONB` (for product metadata), chosen for genuine application needs rather than as a checklist.

**Functional modules:** customer management, product/catalog management, order processing (with transactional order → order-items → inventory-update → payment as an atomic unit), inventory management, reviews, and an analytics module (revenue by category, top-selling products, customer spending, sales trends) — the analytics module is what generates the join- and aggregation-heavy queries AdaptiveDB has the most to work with.

---

## 6. AdaptiveDB: Optimization Pipeline

1. **Observe** — collect telemetry (query text, frequency, latency) from `pg_stat_statements` and system metrics.
2. **Opportunity gate** — admit a query pattern for optimization only if its latency, frequency, and expected recurring savings exceed a conservative threshold (`native latency × repetitions × minimum benefit ratio`).
3. **Candidate generation** — produce a bounded set of alternative PostgreSQL planner settings (join method, scan method) for the gated query.
4. **Planner-cost prefilter** — use `EXPLAIN (FORMAT JSON)` to discard candidates that are both structurally identical to the native plan *and* not estimated cheaper, while retaining structurally divergent candidates even when their estimated cost is higher (since estimate errors are exactly what this project investigates).
5. **Shadow validation** — execute surviving candidates on an isolated shadow PostgreSQL instance using session-scoped settings (`SET LOCAL`), never on the production connection.
6. **Correctness check** — require matching row counts and matching SHA-256 result hashes before a candidate is eligible for promotion.
7. **Promotion decision** — promote only if measured runtime improves, correctness holds, and net benefit (savings minus validation cost) is positive.
8. **Monitoring and rollback** — continue observing promoted configurations and roll back on repeated regression.

---

## 7. Experimental Plan

Three arms will be compared under repeated trials (not single measurements): **native PostgreSQL**, a **fixed static policy** (applied without adaptive gating), and **AdaptiveDB**.

**Workloads:**
- *Application workloads* generated directly from AdaptiveShop (customer, product, order, inventory, and analytics queries).
- *Controlled synthetic workloads* that deliberately vary table cardinality, join cardinality, predicate selectivity, and data skew — necessary because realistic application data alone may not reliably expose specific optimizer failure modes (e.g., cardinality misestimation under correlated attributes, or join-strategy crossovers).

**Metrics:** query latency and variance; optimization overhead (candidate generation, planner evaluation, shadow validation); promotion/rejection rates and planner-cost false positive/negative rates; correctness-check failure rates; and net economic benefit (recurring savings minus validation cost, and break-even execution count).

---

## 8. Scope: Course Deliverable vs. Extended Research Direction

| In scope for course submission | Beyond course scope (future direction) |
|---|---|
| Working AdaptiveShop application: ER model, normalized schema, CRUD, transactions, analytical queries | Full validation of H1, H2, H4, H5 across many workload families |
| AdaptiveDB pipeline implemented end-to-end (observe → gate → candidate → shadow validate → promote → rollback) | Official TPC-H/JOB/TPC-DS-scale evaluation |
| At least one demonstrated, repeatable promotion case illustrating a planner-cost false negative (H3) | Workload-drift and failure-injection experiments |
| Baseline comparison against native PostgreSQL and a static policy on a small controlled workload | Machine-learned opportunity-ranking model (Section 9) |

Keeping this split explicit is intentional: the DBMS-fundamentals deliverable does not depend on the research hypotheses fully panning out, and the research direction is not artificially compressed to fit a single semester.

---

## 9. Future Direction: Learned Opportunity Ranking

Once enough optimization traces exist (query features, plan features, estimated vs. actual cardinalities, candidate configuration, validation cost, measured benefit, and promotion outcome), a lightweight model — logistic regression, random forest, or gradient-boosted trees — could learn to rank *whether a candidate is worth validating at all*, rather than trying to predict the fastest plan directly. This keeps machine learning subordinate to the risk-aware controller rather than replacing it, and is explicitly deferred until the heuristic baseline is trustworthy.

---

## 10. Technology Stack

PostgreSQL (primary + shadow instances), Python for the AdaptiveDB controller and AdaptiveShop backend, `pg_stat_statements` and `psutil` for telemetry, Docker Compose for environment reproducibility, Prometheus/Grafana for monitoring, and an experiment-tracking backend (e.g., MLflow) for recording trials.

---

## 11. Indicative Timeline (phase-based)

| Phase | Focus |
|---|---|
| 1 | ER model, normalized schema, AdaptiveShop CRUD and transactions |
| 2 | AdaptiveShop analytics module; telemetry collection wired into PostgreSQL |
| 3 | AdaptiveDB pipeline: gating, candidate generation, planner-cost prefilter |
| 4 | Shadow validation, correctness checking, promotion/rollback logic |
| 5 | Controlled workload experiments; baseline comparisons; metrics collection |
| 6 | Report writing, demonstration preparation |

---

## 12. Expected Outcomes

A functioning normalized e-commerce database with a working application layer; an external PostgreSQL optimization controller with safe shadow-based validation; at least one controlled experiment demonstrating a planner-cost false negative caught and safely promoted; a quantitative account of optimization overhead versus benefit; and a structured trace dataset positioned to support a future learned opportunity-ranking model.

---

## 13. Limitations (Anticipated)

The initial evaluation will be PostgreSQL-specific and will rely primarily on synthetic and application-generated workloads rather than official TPC-H/JOB/TPC-DS benchmarks. Hardware diversity, workload-drift robustness, and generalization to unseen query templates are acknowledged as open questions to be addressed as the research extends beyond the course timeline. The correctness mechanism is initially scoped to read-only queries.

---

## 14. Related Work

- Marcus et al., *Bao: Making Learned Query Optimization Practical*, VLDB 2021 — steers an existing optimizer via coarse-grained hints rather than replacing it.
- Van Aken et al., *Automatic Database Management System Tuning Through Large-scale Machine Learning*, SIGMOD 2017 (OtterTune) — maps workloads to prior tuning sessions to recommend configuration knobs.
- Pavlo et al., *Self-Driving Database Management Systems*, CIDR 2017 — architectural vision for autonomous DBMS control loops.
- Alipourfard et al., *CherryPick: Adaptively Unearthing the Best Cloud Configurations for Big Data Analytics*, NSDI 2017 — cost-aware Bayesian search under a search-budget constraint.
- Basu et al., *Regularized Cost-Model Oblivious Database Tuning with Reinforcement Learning* / related index-tuning safety literature ("DBA Bandits") — safety-guaranteed autonomous tuning via bandit formulations.

AdaptiveDB's distinguishing focus relative to this body of work is the explicit *decision of whether to search at all*, framed as a risk-aware, cost-accounted control problem rather than as plan selection or knob recommendation alone.

---

## 15. Conclusion

This project proposes a two-layer system: **AdaptiveShop**, a normalized relational application satisfying core DBMS design and implementation requirements, and **AdaptiveDB**, a risk-aware external meta-optimizer that investigates whether PostgreSQL workloads can be safely improved by selectively exploring alternatives the native planner cost model may undervalue — without exceeding the cost of the optimization effort itself.
