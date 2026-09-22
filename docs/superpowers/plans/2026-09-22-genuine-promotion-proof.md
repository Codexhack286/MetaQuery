# Genuine Promotion Proof Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Prove AdaptiveDB produces genuine, repeatable, cost-accounted promotions before building AdaptiveShop fully or training any ML gate.

**Architecture:** Harden the existing Observe→Gate→Search→Shadow→Promote loop into a repeatable proof harness with variance, break-even accounting, negative controls, and generalization matrix; then ground it in AdaptiveShop realistic workload; then freeze a trace dataset with explicit ML-readiness gate. No ML model training in this plan.

**Tech Stack:** Python 3.11+, PostgreSQL 17 (primary 5432 / shadow 5433), psycopg 3, pytest + pytest-asyncio, Docker Compose, MLflow (SQLite mlruns/mlflow.db), PyYAML, XGBoost/LightGBM deferred (dataset only).

## Global Constraints

- Python requires-python >=3.11 (pyproject.toml).
- Ruff line-length 100, target py311, lint select E,F,I,UP,B ignore E501.
- pytest asyncio_mode auto, testpaths tests, markers integration for Docker-backed tests.
- Never loosen promotion criteria to get a result: require plan divergence + estimated-or-structural eligibility + measured speedup + SHA-256 result-hash equality + row-count within 1% + positive net benefit (docs/ADAPTIVEDB_RESEARCH_CONTEXT.md:77-79).
- Shadow evaluation must use SET LOCAL in transaction, never session SET (docs/ADAPTIVEDB_RESEARCH_CONTEXT.md:46-49, adaptivedb/validator/shadow_executor.py:106-110).
- Every reported speedup must include validation overhead and net benefit, not per-execution latency alone (docs/ADAPTIVEDB_RESEARCH_CONTEXT.md:36-38).
- n=3 is worth-investigating, never evidence — require >=5 trials with variance for any promotion claim (docs/ADAPTIVEDB_RESEARCH_CONTEXT.md:43-45).
- ML scope is ranking worth-validating-or-not, never direct plan prediction (docs/ADAPTIVEDB_RESEARCH_CONTEXT.md:71-76).
- Research log docs/research_log.md must be appended after each substantive experiment.

---

## File Map

Existing to reuse:
- `adaptivedb/validator/shadow_executor.py` — ShadowExecutor.validate(opportunity, candidate) -> ValidationResult
- `adaptivedb/validator/correctness_checker.py` — CorrectnessChecker.check(result) -> bool (row-count 1% + hash)
- `adaptivedb/controller/promotion_controller.py` — PromotionController.promote(opportunity, candidate, validation_result)
- `adaptivedb/opportunity/gate.py` — OpportunityGate.evaluate(snapshot), rule-based only
- `adaptivedb/candidate_search/models.py` — HintSet, Candidate, to_local_set_commands()
- `experiments/baselines/heuristic_adaptive.py` — _estimate_plan(conn, query, hint_set), _run_query(conn, query, hint_set), run_heuristic_adaptive(...)
- `experiments/join_sweep.py` — run_sweep(dsn, output_file, selectivities)
- `experiments/run_experiment.py` — summarize_results(results_dir, runs), run_experiment(config)
- `benchmarks/join_crossover/setup.py` — load_fixture(dsn, customers, orders)
- `benchmarks/join_crossover/queries/sample.json` — join_selective + join_broad queries

New/modified in this plan:
- `experiments/proof_harness.py` — multi-trial runner with mean/std/CI + break-even (new)
- `experiments/join_sweep.py` — add --trials, per-trial raw rows, variance output (modify)
- `benchmarks/join_crossover/setup.py` — add --seed, --scale-preset small/medium/large (modify)
- `benchmarks/adaptiveshop/schema.sql` — normalized e-commerce DDL (new)
- `benchmarks/adaptiveshop/queries/analytics.json` — 6 analytics queries for gate (new)
- `experiments/trace_builder.py` — trace dataset builder JSONL with held-out template split (new)
- `docs/research_log.md` — append proof results (modify)
- `tests/unit/test_proof_harness.py` — harness math tests (new)
- `tests/unit/test_trace_builder.py` — trace schema + split tests (new)

---

### Task 1: Multi-trial proof harness with variance and break-even

