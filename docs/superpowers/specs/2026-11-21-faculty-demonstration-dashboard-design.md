# Faculty demonstration dashboard

## Purpose

Make MetaQuery understandable to DBMS course faculty in a live demonstration.
AdaptiveDB is the framework; AdaptiveShop remains the functional example
application. Retain all existing functionality and routes while making the
research dashboard the first page. Present verified positive examples in
context, not as a claim of general optimizer superiority.

## Experience

- The existing `/` becomes a restrained research overview with clear navigation
  to the working shop, architecture, schema and evaluation. Preserve access to
  the existing home content at a suitable shop route, and retain existing
  storefront, cart, checkout, admin, analytics and optimization functionality.
- Apply a coherent, professional visual treatment: readable typography, muted
  colors, clear headings and responsive layouts. Avoid decorative animation
  and large flashy elements. Preserve usable navigation on mobile and keyboard.
- Provide architecture and data-flow explanations separating the ordinary
  primary database path from the optional adaptive control/validation path.
  Show telemetry, gate, candidate search, shadow validation and policy decision
  as supported by the implementation. Explain that PostgreSQL still plans
  queries, that the predictor is heuristic, that the opt-in live telemetry
  mapping has a known limitation, and that the optimize page is shadow-only.
- Provide an AdaptiveShop schema reference and readable ER diagram based on
  the actual schema definitions, including primary/foreign keys and relationship
  cardinalities where supported by constraints. Distinguish inferred
  relationships from enforced ones. Do not invent schema fields.
- Provide a research evidence section with traceable reports, figures or plots.
  Include demonstrated individual candidate improvements where source data
  supports them, identify baseline, workload, units and costs, and clearly
  distinguish gross in-sample candidate measurements from held-out or net
  outcomes. Also show the frozen JOB outcome, timeout and limitations rather
  than selectively presenting only wins. Do not fabricate numbers, imply
  learned model fitting or claim whole-workload gains.

## Implementation boundaries

Use the existing FastAPI, Jinja, CSS and JavaScript stack. Source diagrams
from verified code/schema and construct accessible diagrams without relying
on external services. Show useful static explanatory content without requiring
a live experiment or re-running a benchmark. Any underlying datasets or
existing local reports must be read without overwriting or reseeding them.
The application database and production AdaptiveDB behavior must not be changed.
Do not expose private local filesystem paths through arbitrary file serving.
When evidence is gitignored, make the dashboard's included figures/data
portable and cite provenance; never silently assume local results are present.

## Validation

- Automated checks cover new routes, navigation, preserved shop routes and
  evidence labels; existing shop tests must continue to pass where their
  dependencies are available.
- Verify diagrams against actual schema and controller code, and verify every
  reported metric against its cited evidence.
- Browser-check desktop and narrow layouts, navigation, legibility and
  accessibility. Do not seed or mutate databases to perform the check.
- Document startup, page locations, evidence sources and any unavailable
  validation. No new benchmark collection is part of this work.
