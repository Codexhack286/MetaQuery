# AdaptiveDB: Risk-Aware Autonomous Optimization of PostgreSQL Workloads

## An Integrated Relational Database Application and Autonomous Database Optimization Framework

**Application:** AdaptiveShop — a relational e-commerce and order-management system  
**Database:** PostgreSQL  
**Optimization Layer:** AdaptiveDB

---

## 1. Abstract

Modern database systems are capable of automatically selecting query execution plans, but database performance remains highly dependent on workload characteristics, data distributions, query frequency, and changing system conditions. Traditional database optimization generally relies on the database optimizer's cost model and manual intervention when workloads become inefficient.

This project proposes **AdaptiveDB**, an external asynchronous meta-optimization framework for PostgreSQL that treats database optimization itself as a resource-allocation problem. Rather than replacing PostgreSQL's query optimizer, AdaptiveDB observes database workloads, identifies queries for which optimization effort is potentially worthwhile, generates a bounded set of alternative configurations, evaluates promising alternatives on a shadow PostgreSQL instance, verifies result correctness, measures actual performance, and promotes only candidates whose measured benefit justifies the cost and risk of experimentation.

To provide a realistic relational workload and demonstrate fundamental DBMS concepts, the project includes **AdaptiveShop**, an e-commerce and order-management application backed by a normalized PostgreSQL database. The application contains multiple related entities such as customers, products, categories, orders, order items, payments, inventory, warehouses, and reviews. It supports transactional operations as well as analytical queries involving selections, joins, aggregation, grouping, filtering, and sorting.

The combined system therefore provides two layers: the AdaptiveShop application demonstrates conventional DBMS concepts such as ER modeling, relational schema design, normalization, constraints, transactions, SQL queries, and multiple data types, while AdaptiveDB provides the research contribution through autonomous workload observation, optimization, shadow validation, promotion, and rollback.

The research evaluation focuses on whether AdaptiveDB can identify optimization opportunities that are missed by relying exclusively on PostgreSQL planner cost estimates, while ensuring correctness and accounting for optimization overhead. Initial experiments have already demonstrated a repeatable case where an alternative nested-loop execution strategy was substantially faster than PostgreSQL's native choice despite having a higher estimated planner cost.

---

## 2. Introduction

Database management systems are central to modern software applications. Applications such as e-commerce platforms, financial systems, healthcare systems, logistics platforms, and SaaS products continuously execute large numbers of database queries.

PostgreSQL provides a sophisticated query optimizer that automatically selects execution plans based on estimated costs. However, the optimizer operates using statistics and cost models that do not always perfectly represent actual execution behavior.

This can occur because of:

- inaccurate cardinality estimates;
- skewed data distributions;
- correlations between attributes;
- changing workload characteristics;
- varying query frequencies;
- differences between estimated and actual execution costs;
- hardware and resource conditions.

At the same time, continuously experimenting with every possible database configuration is itself expensive. An autonomous system that blindly explores every possible optimization could consume more resources than it saves.

AdaptiveDB therefore approaches the problem from a different perspective.

Instead of asking only:

> **"Which query plan is theoretically cheapest?"**

it asks:

> **"Is this workload important enough to justify optimization effort, which alternatives are worth investigating, and does the measured benefit justify the cost and risk of experimentation?"**

This makes AdaptiveDB a **meta-optimizer** rather than a replacement for the PostgreSQL optimizer.

---

## 3. Problem Statement

A database workload can contain thousands of query executions and many distinct query patterns. Only a subset of these queries may represent meaningful optimization opportunities.

A naive autonomous optimization system could:

1. Generate many candidate configurations.
2. Execute each candidate.
3. Consume substantial CPU, memory, and database resources.
4. Potentially introduce regressions.
5. Perform optimization even when the expected benefit is negligible.

Conversely, a system that relies entirely on PostgreSQL's planner estimates may reject alternatives that appear expensive according to the cost model but perform better in practice.

The project therefore addresses the following problem:

> **How can a PostgreSQL system autonomously identify worthwhile optimization opportunities, safely explore bounded alternatives, validate their correctness, and promote beneficial configurations while accounting for optimization overhead and workload changes?**

---

## 4. Research Question

The primary research question is:

