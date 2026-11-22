"""Evidence-qualified block coverage diagram for the final low-overhead experiment."""
from __future__ import annotations

import argparse
from pathlib import Path

from experiments.final_attempt.analyze import summarize
from experiments.final_attempt.protocol import HORIZONS, QUERIES, SEEDS


def render(root: Path | None = None) -> str:
    lines = [
        "=" * 64,
        "  FINAL LOW-OVERHEAD EXPERIMENT - BLOCK COVERAGE",
        "=" * 64,
        "",
        f"  Protocol: {len(SEEDS)} blocks x {len(QUERIES) * len(HORIZONS)} identities",
        f"  Seeds: {', '.join(map(str, SEEDS))}",
        "",
    ]

    lines.extend([
        "",
        "  Registered identities:",
    ])
    for query in QUERIES:
        for horizon in HORIZONS:
            lines.append(f"  - {query:<15} H{horizon}")

    if root is None:
        lines.extend([
            "",
            "  Coverage: UNAVAILABLE",
            "  Pass --root to an existing final-attempt evidence root.",
            "  No block-complete or zero-censor claim may be inferred.",
        ])
    else:
        try:
            report = summarize(root)
        except Exception as exc:
            lines.extend([
                "",
                "  Coverage: INVALID",
                f"  Analyzer rejected evidence: {type(exc).__name__}: {exc}",
            ])
        else:
            verified_seeds = {block["seed"] for block in report["blocks"]}
            completed = sum(row["blocks"] == 3 for row in report["results"])
            lines.extend([
                "",
                f"  Coverage: {completed}/{len(report['results'])} identities complete",
                f"  Analyzer status: {report['status'].upper()}",
                f"  Censored seeds: {len(report['censored'])}",
            ])
            for seed in SEEDS:
                status = "COMPLETE" if seed in verified_seeds else "CENSORED/MISSING"
                lines.append(f"  - Block {seed}: {status}")
            for row in report["results"]:
                lines.append(
                    f"  - {row['query_id']:<15} H{row['horizon']:<3} "
                    f"{row['blocks']}/3 blocks"
                )

    lines.extend(["", "=" * 64])
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, help="Final-attempt evidence root")
    parser.add_argument("--output", type=Path, help="Optional text file destination")
    args = parser.parse_args()
    text = render(args.root)
    print(text)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())