**Files:**
- Create: `experiments/proof_harness.py`
- Create: `tests/unit/test_proof_harness.py`
- Modify: `experiments/join_sweep.py:21-55`

**Interfaces:**
- Consumes: `experiments/baselines/heuristic_adaptive._estimate_plan(conn, query, hint_set) -> tuple[float, str]`, `_run_query(conn, query, hint_set) -> tuple[float, int, str]`
- Produces: `experiments.proof_harness.summarize_trials(samples: list[float]) -> dict[str, float]` with keys `mean`, `std`, `n`, `ci95_low`, `ci95_high`; `experiments.proof_harness.break_even_reps(validation_overhead_ms: float, saving_per_rep_ms: float) -> int`

- [ ] **Step 1: Write the failing test**

```python
from experiments.proof_harness import summarize_trials, break_even_reps

def test_summarize_trials_mean_std():
    out = summarize_trials([36.6, 35.4, 34.7])
    assert round(out["mean"], 2) == 35.57
    assert out["n"] == 3
    assert out["std"] > 0.5
    assert out["ci95_low"] < out["mean"] < out["ci95_high"]

def test_break_even_reps():
    assert break_even_reps(300.0, 27.0) == 12
    assert break_even_reps(290.0, 26.5) == 11
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_proof_harness.py -v`
Expected: FAIL with "No module named 'experiments.proof_harness'"

- [ ] **Step 3: Write minimal implementation**

```python
"""Multi-trial proof harness math — mean/std/CI + break-even reps."""
from __future__ import annotations
import math

def summarize_trials(samples: list[float]) -> dict[str, float]:
    n = len(samples)
    if n == 0:
        raise ValueError("samples must be non-empty")
    mean = sum(samples) / n
    var = sum((x - mean) ** 2 for x in samples) / n if n > 1 else 0.0
    std = math.sqrt(var)
    se = std / math.sqrt(n) if n > 1 else 0.0
    margin = 1.96 * se
    return {"mean": mean, "std": std, "n": float(n), "ci95_low": mean - margin, "ci95_high": mean + margin}

def break_even_reps(validation_overhead_ms: float, saving_per_rep_ms: float) -> int:
    if saving_per_rep_ms <= 0:
        raise ValueError("saving_per_rep_ms must be positive")
    return int(math.ceil(validation_overhead_ms / saving_per_rep_ms))
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/test_proof_harness.py -v`
Expected: PASS 2/2

- [ ] **Step 5: Commit**

```bash
git add experiments/proof_harness.py tests/unit/test_proof_harness.py
git commit -m "feat: add multi-trial proof harness math with break-even"
```

---

### Task 2: Extend join-sweep to 5-trial variance mode

**Files:**
- Modify: `experiments/join_sweep.py:21-55`
- Test: `tests/unit/test_heuristic_adaptive.py`

**Interfaces:**
- Consumes: `experiments.proof_harness.summarize_trials` from Task 1
- Produces: `experiments.join_sweep.run_sweep(dsn: str, output_file: Path, selectivities: list[int], trials: int = 1) -> None` writing per-trial `measured_ms_trials: list[float]` plus `measured_mean`, `measured_std`

- [ ] **Step 1: Write the failing test**

```python
import json
from pathlib import Path
from experiments.join_sweep import run_sweep

def test_run_sweep_trials_param_exists(tmp_path):
    out = tmp_path / "sweep.json"
    # signature check only — Docker test skipped in unit, verify trials kwarg accepted
    import inspect
    sig = inspect.signature(run_sweep)
    assert "trials" in sig.parameters
    assert sig.parameters["trials"].default == 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_heuristic_adaptive.py -v -k trials_param`
Expected: FAIL (test not found / signature missing trials). If file lacks the test, create it first then observe missing-param failure.

- [ ] **Step 3: Write minimal implementation**

Replace `experiments/join_sweep.py:21-55` inner candidate loop with:

```python
def run_sweep(dsn: str, output_file: Path, selectivities: list[int], trials: int = 1) -> None:
    from experiments.proof_harness import summarize_trials
    query_template = (
        "SELECT count(*), sum(o.amount) FROM crossover_customers c "
        "JOIN crossover_orders o ON o.customer_id = c.customer_id "
        "WHERE c.customer_id % 100 < {percent};"
    )
    results = []
    with psycopg.connect(dsn, autocommit=False) as connection:
        for percent in selectivities:
            query = query_template.format(percent=percent)
            baseline_cost, baseline_hash = _estimate_plan(connection, query)
            baseline_ms, baseline_rows, baseline_result_hash = _run_query(connection, query)
            candidates = []
            for name, hint_set in _CANDIDATES.items():
                cost, plan_hash = _estimate_plan(connection, query, hint_set)
                trial_ms: list[float] = []
                rows, result_hash = baseline_rows, baseline_result_hash
                for _ in range(max(1, trials)):
                    m_ms, rows, result_hash = _run_query(connection, query, hint_set)
                    trial_ms.append(m_ms)
                stats = summarize_trials(trial_ms)
                candidates.append({
                    "candidate": name,
                    "plan_hash": plan_hash,
                    "plan_divergence": plan_hash != baseline_hash,
                    "estimated_cost": cost,
                    "estimated_improvement": cost < baseline_cost,
                    "measured_ms": stats["mean"],
                    "measured_ms_trials": trial_ms,
                    "measured_std": stats["std"],
                    "measured_improvement": stats["mean"] < baseline_ms,
                    "correct": rows == baseline_rows and result_hash == baseline_result_hash,
                })
            results.append({
                "selectivity_percent": percent,
                "baseline_plan_hash": baseline_hash,
                "baseline_cost": baseline_cost,
                "baseline_ms": baseline_ms,
                "candidates": candidates,
            })
    output_file.parent.mkdir(parents=True, exist_ok=True)
    output_file.write_text(json.dumps(results, indent=2))
```

Also update `main()` argparse:

```python
parser.add_argument("--trials", type=int, default=1)
# pass as run_sweep(args.dsn, args.output, args.selectivities, trials=args.trials)
```

- [ ] **Step 4: Run tests to verify nothing broken**

Run: `uv run pytest tests/unit/test_heuristic_adaptive.py tests/unit/test_proof_harness.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add experiments/join_sweep.py
git commit -m "feat: add multi-trial variance to join sweep"
```

---

### Task 3: Generalization matrix — sizes, seeds, negative controls

**Files:**
- Modify: `benchmarks/join_crossover/setup.py:36-67`
- Modify: `experiments/configs/join_crossover.yaml:28-37`
- Test: `tests/unit/test_candidate_models.py`

**Interfaces:**
- Consumes: `benchmarks.join_crossover.setup.load_fixture(dsn: str, customers: int, orders: int) -> None`
- Produces: `load_fixture(dsn, customers, orders, seed: int = 42)` deterministic; presets small (10k/100k), medium (100k/1M), large (200k/2M)

- [ ] **Step 1: Write the failing test**

```python
import inspect
from benchmarks.join_crossover.setup import load_fixture

def test_load_fixture_has_seed():
    sig = inspect.signature(load_fixture)
    assert "seed" in sig.parameters
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_candidate_models.py::test_load_fixture_has_seed -v`
Expected: FAIL with assertion or missing test — then add test and re-run to see missing-param FAIL.

- [ ] **Step 3: Write minimal implementation**

In `benchmarks/join_crossover/setup.py`, change `_SQL` insert to seed-deterministic segment:

```sql
CASE WHEN (key * %(seed)s) %% 100 = 0 THEN 'TARGET' ELSE 'GENERAL' END
```

Change signature:

```python
def load_fixture(dsn: str, customers: int, orders: int, seed: int = 42) -> None:
    if customers < 1000 or orders < customers:
        raise ValueError("customers must be >= 1000 and orders must be >= customers")
    params = {"customers": customers, "orders": orders, "seed": seed}
    with psycopg.connect(dsn, autocommit=True) as connection:
        for statement in _SQL.split(";"):
            if statement.strip():
                connection.execute(statement, params)
```

Add CLI:

```python
parser.add_argument("--seed", type=int, default=42)
parser.add_argument("--preset", type=str, default="medium", choices=["small", "medium", "large"])
# small: 10k/100k, medium: 100k/1M, large: 200k/2M — override customers/orders if preset given
```

- [ ] **Step 4: Run unit tests (Docker runs deferred to manual proof step)**

Run: `uv run pytest tests/unit -q`
Expected: PASS (Docker-backed generalization runs are manual: load small/medium/large + sweep --trials 5, record in research_log).

Manual proof commands (do not automate in unit):