> **Can a risk-aware external meta-optimizer improve PostgreSQL workloads by selectively exploring alternative execution strategies that may not appear favorable according to the native planner cost model, while keeping optimization cost and correctness risk bounded?**

Secondary research questions include:

1. Can workload frequency and latency be used to determine whether optimization effort is economically worthwhile?
2. Can planner-cost filtering reduce unnecessary candidate validation?
3. Can shadow execution safely evaluate alternative configurations without affecting the production workload?
4. How often do planner-cost estimates fail to identify practically beneficial alternatives?
5. Can measured recurring savings justify the cost of optimization and validation?
6. How does AdaptiveDB behave under workload drift and changing query characteristics?
7. Can historical optimization traces eventually support a learned opportunity-ranking model?

---

## 5. Objectives

### 5.1 Primary Objectives

- Build an external autonomous optimization layer for PostgreSQL.
- Continuously observe database workload telemetry.
- Detect expensive and recurring query patterns.
- Determine whether an optimization opportunity justifies experimentation.
- Generate a bounded set of alternative PostgreSQL configurations.
- Filter candidates using inexpensive planner information where appropriate.
- Execute promising candidates against a shadow PostgreSQL instance.
- Verify result correctness.
- Measure actual candidate performance.
- Calculate the net benefit after optimization cost.
- Promote beneficial candidates.
- Monitor promoted configurations for regressions.
- Roll back configurations when necessary.

### 5.2 DBMS Application Objectives

Develop **AdaptiveShop**, a relational e-commerce and order-management system that demonstrates:

- ER modeling;
- relational schema design;
- normalization;
- multiple related tables;
- primary and foreign keys;
- different SQL data types;
- CRUD operations;
- transactions;
- joins;
- aggregation;
- grouping;
- filtering;
- sorting;
- indexes;
- analytical queries;
- database constraints.

The application will also provide a realistic workload for AdaptiveDB experimentation.

---

## 6. Proposed System

The proposed system consists of three major layers.

```text
┌─────────────────────────────────────────────┐
│              AdaptiveShop                   │
│       E-Commerce Application                │
│                                             │
│ Customers | Products | Orders | Analytics   │
└──────────────────────┬──────────────────────┘
                       │
                       ▼
┌─────────────────────────────────────────────┐
│                PostgreSQL                   │
│                                             │
│ Relational Schema + Transactions + Queries  │
└──────────────────────┬──────────────────────┘
                       │
                       │ Telemetry
                       ▼
┌─────────────────────────────────────────────┐
│               AdaptiveDB                   │
│                                             │
│ Observe → Gate → Search → Validate          │
│ → Measure → Promote → Monitor → Rollback    │
└─────────────────────────────────────────────┘
```

PostgreSQL remains the authority for normal query execution.

AdaptiveDB operates externally and asynchronously rather than replacing PostgreSQL's query optimizer.

---

## 7. AdaptiveShop Application

AdaptiveShop is a small e-commerce and order-management application designed specifically to provide a realistic relational workload.

It is not intended to compete with commercial e-commerce platforms. Its purpose is to provide:

1. a meaningful DBMS application;
2. a normalized relational schema;
3. a variety of SQL workloads;
4. an interface for demonstrating database functionality;
5. an experimental workload for AdaptiveDB.

---

## 8. Proposed ER Model

The core entities are:

- Customer
- Address
- Product
- Category
- Supplier
- Warehouse
- Inventory
- Order
- OrderItem
- Payment
- Review

A simplified relationship structure is:

```text
                    ┌──────────────┐
                    │   CUSTOMER   │
                    └──────┬───────┘
                           │
                           │ 1:N
                           ▼
                    ┌──────────────┐
                    │    ORDER     │
                    └──────┬───────┘
                           │
                           │ 1:N
                           ▼
                    ┌──────────────┐
                    │ ORDER_ITEM   │
                    └──────┬───────┘
                           │
                           │ N:1
                           ▼
                    ┌──────────────┐
                    │   PRODUCT    │
                    └──────┬───────┘
                           │
             ┌─────────────┼──────────────┐
             │             │              │
             ▼             ▼              ▼
        CATEGORY       INVENTORY        REVIEW
                           │
                           ▼
                       WAREHOUSE

ORDER ─────────────── PAYMENT

CUSTOMER ──────────── ADDRESS

PRODUCT ───────────── SUPPLIER
```

