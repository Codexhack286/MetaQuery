"""Evidence-qualified results summary diagram for the final low-overhead experiment."""
from __future__ import annotations

import argparse
from pathlib import Path

from experiments.final_attempt.analyze import summarize


def render(root: Path | None = None) -> str:
    lines = [
        "=" * 64,
        "  FINAL LOW-OVERHEAD EXPERIMENT - RESULTS SUMMARY",
        "=" * 64,
        "",
        "  Per-query/Horizon Results",
        "-" * 64,
    ]
    if root is None:
        lines.extend([
            "  No registered 3-block evidence root was supplied.",
            "  Pass --root to render verified analyzer output.",
            "",
            "  Claim: UNAVAILABLE",
            "  Gross/net values: NOT AVAILABLE",
            "",
            "  H20 and H100 are separate decisions and are not additive.",
        ])
    else:
        try:
            report = summarize(root)
        except Exception as exc:
            lines.extend([
                "  Evidence: INVALID",
                f"  Analyzer rejected evidence: {type(exc).__name__}: {exc}",
                "",
                "  Claim: UNAVAILABLE",
                "  Gross/net values: NOT AVAILABLE",
            ])
        else:
            lines.append("  Query       Horizon  Blocks   Gross(ms)  Net Dep(ms)")
            lines.append("-" * 64)
            for row in report["results"]:
                gross = row["gross_saving_ms"]
                net = row["net_deployment_ms"]
                gross_text = "N/A" if gross is None else f"{gross:.1f}"
                net_text = "N/A" if net is None else f"{net:.1f}"
                lines.append(
                    f"  {row['query_id']:<15} {row['horizon']:>8} "
                    f"{row['blocks']:>7} {gross_text:>10} {net_text:>12}"
                )
            lines.extend([
                "-" * 64,
                f"  Claim: {report['claim']['cost_complete_improvement']}",
                f"  Analyzer status: {report['status'].upper()}",
                "  Scope: per query/horizon only; H20 and H100 not additive",
            ])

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