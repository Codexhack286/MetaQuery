"""Main experiment runner — orchestrates baselines + AdaptiveDB across a benchmark."""
from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

import mlflow
import yaml

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def load_config(config_path: Path) -> dict:
    with open(config_path) as f:
        return yaml.safe_load(f)


def summarize_results(results_dir: Path, runs: int) -> dict:
    """Build comparable aggregate metrics from the experiment result files."""
    native = json.loads((results_dir / "native_baseline.json").read_text())
    summary = {
        "native": {
            "total_query_time_ms": sum(sum(row["latencies_ms"]) for row in native),
            "total_queries": len(native) * runs,
        }
    }
    native_total = summary["native"]["total_query_time_ms"]

    static_path = results_dir / "static_threshold.json"
    if static_path.exists():
        static = json.loads(static_path.read_text())
        static_total = sum(sum(row["latencies_ms"]) for row in static)
        static_overhead = sum(row.get("decision_overhead_ms", 0.0) for row in static)
        summary["static_threshold"] = {
            "total_query_time_ms": static_total,
            "optimization_overhead_ms": static_overhead,
            "net_speedup": (native_total - static_total - static_overhead) / max(native_total, 1e-9),
            "hinted_queries": sum(row["hint_applied"] for row in static),
        }

    adaptive_path = results_dir / "heuristic_adaptive.json"
    if adaptive_path.exists():
        adaptive = json.loads(adaptive_path.read_text())
        adaptive_rows = adaptive["queries"]
        adaptive_total = sum(sum(row["latencies_ms"]) for row in adaptive_rows)
        overhead = adaptive["total_validation_overhead_ms"]
        summary["heuristic_adaptive"] = {
            "total_query_time_ms": adaptive_total,
            "optimization_overhead_ms": overhead,
            "end_to_end_time_ms": adaptive_total + overhead,
            "net_speedup": (native_total - adaptive_total - overhead) / max(native_total, 1e-9),
            "gated_queries": sum(row["gated"] for row in adaptive_rows),
            "promotions": sum(row["promoted"] for row in adaptive_rows),
        }

    return summary


def run_experiment(config_path: Path) -> None:
    cfg = load_config(config_path)
    exp_name = cfg.get("name", "experiment")
    results_dir = Path(cfg["output"]["results_dir"])
    results_dir.mkdir(parents=True, exist_ok=True)

    tracking_db = Path(cfg["output"].get("mlflow_tracking_db", "mlruns/mlflow.db")).resolve()
    tracking_db.parent.mkdir(parents=True, exist_ok=True)
    mlflow.set_tracking_uri(f"sqlite:///{tracking_db.as_posix()}")
    mlflow.set_experiment(cfg["output"].get("mlflow_experiment", exp_name))

    with mlflow.start_run(run_name=exp_name):
        mlflow.log_params({
            "gate_mode": cfg["controller"]["gate_mode"],
            "benchmark": cfg["benchmark"]["name"],
            "gate_latency_threshold_ms": cfg["controller"]["gate_latency_threshold_ms"],
            "min_net_benefit_ratio": cfg["controller"]["min_net_benefit_ratio"],
        })

        # Run baselines
        from experiments.baselines.heuristic_adaptive import run_heuristic_adaptive
        from experiments.baselines.native_postgres import run_native_baseline
        from experiments.baselines.static_threshold import run_static_threshold

        query_dir = Path(cfg["benchmark"]["query_dir"])
        sample_file = query_dir / "sample.json"

        if "native_postgres" in cfg.get("baselines", []):
            logger.info("Running native PostgreSQL baseline...")
            out = results_dir / "native_baseline.json"
            run_native_baseline(
                dsn=cfg["postgres"]["dsn"],
                query_file=sample_file,
                output_file=out,
                runs=cfg["workload"]["runs_per_query"],
                warmup_runs=cfg["workload"].get("warmup_runs", 0),
            )
            mlflow.log_artifact(str(out))

        if "static_threshold" in cfg.get("baselines", []):
            logger.info("Running static threshold baseline...")
            out = results_dir / "static_threshold.json"
            run_static_threshold(
                dsn=cfg["postgres"]["dsn"],
                query_file=sample_file,
                output_file=out,
                runs=cfg["workload"]["runs_per_query"],
                warmup_runs=cfg["workload"].get("warmup_runs", 0),
            )
            mlflow.log_artifact(str(out))

        if "heuristic_adaptive" in cfg.get("baselines", []):
            logger.info("Running heuristic AdaptiveDB experiment...")
            out = results_dir / "heuristic_adaptive.json"
            run_heuristic_adaptive(
                dsn=cfg["postgres"]["dsn"],
                shadow_dsn=cfg["postgres"]["shadow_dsn"],
                query_file=sample_file,
                output_file=out,
                runs=cfg["workload"]["runs_per_query"],
                latency_threshold_ms=cfg["controller"]["gate_latency_threshold_ms"],
                frequency_threshold=cfg["controller"]["gate_frequency_threshold"],
                min_net_benefit_ratio=cfg["controller"]["min_net_benefit_ratio"],
                min_expected_savings_ms=cfg["controller"].get("min_expected_savings_ms", 50.0),
                warmup_runs=cfg["workload"].get("warmup_runs", 0),
            )
            mlflow.log_artifact(str(out))

        summary = summarize_results(results_dir, cfg["workload"]["runs_per_query"])
        summary_path = results_dir / "summary.json"
        summary_path.write_text(json.dumps(summary, indent=2))
        mlflow.log_artifact(str(summary_path))

        logger.info(
            "Experiment '%s' complete. Results at %s", exp_name, results_dir
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="AdaptiveDB Experiment Runner")
    parser.add_argument(
        "--config", type=Path, default=Path("experiments/configs/baseline.yaml")
    )
    args = parser.parse_args()
    run_experiment(args.config)
