# Research Context: AdaptiveDB and Risk-Aware Query Optimization

> Archived source snapshot, 2026-11-20. Historical claims and recommendations
> below are not current status. See [consolidated research context](../../research_context.md).

Read this before implementing anything novel in the AdaptiveDB pipeline. It exists so
an agent working on this codebase doesn't reinvent solved problems, doesn't repeat
known failure modes from the literature, and knows where the actual open ground is.

## What this project is, in one sentence

AdaptiveDB is an external, asynchronous meta-optimizer for PostgreSQL: it doesn't try
to out-predict the query optimizer's plan choice, it decides *whether searching for a
better plan is worth the cost*, then validates candidates safely before promoting them.

## Directly relevant prior work

| Work | Core idea | Relevant limitation / pitfall |
|---|---|---|
| **Bao** (Marcus et al., VLDB 2021) | Steers the existing optimizer via a small set of coarse-grained hints, learned with Thompson sampling — doesn't replace the optimizer. | Doesn't reason about *whether* to search at all; assumes every query is worth steering. Closest architectural relative to AdaptiveDB's candidate-search stage. |
| **OtterTune** (Van Aken et al., SIGMOD 2017) | Maps a new workload to prior tuning sessions to recommend knob settings. | Targets instance-wide configuration, not per-query-pattern candidates; relies on having a corpus of prior sessions. |
| **Pavlo et al.**, "Self-Driving Database Management Systems" (CIDR 2017) + follow-ups | Architectural vision for a control loop that observes, decides, and acts autonomously. | Vision paper, not an evaluated system — useful for framing, not for implementation detail. |
| **DBA Bandits** (arXiv:2010.09208) | Formalizes autonomous index tuning as a bandit problem with explicit safety guarantees. | Closest thing in the literature to AdaptiveDB's promotion/rollback safety framing — read closely before designing any bandit-style candidate selection. |
| **CherryPick** (Alipourfard et al., NSDI 2017) | Bayesian optimization for cloud configuration search under a search-cost budget, with explicit stopping criteria under noisy measurement. | Domain is cloud VM sizing, not query plans, but the "is more search worth the noise and cost" formalism maps directly onto AdaptiveDB's opportunity gate. |
| **Tuneful** (arXiv:2001.08002) | Online, significance-aware configuration tuning — prunes insignificant parameters first to converge faster than CherryPick. | Suggests AdaptiveDB's candidate space could be pruned by parameter significance rather than a fixed bounded set. |
| **Lero** (Zhu et al., VLDB 2023) | Learns to *rank* candidate plans on top of PostgreSQL's native optimizer instead of replacing it. | Still plan-quality-focused, not cost-of-search-focused — doesn't solve AdaptiveDB's core question. |
| **AutoSteer** (VLDB 2023) | Extends Bao-style steering across multiple engines with automated hint-set discovery. | Relevant if candidate generation is ever automated instead of hand-specified; hint interfaces are engine- and version-specific. |
| **Lehmann et al.**, "Is Your Learned Query Optimizer Behaving As You Expect?" (VLDB 2024) | Rigorous re-evaluation showing native PostgreSQL frequently outperforms published learned optimizers depending on train/test split. | **Read this before claiming any ML component beats PostgreSQL.** It's the standing skeptic's baseline for this entire subfield — assume reviewers have read it. |

## Known failure modes in this literature — do not repeat these

- **Train/test workload leakage.** Learned-optimizer papers have been shown to overstate
  gains when evaluation queries resemble training queries too closely (Lehmann et al.).
  Any ML opportunity-ranking model added later needs a held-out query template split,
  not just a held-out data split.
- **Claiming wins from planner-cost estimates alone.** Estimated cost is not measured
  cost. AdaptiveDB already enforces measured validation before promotion — do not weaken
  this under time pressure to produce a "result" faster.
- **Ignoring search/validation cost when reporting speedup.** A candidate that's faster
  per-execution can still be a net loss once validation overhead and search frequency are
  accounted for. Every reported result needs net benefit, not just per-execution latency.
- **Hint interfaces are version-fragile.** GUC names and behavior (`enable_hashjoin`,
  memory-setting quoting rules, etc.) can change across PostgreSQL major versions. Don't
  hardcode assumptions that only hold for the currently-installed version without a
  version check or a comment noting the dependency.
- **Small-n, single-trial results overstate confidence.** Anything reported as a
  promotion or a regression needs multiple trials with variance reported, not a point
  estimate. Treat n=1 or n=3 results as "worth investigating further," never as evidence.
- **Reusable shadow connections can leak session state across candidate evaluations**
  (`SET` persisting after a transaction). Use `SET LOCAL` for shadow/candidate evaluation
  and reserve session-level `SET` for actual promotion — this project already learned this
  once; don't regress it.
- **Correctness checks scoped to read-only queries do not generalize to writes.**
  Extending validation to mutating queries needs explicit handling of transaction
  semantics and side effects, not just a bigger hash check.

## What's actually still open here (where to spend effort)

- **Formalizing "is searching worth it" as an explicit decision problem** — most of the
  literature optimizes plan selection or knob values; the search-cost decision itself is
  comparatively underexplored. This is AdaptiveDB's most defensible point of novelty.
  When adding any feature, ask whether it strengthens this decision layer specifically,
  not just the candidate search or the plan quality.
- **Systematically characterizing "planner-cost false negatives"** — cases where a
  structurally different plan is estimated worse but measured better. This project has
  already found instances of this; a controlled, repeatable benchmark suite for
  triggering them (rather than one-off discoveries) would be a genuine contribution.
- **Bandit-style candidate selection with the existing safety net intact** — DBA Bandits
  and Bao both suggest replacing the fixed heuristic gate with a bandit formulation, but
  only if the shadow-validation and rollback machinery stays as strict as it is now.
  A more exploratory selection policy is a plausible upgrade to the *search* stage; it is
  not license to loosen the *promotion* criteria.

## What to avoid

- Don't chase direct ML plan-cost prediction — it's the most crowded part of this
  literature and Lehmann et al. show it frequently loses to PostgreSQL's own optimizer on
  fair evaluation. If ML is added, scope it to ranking "worth validating or not," not to
  predicting the winning plan.
- Don't loosen promotion thresholds, reduce trial counts, or drop the correctness check to
  produce a positive result faster. A rejected candidate with honest negative evidence is
  more useful to this project than an unjustified promotion.
- Don't generalize any result beyond the tested PostgreSQL version, hardware, and workload
  without saying so explicitly in code comments or logs — this project's own log already
  flags synthetic-workload generalization as unproven; don't let implementation claims get
  ahead of that.