The final ER diagram will explicitly represent:

- entities;
- attributes;
- primary keys;
- foreign keys;
- cardinality;
- relationship constraints.

---

## 9. Relational Schema

A representative schema may contain:

### Customer

```text
customer_id       PRIMARY KEY
name
email
date_of_birth
registration_ts
credit_limit
is_active
preferences
```

### Address

```text
address_id        PRIMARY KEY
customer_id       FOREIGN KEY
street
city
state
postal_code
address_type
```

### Product

```text
product_id        PRIMARY KEY
category_id       FOREIGN KEY
supplier_id       FOREIGN KEY
name
description
price
weight
available_from
is_active
metadata
```

### Category

```text
category_id       PRIMARY KEY
name
description
```

### Order

```text
order_id          PRIMARY KEY
customer_id       FOREIGN KEY
order_date
status
total_amount
shipping_address
```

### OrderItem

```text
order_id          FOREIGN KEY
product_id        FOREIGN KEY
quantity
unit_price
PRIMARY KEY(order_id, product_id)
```

### Payment

```text
payment_id        PRIMARY KEY
order_id          FOREIGN KEY
payment_method
amount
payment_status
payment_timestamp
```

### Warehouse

```text
warehouse_id      PRIMARY KEY
name
location
capacity
```

### Inventory

```text
warehouse_id      FOREIGN KEY
product_id        FOREIGN KEY
stock_quantity
reorder_level
last_updated
PRIMARY KEY(warehouse_id, product_id)
```

### Review

```text
review_id         PRIMARY KEY
customer_id       FOREIGN KEY
product_id        FOREIGN KEY
rating
review_text
created_at
```

This schema naturally provides multiple relationship types and multiple data types.

---

## 10. Data Types

The database will demonstrate a range of PostgreSQL data types, including:

| Category | Example |
|---|---|
| Integer | `INTEGER` |
| Large integer | `BIGINT` |
| Text | `TEXT` |
| Variable text | `VARCHAR` |
| Decimal | `NUMERIC` |
| Floating point | `REAL` / `DOUBLE PRECISION` |
| Boolean | `BOOLEAN` |
| Date | `DATE` |
| Timestamp | `TIMESTAMP` |
| Structured data | `JSONB` |

The use of different data types will be tied to realistic application requirements rather than artificial examples.

---

## 11. Normalization

The database will be designed around relational normalization principles.

The schema will aim to satisfy appropriate levels of normalization, particularly Third Normal Form where applicable.

For example, product categories will not be repeatedly stored as free text inside every product record.

Instead:

```text
Product
   │
   │ category_id
   ▼
Category
```

Similarly, order items will be separated from orders because a single order can contain multiple products.

This reduces redundancy and improves data integrity.

---

## 12. Application Functionality

The application will provide several functional modules.

### Customer Management

- create customer;
- update customer;
- view customer;
- view customer history;
- manage addresses.

### Product Management

- add product;
- update product;
- search products;
- filter products;
- manage categories;
- view inventory.

### Order Management

- create order;
- add order items;
- update order status;
- process payment;
- view order history.

### Inventory Management

- check stock;
- update stock;
- identify low-stock products;
- associate inventory with warehouses.

### Reviews

- add product reviews;
- retrieve reviews;
- calculate product ratings.

### Analytics

- revenue by category;
- top-selling products;
- customer spending;
- order statistics;
- inventory analysis;
- sales trends.

The analytics module is particularly important because it produces more complex database workloads for AdaptiveDB.

---

## 13. Example Queries

The application will produce several categories of SQL queries.

### Simple Selection

```sql
SELECT *
FROM product
WHERE category_id = ?;
```

### Customer Order History

```sql
SELECT o.order_id,
       o.order_date,
       o.total_amount
FROM customer c
JOIN orders o
    ON c.customer_id = o.customer_id
WHERE c.customer_id = ?;
```

### Product Sales

```sql
SELECT p.product_id,
       p.name,
       SUM(oi.quantity) AS units_sold
FROM product p
JOIN order_item oi
    ON p.product_id = oi.product_id
GROUP BY p.product_id, p.name;
```

### Customer Spending

