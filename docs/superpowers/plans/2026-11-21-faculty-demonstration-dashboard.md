# Faculty Demonstration Dashboard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an informative, faculty-facing research dashboard while retaining the complete AdaptiveShop demonstration.

**Architecture:** Extend the existing FastAPI/Jinja app with static explanatory routes and shared navigation. Source diagrams from implementation and schema, and present portable, cited research evidence without running experiments.

**Tech Stack:** Python, FastAPI, Jinja2, CSS, existing JavaScript, pytest.

**Spec:** `docs/superpowers/specs/2026-11-21-faculty-demonstration-dashboard-design.md`.

## Global Constraints

- Preserve existing shop, analytics, admin, metrics and optimization behavior and routes; move the existing home content to `/shop`, with `/` becoming the dashboard.
- Never reseed or mutate databases during development or verification; do not alter AdaptiveDB behavior.
- Use the existing stack; diagrams and explanatory pages must not depend on external services or local ignored result files at runtime.
- Attribute every numerical finding and distinguish gross candidate measurements from whole-method net results.
- Do not change or remove unrelated working-tree files.

## Review Focus

- Requests for static pages without a live experiment: pages render without querying the database.
- Existing navigation and links: retain all shop destinations, including a direct `/shop` link.
- Narrow screens and keyboard navigation: no clipped inaccessible navigation or diagrams.
- Missing local benchmark artifacts: presentation pages remain usable from a fresh clone.
- Ambiguous experimental claims: positive examples specify provenance, scope, baseline, and limitations.

## Task 1: Preserve shop and add research entry points

**Files:** Modify `shop/app.py`, `shop/templates/base.html`; create `shop/templates/dashboard.html`, `tests/shop/test_research_pages.py`.

- [ ] Add tests using the existing test client conventions asserting `/` contains “Research overview”, `/shop` retains the existing shop home, and navigation includes `/shop`, `/products`, `/analytics`, and `/optimize`.
- [ ] Run the new tests and confirm they fail before implementation.
- [ ] Render the dashboard at `/`, retain `home.html` at `/shop`, and add navigation for the new research pages without changing other route handlers.
- [ ] Run the new tests and relevant existing home/health tests; verify no DB reseed.

## Task 2: Explain architecture and shop schema

**Files:** Modify `shop/app.py`, `shop/templates/base.html`; create `shop/templates/architecture.html`, `shop/templates/schema.html`; extend `tests/shop/test_research_pages.py`.

- [ ] Add tests for `/architecture` and `/schema`, their navigation and key explanations, and confirm the routes do not depend on experiment artifacts.
- [ ] Run the new tests and confirm they fail.
- [ ] Read `adaptivedb/orchestrator.py`, `docs/architecture.md`, and `benchmarks/adaptiveshop/schema.sql`; build accessible, responsive architecture/data-flow and ER diagrams plus schema descriptions matching those sources. Label the telemetry limitation and the shadow-only optimize page.
- [ ] Run the route tests and independently compare table/relationship labels with the SQL schema.

## Task 3: Present evidence with provenance

**Files:** Modify `shop/app.py`, `shop/templates/base.html`, `shop/templates/dashboard.html`; create `shop/templates/research.html`; extend `tests/shop/test_research_pages.py`.

- [ ] Add tests for `/research`, a positive candidate example labeled as such, the JOB no-promotion result and `26c` timeout, and source/limitations text; verify failure.
- [ ] Inspect `docs/experiments.md`, `docs/research_log.md`, and `docs/job-proof-of-concept-paper.md`; select only numerically verified comparisons. Build portable, accessible tables/plots with cited baseline, units, costs and relevant limitations.
- [ ] Run the new tests and trace every displayed number to its source.

## Task 4: Professional styling and regression verification

**Files:** Modify `shop/static/style.css`, `shop/templates/base.html` and templates only as needed; update `docs/setup.md`.

- [ ] Write tests for retained navigation links and accessible diagram text, then verify them against the implementation.
- [ ] Replace flashy visual treatment with a consistent restrained responsive style while retaining all existing class/JavaScript contracts; preserve functional form controls and chart readability.
- [ ] Document new pages and evidence provenance in `docs/setup.md`.
- [ ] Run `uv run pytest tests/shop -q` and appropriate scoped lint, without seeding. If required services are unavailable, report exactly which checks were blocked.
- [ ] Browser-check desktop and narrow layouts, links, keyboard navigation and representative existing shop pages without submitting mutations; disclose if browser verification is unavailable.
- [ ] Run `graphify update .` after code changes and review `git diff --check` plus the scoped diff.
