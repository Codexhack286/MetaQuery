# ============================================================
#  AdaptiveDB — Makefile
#  One-command reproducibility for all project workflows
# ============================================================

.DEFAULT_GOAL := help
SHELL         := /bin/bash
PYTHON        := uv run python
PIP           := uv pip

# ── Colours ──────────────────────────────────────────────────
BOLD  := \033[1m
RESET := \033[0m
GREEN := \033[32m
CYAN  := \033[36m

## ── Help ────────────────────────────────────────────────────
.PHONY: help
help:
	@echo ""
	@echo "$(BOLD)AdaptiveDB$(RESET) — available targets:"
	@echo ""
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  $(CYAN)%-22s$(RESET) %s\n", $$1, $$2}'
	@echo ""

## ── Environment ─────────────────────────────────────────────
.PHONY: install
install: ## Install all Python dependencies (editable with dev extras)
	uv sync --extra dev
	@echo "$(GREEN)✓ Installed$(RESET)"

.PHONY: env
env: ## Copy .env.example → .env
	@if [ ! -f .env ]; then cp .env.example .env && echo "$(GREEN)✓ .env created$(RESET)"; \
	else echo ".env already exists, skipping."; fi

## ── Infrastructure ──────────────────────────────────────────
.PHONY: up
up: env ## Start all Docker services (postgres, shadow, prometheus, grafana)
	docker compose up -d
	@echo "$(GREEN)✓ Services up$(RESET)"
	@echo "  PostgreSQL:  localhost:5432"
	@echo "  Shadow DB:   localhost:5433"
	@echo "  Prometheus:  http://localhost:9090"
	@echo "  Grafana:     http://localhost:3000"

.PHONY: down
down: ## Stop all Docker services
	docker compose down
	@echo "$(GREEN)✓ Services stopped$(RESET)"

.PHONY: reset
reset: ## Stop services and remove all volumes (DESTRUCTIVE)
	docker compose down -v
	@echo "$(GREEN)✓ Reset complete$(RESET)"

.PHONY: logs
logs: ## Follow logs for all services
	docker compose logs -f

.PHONY: ps
ps: ## Show status of all services
	docker compose ps

## ── Benchmarks ──────────────────────────────────────────────
.PHONY: load-tpch
load-tpch: ## Load TPC-H scale factor 1 into primary Postgres
	$(PYTHON) benchmarks/tpch/setup.py --scale 1
	@echo "$(GREEN)✓ TPC-H loaded$(RESET)"

.PHONY: check-job
check-job: ## Check for the external JOB/IMDB benchmark data
	$(PYTHON) benchmarks/job/setup.py --check

.PHONY: job-sweep
job-sweep: ## Run the randomized JOB plan sweep against the shadow database
	$(PYTHON) experiments/job_sweep.py

## ── Running AdaptiveDB ──────────────────────────────────────
.PHONY: run
run: ## Run the AdaptiveDB async controller
	$(PYTHON) -m adaptivedb run

.PHONY: dashboard
dashboard: ## Launch the Streamlit monitoring dashboard
	uv run streamlit run analysis/dashboard.py --server.port 8501

## ── Experiments ─────────────────────────────────────────────
CONFIG ?= experiments/configs/baseline.yaml

.PHONY: experiment
experiment: ## Run an experiment (CONFIG=path/to/config.yaml)
	$(PYTHON) experiments/run_experiment.py --config $(CONFIG)

.PHONY: baseline-native
baseline-native: ## Run native PostgreSQL baseline experiment
	$(PYTHON) experiments/baselines/native_postgres.py

.PHONY: baseline-threshold
baseline-threshold: ## Run static threshold gate baseline
	$(PYTHON) experiments/baselines/static_threshold.py

## ── Tests ───────────────────────────────────────────────────
.PHONY: test
test: ## Run all tests
	uv run pytest tests/

.PHONY: test-unit
test-unit: ## Run only unit tests
	uv run pytest tests/unit/ -v

.PHONY: test-integration
test-integration: ## Run only integration tests (requires docker services)
	uv run pytest tests/integration/ -v

.PHONY: cov
cov: ## Run tests with coverage report
	uv run pytest tests/ --cov=adaptivedb --cov-report=html
	@echo "$(GREEN)✓ Coverage report in htmlcov/$(RESET)"

## ── Code Quality ─────────────────────────────────────────────
.PHONY: lint
lint: ## Lint and format check
	uv run ruff check adaptivedb/ shop/ tests/ experiments/ analysis/

.PHONY: format
format: ## Auto-format code
	uv run ruff check --fix adaptivedb/ shop/ tests/ experiments/ analysis/
	uv run ruff format adaptivedb/ shop/ tests/ experiments/ analysis/

.PHONY: typecheck
typecheck: ## Run mypy type checks
	uv run mypy adaptivedb/

## ── Data Directories ────────────────────────────────────────
.PHONY: init-dirs
init-dirs: ## Create runtime data directories
	mkdir -p data logs experiments/results mlruns
	@echo "$(GREEN)✓ Directories created$(RESET)"

## ── AdaptiveShop ────────────────────────────────────────────
.PHONY: shop-seed
shop-seed: ## Seed AdaptiveShop demo data into primary + shadow
	$(PYTHON) -m shop.seed
	@echo "$(GREEN)✓ Shop seeded$(RESET)"

.PHONY: shop-run
shop-run: ## Run the AdaptiveShop web app (http://localhost:8000)
	uv run uvicorn shop.app:create_app --factory --port 8000 --loop "asyncio:SelectorEventLoop"

.PHONY: test-shop
test-shop: ## Run AdaptiveShop tests (requires docker services)
	uv run pytest tests/shop -q

## ── Cleanup ──────────────────────────────────────────────────
.PHONY: clean
clean: ## Remove compiled and cache files
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete 2>/dev/null || true
	rm -rf .pytest_cache htmlcov .coverage dist build *.egg-info
	@echo "$(GREEN)✓ Cleaned$(RESET)"