```sql
SELECT c.customer_id,
       c.name,
       SUM(o.total_amount) AS total_spending
FROM customer c
JOIN orders o
    ON c.customer_id = o.customer_id
GROUP BY c.customer_id, c.name;
```

### Inventory Analysis

```sql
SELECT p.product_id,
       p.name,
       i.stock_quantity,
       w.location
FROM product p
JOIN inventory i
    ON p.product_id = i.product_id
JOIN warehouse w
    ON i.warehouse_id = w.warehouse_id
WHERE i.stock_quantity < ?;
```

These queries provide different combinations of selections, joins, grouping, aggregation, and filtering.

---

## 14. Transaction Processing

The application will demonstrate database transactions during order placement.

A simplified transaction is:

```text
BEGIN

        ↓

Create Order

        ↓

Create Order Items

        ↓

Update Inventory

        ↓

Create Payment

        ↓

COMMIT
```

If any operation fails:

```text
ROLLBACK
```

This demonstrates atomicity and helps ensure that order and inventory information remain consistent.

---

## 15. AdaptiveDB Architecture

AdaptiveDB operates independently of the normal application path.

The current control flow is:

```text
Observe
   ↓
Classify / Detect Drift
   ↓
Opportunity Gate
   ↓
Candidate Generation
   ↓
Cheap Candidate Filtering
   ↓
Shadow Validation
   ↓
Correctness Check
   ↓
Measured Benefit
   ↓
Promotion / Rejection
   ↓
Regression Monitoring
   ↓
Rollback if Necessary
```

---

## 16. Workload Observation

AdaptiveDB collects information from PostgreSQL telemetry, particularly:

- query frequency;
- execution time;
- query patterns;
- workload changes;
- PostgreSQL planner information.

System-level resource information can also be collected through host telemetry.

The objective is not to optimize every query.

Instead, AdaptiveDB identifies queries where optimization effort may have meaningful recurring value.

---

## 17. Opportunity Gate

The opportunity gate estimates whether optimization effort is worthwhile.

A simplified expected-savings model is:

```text
expected recurring savings
=
native latency
×
repetitions
×
minimum benefit ratio
```

If the expected benefit is too small, AdaptiveDB avoids expensive shadow experimentation.

This is an important distinction between AdaptiveDB and a system that blindly tests every query.

---

## 18. Candidate Generation

AdaptiveDB generates a bounded set of PostgreSQL configuration alternatives.

Current candidate families include planner-related settings such as:

- hash joins;
- nested loops;
- merge joins;
- sequential scans;
- index scans;
- memory-related configuration where applicable.

The goal is not to enumerate the entire PostgreSQL configuration space.

Instead, AdaptiveDB performs bounded exploration.

---

## 19. Planner-Cost Filtering

PostgreSQL's `EXPLAIN` output can provide an inexpensive estimate of candidate cost.

This information can be used to eliminate obviously unpromising candidates.

However, the project does **not** treat planner cost as ground truth.

This distinction is important because the current research experiments have demonstrated a case where:

```text
Native estimated cost
<
Candidate estimated cost
```

while:

```text
Native runtime
>
Candidate runtime
```

Therefore, candidates capable of producing meaningful plan alternatives can still be retained for empirical validation.

---

## 20. Shadow Validation

Candidate configurations are tested against a separate PostgreSQL shadow database.

The basic structure is:

```text
Primary PostgreSQL
       │
       │ workload observation
       ▼
   AdaptiveDB
       │
       │ candidate
       ▼
Shadow PostgreSQL
```

This prevents experimental candidate configurations from immediately affecting the main application workload.

Candidate settings are applied transaction-locally during experimentation to prevent state contamination between candidate evaluations.

---

## 21. Correctness Validation

Performance alone is insufficient.

A candidate must produce the same logical result as the native execution.

AdaptiveDB therefore verifies:

```text
row-count equality
+
result hash equality
```

A SHA-256 result hash is used to detect cases where two queries return the same number of rows but different contents.

Candidates that fail correctness validation are rejected.

---

## 22. Performance Validation

Candidates that pass correctness validation are measured using actual execution.

AdaptiveDB distinguishes between:

1. planner-estimated improvement;
2. measured runtime improvement;
3. optimization/validation cost;
4. recurring workload benefit.