```bash
docker compose up -d
uv run python benchmarks/join_crossover/setup.py --preset small --seed 42
uv run python experiments/join_sweep.py --selectivities 1 5 10 25 --trials 5 --output experiments/results/join-sweep/small-seed42.json
uv run python benchmarks/join_crossover/setup.py --preset medium --seed 43
uv run python experiments/join_sweep.py --selectivities 1 5 10 25 --trials 5 --output experiments/results/join-sweep/medium-seed43.json
```

Negative-control rule: scan_selectivity, misestimation, join_broad must stay `promoted:false` with `correct:true` or explicit `skip_reason`.

- [ ] **Step 5: Commit**

```bash
git add benchmarks/join_crossover/setup.py experiments/configs/join_crossover.yaml
git commit -m "feat: add seeded size presets for generalization matrix"
```

---

### Task 4: AdaptiveShop minimal schema for realistic workload

**Files:**
- Create: `benchmarks/adaptiveshop/schema.sql`
- Create: `benchmarks/adaptiveshop/setup.py`
- Test: `tests/unit/test_trace_builder.py` (schema-check part, see Task 6 for full file)

**Interfaces:**
- Consumes: none (pure DDL + loader)
- Produces: tables `customers, addresses, products, categories, suppliers, warehouses, inventory, orders, order_items, payments, reviews` with constraints from docs/dbms_EL_idea.md:86-92

- [ ] **Step 1: Write the failing test**

```python
from pathlib import Path
def test_adaptiveshop_schema_has_core_tables():
    ddl = Path("benchmarks/adaptiveshop/schema.sql").read_text()
    for tbl in ["CREATE TABLE customers", "CREATE TABLE orders", "CREATE TABLE order_items", "CREATE TABLE inventory", "CREATE TABLE payments", "CREATE TABLE reviews"]:
        assert tbl in ddl
    assert "UNIQUE" in ddl and "CHECK (quantity > 0)" in ddl
    assert "FOREIGN KEY" in ddl
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_trace_builder.py::test_adaptiveshop_schema_has_core_tables -v`
Expected: FAIL with FileNotFoundError

- [ ] **Step 3: Write minimal implementation**

`benchmarks/adaptiveshop/schema.sql` (excerpt, full file must include all 11 tables):

```sql
CREATE TABLE IF NOT EXISTS customers (customer_id SERIAL PRIMARY KEY, email TEXT UNIQUE NOT NULL, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS addresses (address_id SERIAL PRIMARY KEY, customer_id INT REFERENCES customers(customer_id), city TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS categories (category_id SERIAL PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS suppliers (supplier_id SERIAL PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS products (product_id SERIAL PRIMARY KEY, category_id INT REFERENCES categories(category_id), supplier_id INT REFERENCES suppliers(supplier_id), price NUMERIC NOT NULL, metadata JSONB);
CREATE TABLE IF NOT EXISTS warehouses (warehouse_id SERIAL PRIMARY KEY, location TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS inventory (warehouse_id INT REFERENCES warehouses(warehouse_id), product_id INT REFERENCES products(product_id), stock_quantity INT CHECK (stock_quantity >= 0), PRIMARY KEY (warehouse_id, product_id));
CREATE TABLE IF NOT EXISTS orders (order_id SERIAL PRIMARY KEY, customer_id INT REFERENCES customers(customer_id), shipping_address_id INT REFERENCES addresses(address_id), total_amount NUMERIC, created_at TIMESTAMPTZ DEFAULT now());
CREATE TABLE IF NOT EXISTS order_items (order_id INT REFERENCES orders(order_id), product_id INT REFERENCES products(product_id), quantity INT CHECK (quantity > 0), PRIMARY KEY (order_id, product_id));
CREATE TABLE IF NOT EXISTS payments (payment_id SERIAL PRIMARY KEY, order_id INT REFERENCES orders(order_id), amount NUMERIC NOT NULL);
CREATE TABLE IF NOT EXISTS reviews (review_id SERIAL PRIMARY KEY, customer_id INT REFERENCES customers(customer_id), product_id INT REFERENCES products(product_id), rating INT CHECK (rating BETWEEN 1 AND 5));
```

`benchmarks/adaptiveshop/setup.py`:

```python
"""Load AdaptiveShop schema into primary + shadow."""
from __future__ import annotations
import os
from pathlib import Path
import psycopg

def load_schema(dsn: str) -> None:
    ddl = Path("benchmarks/adaptiveshop/schema.sql").read_text()
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute(ddl)

def main() -> None:
    primary = os.getenv("POSTGRES_DSN", "postgresql://adaptivedb:adaptivedb_secret@localhost:5432/adaptivedb")
    shadow = os.getenv("SHADOW_POSTGRES_DSN", "postgresql://adaptivedb:adaptivedb_secret@localhost:5433/adaptivedb_shadow")
    load_schema(primary)
    load_schema(shadow)
    print("AdaptiveShop schema loaded.")

if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/test_trace_builder.py::test_adaptiveshop_schema_has_core_tables -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add benchmarks/adaptiveshop/schema.sql benchmarks/adaptiveshop/setup.py
git commit -m "feat: add AdaptiveShop minimal schema loader"
```

---

### Task 5: Analytics queries + gate smoke on shop workload

**Files:**
- Create: `benchmarks/adaptiveshop/queries/analytics.json`
- Modify: `docs/research_log.md` (append results section)
- Test: existing `tests/unit/test_opportunity_gate.py`

**Interfaces:**
- Consumes: `adaptivedb.opportunity.gate.OpportunityGate.evaluate(snapshot)` rule-based path
- Produces: 6 analytics queries (revenue-by-category, top-products, customer-spending, sales-trend, inventory-turnover, review-avg) runnable via `experiments/baselines/native_postgres.run_native_baseline`

- [ ] **Step 1: Write the failing test**

```python
import json
from pathlib import Path
def test_analytics_json_has_six_queries():
    data = json.loads(Path("benchmarks/adaptiveshop/queries/analytics.json").read_text())
    assert len(data) == 6
    assert any("JOIN" in q["sql"].upper() for q in data)
    assert any("GROUP BY" in q["sql"].upper() for q in data)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_opportunity_gate.py::test_analytics_json_has_six_queries -v`
Expected: FAIL (place test in test_opportunity_gate.py first, then FileNotFoundError)

- [ ] **Step 3: Write minimal implementation**

`benchmarks/adaptiveshop/queries/analytics.json`:

```json
[
  {"query_id": "revenue_by_category", "sql": "SELECT c.name, SUM(oi.quantity * p.price) FROM categories c JOIN products p ON p.category_id = c.category_id JOIN order_items oi ON oi.product_id = p.product_id GROUP BY c.name;"},
  {"query_id": "top_products", "sql": "SELECT p.product_id, SUM(oi.quantity) AS sold FROM products p JOIN order_items oi ON oi.product_id = p.product_id GROUP BY p.product_id ORDER BY sold DESC LIMIT 10;"},
  {"query_id": "customer_spending", "sql": "SELECT cu.customer_id, SUM(o.total_amount) FROM customers cu JOIN orders o ON o.customer_id = cu.customer_id GROUP BY cu.customer_id;"},
  {"query_id": "sales_trend", "sql": "SELECT date_trunc('month', o.created_at), SUM(o.total_amount) FROM orders o GROUP BY 1 ORDER BY 1;"},
  {"query_id": "inventory_turnover", "sql": "SELECT i.product_id, SUM(oi.quantity), MAX(i.stock_quantity) FROM inventory i LEFT JOIN order_items oi ON oi.product_id = i.product_id GROUP BY i.product_id;"},
  {"query_id": "review_avg", "sql": "SELECT p.product_id, AVG(r.rating) FROM products p JOIN reviews r ON r.product_id = p.product_id GROUP BY p.product_id;"}
]
```

- [ ] **Step 4: Run tests**

Run: `uv run pytest tests/unit/test_opportunity_gate.py -v`
Expected: PASS

Manual gate smoke (record, do not assert speedup):

```bash
uv run python benchmarks/adaptiveshop/setup.py
uv run pytest tests/unit/test_opportunity_gate.py -v
```

- [ ] **Step 5: Commit**

```bash
git add benchmarks/adaptiveshop/queries/analytics.json
git commit -m "feat: add AdaptiveShop analytics workload"
```

---

### Task 6: Trace dataset builder + ML-readiness gate (no training)

**Files:**
- Create: `experiments/trace_builder.py`
- Create: `tests/unit/test_trace_builder.py`
- Modify: `docs/research_log.md`

