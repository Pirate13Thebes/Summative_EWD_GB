#!/usr/bin/env python3
"""CLI tool to clean and load the raw NYC Taxi train.zip / train.csv dataset into SQLite."""

import argparse
import json
from pathlib import Path
import sys
import time

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from backend.config import DEFAULT_DB_PATH
from backend.etl.pipeline import run_etl


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Clean and load raw NYC Taxi Trip dataset (train.zip or train.csv) into SQLite."
    )
    parser.add_argument(
        "--input",
        "-i",
        type=Path,
        required=True,
        help="Path to raw train.zip or train.csv",
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=DEFAULT_DB_PATH,
        help=f"Output SQLite database path (default: {DEFAULT_DB_PATH})",
    )
    parser.add_argument(
        "--limit",
        "-n",
        type=int,
        default=None,
        help="Optional max number of raw rows to process (omit for full dataset)",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=10000,
        help="SQLite insert batch size (default: 10000)",
    )
    args = parser.parse_args()

    print(f"[ETL] Starting ingestion from {args.input} -> {args.db}")
    t0 = time.perf_counter()
    summary = run_etl(
        source_path=args.input,
        db_path=args.db,
        limit=args.limit,
        batch_size=args.batch_size,
        reset_trips=True,
    )
    elapsed = time.perf_counter() - t0
    print(f"[ETL] Completed in {elapsed:.2f}s")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