A candidate is not considered successful merely because its planner estimate is lower.

---

## 23. Promotion Decision

The promotion decision considers:

```text
Correctness
     +
Measured improvement
     +
Optimization cost
     +
Expected recurring executions
     +
Safety criteria
```

A candidate should only be promoted when its expected recurring benefit justifies the cost of discovering and validating it.

For example:

```text
Validation cost = 300 ms

Native execution = 35 ms
Candidate        = 8 ms

Savings/execution ≈ 27 ms

Break-even executions ≈ 12
```

If the query is expected to execute substantially more than the break-even point, optimization becomes economically meaningful.

---

## 24. Regression Monitoring and Rollback

After promotion, AdaptiveDB continues monitoring the workload.

If the promoted configuration causes sustained degradation, the system can roll back the change.

This creates a lifecycle:

```text
Candidate
   ↓
Validate
   ↓
Promote
   ↓
Monitor
   ↓
Regression detected
   ↓
Rollback
```

This is an important component of the project's risk-aware design.

---

## 25. Research Hypothesis

The primary hypothesis is:

> **Selective, risk-aware exploration of PostgreSQL execution alternatives can identify practical optimization opportunities that may be missed by relying exclusively on planner cost estimates, while reducing unnecessary optimization overhead through workload gating and bounded search.**

Supporting hypotheses include:

### H1

High-frequency expensive queries provide greater potential optimization value than low-frequency queries.

### H2

Planner-cost filtering can substantially reduce unnecessary candidate validation.

### H3

Some workload/data-distribution conditions can produce beneficial plan alternatives that are not preferred by PostgreSQL's cost model.

### H4

Shadow validation and result-equivalence checking can reduce correctness risk during autonomous experimentation.

### H5

Optimization overhead can be amortized when a validated improvement applies to a sufficiently recurring workload.

---

## 26. Experimental Methodology

Experiments will compare three primary approaches:

### Native PostgreSQL

The application runs using PostgreSQL's normal optimizer without AdaptiveDB intervention.

### Static Policy

A fixed optimization policy is applied without AdaptiveDB's adaptive opportunity-gating process.

### AdaptiveDB

The workload passes through:

```text
Observation
→ Opportunity Gate
→ Candidate Search
→ Shadow Validation
→ Measurement
→ Promotion
```

Performance will be evaluated using repeated trials rather than single measurements.

---

## 27. Experimental Workloads

The project will use two complementary workload types.

### Application Workloads

Generated from AdaptiveShop:

- customer queries;
- product queries;
- order queries;
- inventory queries;
- analytics;
- join-heavy queries.

These demonstrate realistic application behavior.

### Controlled Research Workloads

Synthetic and parameterized workloads will deliberately vary:

- table cardinality;
- join cardinality;
- predicate selectivity;
- data skew;
- workload frequency;
- query repetitions.

These are necessary because realistic application data alone may not expose specific optimizer failure modes.

---

## 28. Plan-Alternative Experiments

Particular emphasis will be placed on workloads where different execution strategies become viable.

Examples include:

```text
Nested Loop
vs
Hash Join
```

and:

```text
Index Scan
vs
Sequential Scan
```

Potential future experiments include:

```text
Merge Join
Parallel execution
Memory-sensitive operations
Aggregation strategies
```

The objective is to determine when alternative strategies become beneficial and whether AdaptiveDB can identify them safely.

---

## 29. Current Preliminary Result

The current research implementation has already demonstrated a meaningful case of autonomous optimization.

In a selective join workload:

```text
Native execution
≈ 35 ms

Candidate nested-loop execution
≈ 8 ms
```

The candidate:

- produced a different execution plan;
- returned the same results;
- passed correctness validation;
- was promoted in all three repeated trials;
- remained within the existing promotion criteria.

Importantly, PostgreSQL's planner estimated the candidate as more expensive than the native plan.

This provides an initial example of a **planner-cost false negative**:

```text
Planner estimate:
Native < Candidate

Actual runtime:
Candidate < Native
```

The result is preliminary and must be tested across additional workloads, data distributions, scales, and environments before making general performance claims.

---

## 30. Evaluation Metrics

The project will measure:

### Performance

- query latency;
- throughput where applicable;
- relative speedup;
- execution-time variance.

