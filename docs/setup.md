# Setup Guide

## Prerequisites

| Tool | Version | Install |
|---|---|---|
| Python | 3.11+ | https://python.org |
| Docker Desktop | Latest | https://docker.com |
| Git | Any | https://git-scm.com |

## Step 1: Configure Environment

```bash
cp .env.example .env
# Edit .env if needed (defaults work for local development)
```

## Step 2: Start Infrastructure

```bash
docker compose up -d
```

Wait ~10s for PostgreSQL to initialize. Verify:

```bash
docker compose ps
# All services should show "healthy" or "running"
```

Access:
- **Grafana**: http://localhost:3000 (admin/admin)
- **Prometheus**: http://localhost:9090

## Step 3: Install Python Package

```bash
pip install -e ".[dev]"
```

Verify:
```bash
python -c "import adaptivedb; print(adaptivedb.__version__)"
```

## Step 4: Initialize Data Directories

```bash
make init-dirs
```

## Step 5: Load a Benchmark

### JOB / IMDB
```bash
# Download IMDB data (see benchmarks/job/setup.sh)
bash benchmarks/job/setup.sh
```

### TPC-H (scale factor 1)
```bash
python benchmarks/tpch/setup.py --scale 1
```

## Step 6: Run Unit Tests

```bash
make test-unit
```

All unit tests should pass without Docker services.

## Step 7: Start AdaptiveDB

```bash
make run
```

The controller starts both the warm loop (10s) and deep loop (60s).

## Step 8: Open the Dashboard

```bash
make dashboard
```

Open http://localhost:8501

---

## Troubleshooting

### pg_stat_statements not found
Ensure PostgreSQL started with `shared_preload_libraries=pg_stat_statements`.
Check `docker compose logs postgres`.

### Shadow DB connection refused
Shadow DB runs on port 5433. Check `.env` for `SHADOW_POSTGRES_PORT`.

### No opportunities detected
The rule-based gate requires queries above `GATE_LATENCY_THRESHOLD_MS` (default 500ms)
and `GATE_FREQUENCY_THRESHOLD` (default 5 q/min). Load a benchmark workload first.