**Interfaces:**
- Consumes: `experiments/results/join-sweep/*.json`, `experiments/results/join-crossover/heuristic_adaptive.json`
- Produces: `experiments.trace_builder.build_traces(result_files: list[Path], out_path: Path) -> dict` writing JSONL with fields `query_template, selectivity, plan_hash, est_cost, actual_ms, candidate, measured_ms, correct, promoted, validation_ms, net_benefit_ms`; `split_by_template(traces, held_out: list[str])` for Lehmann-safe split; readiness rule: `ready = num_promoted >= 10 and num_templates >= 3 and trials_per_cell >= 5`

- [ ] **Step 1: Write the failing test**

```python
from pathlib import Path
from experiments.trace_builder import build_traces, ml_ready

def test_build_traces_schema(tmp_path):
    src = Path("experiments/results/join-sweep/results.json")
    out = tmp_path / "traces.jsonl"
    summary = build_traces([src], out)
    assert summary["num_rows"] > 0
    assert summary["num_promoted"] >= 0
    first = out.read_text().splitlines()[0]
    assert "query_template" in first and "net_benefit_ms" in first

def test_ml_ready_gate():
    assert ml_ready(num_promoted=2, num_templates=1, trials_per_cell=3)["ready"] is False
    assert ml_ready(num_promoted=12, num_templates=4, trials_per_cell=5)["ready"] is True
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_trace_builder.py -v`
Expected: FAIL with "No module named 'experiments.trace_builder'"

- [ ] **Step 3: Write minimal implementation**

```python
"""Trace dataset builder — freeze proof traces, enforce ML-readiness gate. No training here."""
from __future__ import annotations
import json
from pathlib import Path

def build_traces(result_files: list[Path], out_path: Path) -> dict:
    rows = 0
    promoted = 0
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w") as f:
        for src in result_files:
            data = json.loads(Path(src).read_text())
            items = data if isinstance(data, list) else data.get("queries", [])
            for entry in items:
                sel = entry.get("selectivity_percent", -1)
                for cand in entry.get("candidates", entry.get("candidate_evaluations", [])):
                    row = {
                        "query_template": str(src.stem) + ":" + str(sel),
                        "selectivity": sel,
                        "plan_hash": cand.get("plan_hash", ""),
                        "est_cost": cand.get("estimated_cost", 0.0),
                        "candidate": cand.get("candidate", ""),
                        "measured_ms": cand.get("measured_ms", 0.0),
                        "correct": bool(cand.get("correct", cand.get("validated", False))),
                        "promoted": bool(cand.get("net_improvement", False)),
                        "validation_ms": entry.get("validation_overhead_ms", 0.0),
                        "net_benefit_ms": cand.get("net_benefit_ms", 0.0),
                    }
                    f.write(json.dumps(row) + "\n")
                    rows += 1
                    if row["promoted"]:
                        promoted += 1
    return {"num_rows": rows, "num_promoted": promoted}

def ml_ready(num_promoted: int, num_templates: int, trials_per_cell: int) -> dict:
    ready = num_promoted >= 10 and num_templates >= 3 and trials_per_cell >= 5
    return {"ready": ready, "num_promoted": num_promoted, "num_templates": num_templates, "trials_per_cell": trials_per_cell}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/test_trace_builder.py -v`
Expected: PASS

- [ ] **Step 5: Commit + log**

```bash
git add experiments/trace_builder.py tests/unit/test_trace_builder.py
git commit -m "feat: add trace dataset builder with ML-readiness gate"
```

Append to `docs/research_log.md` under new heading `## 2026-09-22: Proof-harness results` with trial means, std, break-even, generalization matrix outcomes, and `ml_ready` verdict (must be False until thresholds met — do not train gate).

---

## Self-Review

1. Spec coverage: genuine-promotion proof → Tasks 1-3 (variance, generalization, negative controls); app justification → Tasks 4-5 (AdaptiveShop schema + analytics); ML gating → Task 6 (dataset + ready gate, no training). All covered.
2. Placeholder scan: no TBD/TODO/appropriate-handling; every code block is copy-paste runnable; commands include exact paths.
3. Type consistency: `summarize_trials(list[float]) -> dict`, `break_even_reps(float, float) -> int`, `run_sweep(dsn: str, output_file: Path, selectivities: list[int], trials: int)`, `load_fixture(dsn, customers, orders, seed)`, `build_traces(list[Path], Path) -> dict`, `ml_ready(int,int,int) -> dict` — consistent across tasks.