### Optimization Cost

- candidate generation time;
- planner evaluation time;
- shadow validation time;
- total optimization overhead.

### Decision Quality

- promotion rate;
- rejection rate;
- unnecessary validation rate;
- planner-cost false positives;
- planner-cost false negatives.

### Safety

- result-hash mismatches;
- row-count mismatches;
- regression events;
- rollback events.

### Economic Value

- recurring savings;
- validation cost;
- break-even execution count;
- net optimization benefit.

---

## 31. Expected Outcomes

The project is expected to produce:

1. A fully functional relational e-commerce database.
2. An ER model and normalized relational schema.
3. A working application demonstrating fundamental DBMS concepts.
4. A workload generation and query execution framework.
5. An external PostgreSQL optimization controller.
6. Safe shadow-based candidate evaluation.
7. Correctness validation using result hashes.
8. Automated promotion and rollback mechanisms.
9. Controlled experimental workloads.
10. Quantitative evaluation of optimization overhead and benefit.
11. A dataset of optimization traces that can later support ML-based opportunity ranking.

---

## 32. Future Machine Learning Extension

Machine learning will intentionally be introduced only after sufficient trustworthy optimization traces have been collected.

Each candidate evaluation can produce a training example containing:

```text
Query features
Plan features
Estimated cardinalities
Actual cardinalities
Planner cost
Candidate configuration
Plan difference
Workload frequency
Latency
Resource utilization
Validation cost
Measured benefit
Promotion/rejection outcome
```

The future ML problem is therefore not simply:

> "Predict the fastest query plan."

Instead, it is:

> **"Predict whether spending optimization resources on a candidate is worthwhile."**

A lightweight model can eventually be compared against the current heuristic and planner-cost policies.

Potential models include:

- Logistic Regression;
- Random Forest;
- Gradient-boosted trees.

The ML component will remain subordinate to the broader risk-aware optimization controller.

---

## 33. Technology Stack

### Database

**PostgreSQL 17**

### Backend / Optimization Framework

**Python 3.12**

### Environment Management

**uv**

### Database Driver

**Psycopg**

### Testing

**pytest**

**pytest-asyncio**

### Experiment Tracking

**MLflow**

### Monitoring

**Prometheus**

**Grafana**

### Infrastructure

**Docker / Docker Compose**

### Application Layer

A lightweight web interface may be implemented using a Python web framework such as Flask or FastAPI, with a simple frontend for the AdaptiveShop demonstration.

---

## 34. System Architecture

The complete architecture can be represented as:

```text
                       ┌──────────────────────┐
                       │     AdaptiveShop     │
                       │                      │
                       │ Customers            │
                       │ Products             │
                       │ Orders               │
                       │ Inventory            │
                       │ Analytics            │
                       └──────────┬───────────┘
                                  │
                                  ▼
                       ┌──────────────────────┐
                       │    PostgreSQL        │
                       │      Primary         │
                       └──────────┬───────────┘
                                  │
                           telemetry
                                  │
                                  ▼
                  ┌─────────────────────────────┐
                  │         AdaptiveDB          │
                  │                             │
                  │ Workload Observation        │
                  │          ↓                  │
                  │ Opportunity Gate             │
                  │          ↓                  │
                  │ Candidate Generation        │
                  │          ↓                  │
                  │ Candidate Filtering         │
                  │          ↓                  │
                  │ Shadow Validation           │
                  │          ↓                  │
                  │ Correctness + Performance   │
                  │          ↓                  │
                  │ Promotion / Rejection       │
                  │          ↓                  │
                  │ Monitoring / Rollback       │
                  └─────────────┬───────────────┘
                                │
                                │ candidate
                                ▼
                       ┌──────────────────────┐
                       │    PostgreSQL        │
                       │       Shadow         │
                       └──────────────────────┘
```

---

## 35. Significance of the Project

The project combines conventional database engineering with autonomous systems research.

From a DBMS perspective, it demonstrates:

- database design;
- ER modeling;
- normalization;
- SQL;
- transactions;
- constraints;
- indexes;
- query processing;
- relational workloads.

From a systems research perspective, it investigates:

- autonomous optimization;
- workload-aware decision making;
- planner limitations;
- safe experimentation;
- shadow execution;
- optimization economics;
- regression handling;
- adaptive control.

