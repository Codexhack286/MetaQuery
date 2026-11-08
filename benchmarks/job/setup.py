"""Validate or document loading the official Join Order Benchmark dataset.

The canonical JOB data is distributed by the benchmark authors as ``imdb.tgz``.
This project intentionally does not commit or silently download that large
external dataset. Download and load it using the documented commands, then run
``experiments/job_sweep.py`` against the shadow database.
"""
from __future__ import annotations

import argparse
from pathlib import Path

DATA_URL = "http://event.cwi.nl/da/job/imdb.tgz"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path("benchmarks/job/imdb"),
        help="Directory containing the extracted official JOB CSV/GZ files",
    )
    parser.add_argument("--check", action="store_true", help="Only check the data directory")
    args = parser.parse_args()

    files = list(args.data_dir.glob("*.csv")) + list(args.data_dir.glob("*.csv.gz"))
    if args.check and not files:
        raise SystemExit(
            f"No JOB data found in {args.data_dir}. Download {DATA_URL}, "
            "extract it there, and load it into PostgreSQL before sweeping."
        )
    if files:
        print(f"Found {len(files)} JOB data files in {args.data_dir}.")
    else:
        print(
            "JOB data is not installed. Download the canonical archive from:\n"
            f"  {DATA_URL}\n"
            "Then load its tables into PostgreSQL using the official schema/import "
            "instructions before running experiments/job_sweep.py."
        )


if __name__ == "__main__":
    main()
