"""Full-cost prefix accounting; uncertainty resamples process blocks only."""
import argparse
import csv
import json
import random
from pathlib import Path
from statistics import mean

from .models import realized_net_ms


def summarize_data(data: dict, horizons: list[int]) -> list[dict]:
    summaries = []
    for query in data["queries"]:
        if any(not s["correct"] for samples in query["execution"].values() for s in samples):
            raise ValueError("failed execution: cannot report profitability")
        native = [s["wall_ms"] for s in query["execution"]["native"]]
        totals = {}
        for method, decision in query["methods"].items():
            times = [s["wall_ms"] for s in query["execution"][method]]
            cost = decision["optimization_wall_ms"]
            break_even = next((h for h in range(1, len(native) + 1)
                               if realized_net_ms(native, times, cost, h) >= 0), None)
            for horizon in horizons:
                net = realized_net_ms(native, times, cost, horizon)
                totals[method, horizon] = cost + sum(times[:horizon])
                summaries.append({
                    "query_id": query["query_id"], "method": method, "horizon": horizon,
                    "native_ms": sum(native[:horizon]), "total_ms": totals[method, horizon],
                    "optimization_ms": cost, "gross_saving_ms": net + cost,
                    "realized_net_ms": net,
                    "net_pct_native": 100 * net / sum(native[:horizon]),
                    "break_even_repetitions": break_even if method != "native" else None,
                    "selected": decision["selected"],
                    "validation_pairs": sum(len(s) for s in decision["discovery"].values())
                                        + len(decision["confirmation"]),
                    "confirmation_rejected": decision["shortlisted"] is not None
                                             and decision["selected"] is None,
                    "primary_regression": decision["selected"] is not None and net + cost < 0,
                    "fixed10_reference_selected": query["methods"].get("fixed10", {}).get("selected"),
                })
        for row in summaries:
            if row["query_id"] != query["query_id"]:
                continue
            static = totals.get(("static-fixed3", row["horizon"]))
            row["net_vs_static_ms"] = static - row["total_ms"] if static is not None else None
            row["net_pct_static"] = 100 * row["net_vs_static_ms"] / static if static else None
    return summaries


def block_interval(values: list[float]) -> list[float]:
    rng = random.Random(42)
    estimates = sorted(mean(rng.choices(values, k=len(values))) for _ in range(10_000))
    return [estimates[250], estimates[9749]]


def summarize_run(run_dir: Path) -> dict:
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    data = json.loads((run_dir / "results.json").read_text(encoding="utf-8"))
    if data["status"] != "complete":
        raise ValueError("run incomplete")
    expected_queries = [q["query_id"] for q in manifest.get("fixtures", [])]
    if sorted(q["query_id"] for q in data["queries"]) != sorted(expected_queries):
        raise ValueError("query matrix differs from manifest")
    for query in data["queries"]:
        expected_methods = sorted(manifest["config"]["methods"])
        if sorted(query["methods"]) != expected_methods or sorted(query["execution"]) != expected_methods:
            raise ValueError("method matrix differs from manifest")
        if any(len(samples) != max(manifest["config"]["horizons"])
               for samples in query["execution"].values()):
            raise ValueError("execution matrix is incomplete")
    return {"run": str(run_dir), "seed": manifest["config"]["seed"],
            "protocol": manifest["protocol_sha256"], "purpose": manifest["config"]["purpose"],
            "rows": summarize_data(data, manifest["config"]["horizons"])}


def analyze_runs(runs: Path, output: Path) -> dict:
    blocks, excluded = [], []
    for result in sorted(runs.glob("*/results.json")):
        try:
            block = summarize_run(result.parent)
            if block["purpose"] == "smoke":
                excluded.append({"path": str(result.parent), "reason": "smoke"})
                continue
            if any(b["seed"] == block["seed"] for b in blocks):
                raise RuntimeError("duplicate block seed")
            if blocks and blocks[0]["protocol"] != block["protocol"]:
                raise RuntimeError("incompatible frozen protocol")
            blocks.append(block)
        except RuntimeError as exc:
            raise ValueError(str(exc)) from exc
        except (ValueError, KeyError, FileNotFoundError) as exc:
            excluded.append({"path": str(result.parent), "reason": str(exc)})
    if not blocks:
        raise ValueError("no complete runs")
    if not any(b["rows"] for b in blocks):
        raise ValueError("no query rows")
    output.mkdir(parents=True, exist_ok=False)
    rows = []
    for block in blocks:
        for row in block["rows"]:
            rows.append({**row, "seed": block["seed"]})
    comparisons = []
    queries = sorted({r["query_id"] for r in rows}) + ["__equal_query_mix__"]
    for query_id in queries:
        for horizon in sorted({r["horizon"] for r in rows}):
            for method in sorted({r["method"] for r in rows}):
                references = ["native", "static-fixed3"]
                if method == "budgeted":
                    references += ["fixed3", "fixed10"]
                for reference in references:
                    if method == reference:
                        continue
                    deltas = []
                    for block in blocks:
                        relevant = [r for r in block["rows"] if r["horizon"] == horizon
                                    and (query_id == "__equal_query_mix__" or r["query_id"] == query_id)]
                        methods = {r["method"] for r in relevant}
                        if method not in methods or reference not in methods:
                            continue
                        totals = {m: sum(r["total_ms"] for r in relevant if r["method"] == m)
                                  for m in (method, reference)}
                        deltas.append(totals[reference] - totals[method])
                    if deltas:
                        comparisons.append({"query_id": query_id, "horizon": horizon,
                            "method": method, "reference": reference, "blocks": len(deltas),
                            "mean_net_advantage_ms": mean(deltas),
                            "ci95_exploratory_ms": block_interval(deltas),
                            "positive_blocks": sum(v > 0 for v in deltas)})
    report = {"blocks": len(blocks), "excluded": excluded, "per_block": rows,
              "comparisons": comparisons,
              "caveat": "Exploratory block bootstrap; horizons share execution prefixes. No novelty or production-throughput claim."}
    (output / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    with (output / "per-block.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    for row in comparisons:
        if row["query_id"] == "__equal_query_mix__":
            print(f"H={row['horizon']} {row['method']} vs {row['reference']}: "
                  f"{row['mean_net_advantage_ms']:.1f}ms "
                  f"CI={row['ci95_exploratory_ms']} positive={row['positive_blocks']}/{row['blocks']}")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    analyze_runs(args.runs, args.output)


if __name__ == "__main__":
    main()
