"""Architecture diagram for the final low-overhead adaptation experiment."""
from __future__ import annotations

import argparse
from pathlib import Path


def render() -> str:
    lines = [
        "=" * 64,
        "  FINAL LOW-OVERHEAD ADAPTATION EXPERIMENT - ARCHITECTURE",
        "=" * 64,
        "",
        "  Research Dashboard",
        "  (/)                (/shop)     (/architecture)",
        "    |                  |            |",
        "    +------------------+------------+",
        "                 Research API (/research)",
        "                   |",
        "                   v",
        "  Protocol Layer",
        "  protocol.py  ----> 3 queries x 2 horizons x 3 seeds",
        "  - join_selective, join_broad, join_range",
        "  - HORIZONS=(20,100)  SEEDS=(52,53,54)",
        "  - source_hashes() frozen at collection",
        "                   |",
        "                   v",
        "  Block Runner",
        "  runner.py  ----> 3 blocks (seeds 52-54)",
        "  - Preflight: endpoint/index/settings validation",
        "  - Opportunity: 5000ms watchdog, choose challenger",
        "  - Evaluation: 120s watchdog, balanced native/policy pairs",
        "  - Source freeze: no edits during collection",
        "                   |",
        "                   v",
        "  Supervisor",
        "  supervisor.py  ----> Deadline + quiescence checks",
        "  - Tagged-session cleanup (mqch_*)",
        "  - Smoke: unpooled shortened runs",
        "  - nonpositive_full_cost censoring",
        "                   |",
        "                   v",
        "  Persistent Worker",
        "  worker.py  ----> One connection per query/horizon",
        "  - Read-only primary connection",
        "  - Opportunity and evaluation sessions",
        "  - 3000ms SQL timeout; 5000ms opportunity watchdog",
        "  - Append-only fsynced journal",
        "                   |",
        "                   v",
        "  Offline Analyzer",
        "  analyze.py  ----> Journal verification + cost report",
        "  - Source/fixture hash validation",
        "  - Missing/changed/tampered evidence is censored",
        "  - Per-query/horizon gross and deployment-net results",
        "                   |",
        "                   v",
        "  Results Root",
        "  experiments/results/final-attempt/",
        "  - 3 block journals; source hashes; raw evidence",
        "  - No registered result exists until collection is complete",
        "",
        "  Key Constants:",
        "  - OPPORTUNITY_MS=5000  STATEMENT_MS=3000",
        "  - EVALUATION_MS=120000",
        "  - HORIZONS=(20,100)  SEEDS=(52,53,54)",
        "",
        "=" * 64,
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Optional text file destination")
    args = parser.parse_args()
    text = render()
    print(text)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())