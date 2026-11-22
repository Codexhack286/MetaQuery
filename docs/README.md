# MetaQuery documentation

**Current as of 2026-11-21.** Start here rather than combining historical plans.

| Guide | Purpose |
|---|---|
| [Research context](research_context.md) | Current conclusions, decision/cost model, claim boundaries, related work and optional next steps |
| [Experiments](experiments.md) | Canonical results, protocol differences, benchmark availability and reproducibility |
| [Architecture](architecture.md) | What the current code implements, safety boundaries and known runtime limitations |
| [Architecture, evidence, and future opportunity](MetaQuery_Architecture_Evidence_and_Future_Opportunity.md) | Detailed architecture/evidence synthesis and a claim-bounded roadmap |
| [Setup](setup.md) | Frontend, Docker, tests, optional controller and operational warnings |
| [Research log](research_log.md) | Preserved chronological evidence; earlier statuses are historical |

## Reading rules

- The latest result is **not** broad superiority over native PostgreSQL.
- Query-level latency savings and full-search net profitability are separate.
- A+B produced a negative full-cost result; Plan D's complete v2 pilot lacked
  positive action diversity, so no learned gate was fitted.
- Official JOB is loaded in isolated databases. Its native-only diagnostic
  completed112queries with one timeout; no candidate comparison has run yet.
- Older `ML READY` counters and gross sweep `promoted` flags are not current
  permission to train a profitability model.
- `experiments/results/` contains gitignored local evidence, not source files.
  A fresh clone will not contain those artifacts.
- [Archived source documents](archive/README.md) preserve all text merged into
  the current guides. Old paths are compatibility pointers.
- `superpowers/specs/` and `superpowers/plans/` are dated design/execution
  records, not a queue of approved future work. Executed experiments remain
  frozen even when a later protocol is introduced.

## Original proposals

[Course proposal](dbms_EL_idea.md) and [original project review](../prd.md)
remain available for intent and literature history. Their proposed features,
timelines and publication expectations must not be presented as completed work.

No repository-wide folder restructure accompanies this documentation pass.