The central contribution is therefore not simply a new SQL application or another learned query optimizer.

The project investigates **when an autonomous system should spend resources attempting to optimize a database, how it can safely evaluate alternatives, and how it can determine whether the resulting improvement is actually worth the cost of obtaining it.**

---

## 36. Limitations

The current research has several limitations:

- Experiments are primarily PostgreSQL-specific.
- The current workload is not yet a replacement for official TPC-H/JOB/TPC-DS evaluation.
- The number of validated workload families remains limited.
- Hardware diversity has not yet been evaluated extensively.
- The current correctness mechanism is primarily designed for read-only benchmark queries.
- The ML component has not yet been evaluated.
- Generalization across unseen workloads remains to be demonstrated.
- The current promotion evidence is based on a limited number of repeated trials.

These limitations will be addressed progressively during further experimentation.

---

## 37. Publication Potential

The conventional DBMS application by itself would have limited research novelty.

The publication-oriented component is instead the **AdaptiveDB optimization framework and its experimental evaluation**.

The research contribution can potentially be framed around:

1. **Optimization effort as a resource-allocation problem.**
2. **Risk-aware bounded exploration of database alternatives.**
3. **The distinction between planner-estimated cost and empirical optimization value.**
4. **Shadow-based safe validation.**
5. **Amortization of optimization cost over recurring workloads.**
6. **Adaptive workload-aware promotion and rollback.**

A stronger publication claim should only be made after evaluation across multiple workloads, data distributions, scales, and repeated trials.

---

## 38. Project Deliverables

### DBMS Deliverables

- ER diagram;
- relational schema;
- normalized database;
- PostgreSQL implementation;
- SQL query collection;
- transaction demonstrations;
- application interface;
- database documentation.

### Research Deliverables

- AdaptiveDB source code;
- workload generator;
- candidate generation framework;
- shadow PostgreSQL environment;
- correctness validator;
- promotion/rollback mechanism;
- experiment runner;
- MLflow experiment records;
- performance evaluation;
- research report/paper.

---

## 39. Proposed Demonstration

The final demonstration can follow this sequence:

### Part 1 — Database Design

Show the ER diagram and explain the major relationships.

### Part 2 — Application

Demonstrate:

```text
Create customer
       ↓
Browse product
       ↓
Place order
       ↓
Update inventory
       ↓
View order history
```

### Part 3 — Analytical Workload

Run an analytics query involving multiple tables.

### Part 4 — AdaptiveDB Observation

Show AdaptiveDB identifying the query as a potentially worthwhile optimization target.

### Part 5 — Candidate Exploration

Show:

```text
Native Plan
vs
Candidate Plan
```

### Part 6 — Shadow Validation

Demonstrate:

```text
Row count → MATCH
Result hash → MATCH
```

### Part 7 — Performance

Show:

```text
Native runtime
Candidate runtime
Validation cost
Break-even executions
```

### Part 8 — Promotion

Demonstrate AdaptiveDB promoting the candidate.

### Part 9 — Monitoring

Show continued monitoring and the rollback mechanism.

This provides a single coherent demonstration of both the fundamental DBMS requirements and the research component.

---

## 40. Conclusion

This project proposes an integrated database application and autonomous optimization framework.

**AdaptiveShop** provides the relational application environment required to demonstrate fundamental database concepts, including ER modeling, normalization, multiple data types, relationships, SQL queries, transactions, and analytical workloads.

**AdaptiveDB** operates above PostgreSQL as a risk-aware meta-optimization layer. Rather than replacing PostgreSQL's native optimizer, it determines when optimization effort is worthwhile, explores bounded alternatives, validates them using a shadow database, measures actual performance, and promotes only candidates that satisfy correctness, performance, and cost criteria.

The project therefore bridges fundamental DBMS implementation with systems research:

```text
Relational Database
        ↓
Real Application Workload
        ↓
Workload Observation
        ↓
Autonomous Optimization
        ↓
Safe Experimentation
        ↓
Measured Benefit
        ↓
Adaptive Database System
```

The ultimate goal is to investigate whether database optimization can be treated not merely as a query-planning problem, but as a **risk-aware resource-allocation and control problem** in which the system continuously decides when optimization effort itself is worth spending.
