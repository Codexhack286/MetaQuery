"""Phase 1: feature-signal check on frozen traces (offline, no Docker).

Scores pre-validation features vs the promoted label using mutual
information and univariate ROC AUC, overall and per workload family.
Promoted rows derive from measured outcomes, so only pre-validation
features are eligible — anything touching measured_ms/rows/hash at
decision time would be leakage (measured_* are reported for context).

Usage:
    uv run python experiments/analyze_traces.py [--traces PATH] [--out PATH]
"""
from __future__ import annotations

import argparse
import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.feature_selection import mutual_info_classif
from sklearn.metrics import roc_auc_score

JOIN_CANDIDATES = {"hash_only", "merge_only", "nested_only"}
SCAN_CANDIDATES = {"index_only", "bitmap_only", "seq_only"}


def load_rows(traces: Path) -> pd.DataFrame:
    rows = [json.loads(line) for line in traces.read_text().splitlines() if line.strip()]
    df = pd.DataFrame(rows)
    df["family"] = df["query_template"].str.split(":").str[0]
    df["candidate_kind"] = np.where(
        df["candidate"].isin(JOIN_CANDIDATES),
        "join",
        np.where(df["candidate"].isin(SCAN_CANDIDATES), "scan", "other"),
    )
    df["log_est_cost"] = np.log10(df["est_cost"].clip(lower=1.0))
    df["log_measured_ms"] = np.log10(df["measured_ms"].clip(lower=0.01))
    df["is_nested"] = (df["candidate"] == "nested_only").astype(int)
    df["is_default"] = (df["candidate"] == "default").astype(int)
    df["correct_int"] = df["correct"].astype(int)
    df["promoted_int"] = df["promoted"].astype(int)
    return df


PRE_FEATURES = ["log_est_cost", "is_nested", "is_default", "correct_int"]
CONTEXT_SPLITS = ["candidate_kind", "family"]


def auc_safe(y: pd.Series, s: pd.Series) -> float | None:
    if y.nunique() < 2 or s.nunique() < 2:
        return None
    try:
        return round(float(roc_auc_score(y, s)), 3)
    except ValueError:
        return None


def analyze(df: pd.DataFrame) -> dict:
    y = df["promoted_int"].to_numpy()
    report: dict = {
        "n_rows": int(len(df)),
        "n_promoted": int(y.sum()),
        "base_rate": round(float(y.mean()), 3),
        "features": {},
        "by_family": {},
    }
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        mi = mutual_info_classif(
            df[PRE_FEATURES].to_numpy(dtype=float),
            y,
            discrete_features=[False, True, True, True],
            random_state=42,
        )
    for name, score in zip(PRE_FEATURES, mi, strict=True):
        report["features"][name] = {
            "mutual_info": round(float(score), 4),
            "auc": auc_safe(df["promoted_int"], df[name]),
        }
    # measured_* reported for context only (post-validation, not eligible)
    report["context_only"] = {
        "log_measured_ms": {"auc": auc_safe(df["promoted_int"], df["log_measured_ms"])},
    }
    for fam, sub in df.groupby("family"):
        report["by_family"][str(fam)] = {
            "n": int(len(sub)),
            "promoted": int(sub["promoted_int"].sum()),
            "nested_promo_rate": (
                round(float(sub.loc[sub["candidate"] == "nested_only", "promoted_int"].mean()), 3)
                if (sub["candidate"] == "nested_only").any()
                else None
            ),
        }
    # estimated-cost direction: does cheaper estimate predict promotion?
    est = df["log_est_cost"]
    report["est_cost_direction"] = {
        "mean_log_est_promoted": round(float(est[y == 1].mean()), 3),
        "mean_log_est_rejected": round(float(est[y == 0].mean()), 3),
    }
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--traces", type=Path, default=Path(".superpowers/runs/traces-v3.jsonl"))
    parser.add_argument("--out", type=Path, default=Path("experiments/results/traces-v3-signal.json"))
    args = parser.parse_args()
    df = load_rows(args.traces)
    report = analyze(df)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
    # Leakage guardrail: fail loudly if a post-validation feature leaks into PRE_FEATURES
    post = {"measured_ms", "log_measured_ms", "rows", "hash", "net_benefit", "speedup"}
    assert not (post & set(PRE_FEATURES)), "post-validation leakage in PRE_FEATURES"


if __name__ == "__main__":
    main()
