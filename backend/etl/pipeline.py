"""Streaming ETL pipeline: ingests raw NYC Taxi train.zip or train.csv into SQLite."""

import csv
from datetime import datetime, timezone
import io
import json
from pathlib import Path
from typing import Dict, Iterator, Optional
import zipfile

from backend.config import CLEANING_REPORT_PATH, DEFAULT_DB_PATH, EXCLUDED_LOG_PATH, LOGS_DIR
from backend.db import get_connection, init_database
from backend.etl.cleaner import clean_record

INSERT_TRIP_SQL = """
INSERT OR IGNORE INTO trips (
    trip_id, vendor_id, pickup_zone_id, dropoff_zone_id, time_slot_id,
    pickup_datetime, dropoff_datetime, passenger_count,
    pickup_lat, pickup_lon, dropoff_lat, dropoff_lon,
    store_and_fwd_flag, trip_duration_sec,
    distance_km, avg_speed_kmh, sec_per_km, estimated_fare_usd
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""


def _iter_csv_rows(source_path: Path) -> Iterator[Dict[str, str]]:
    """Yield DictReader rows from either a .csv file or a .zip archive containing a CSV."""
    if source_path.suffix.lower() == ".zip":
        with zipfile.ZipFile(source_path, "r") as zf:
            csv_members = [
                name for name in zf.namelist()
                if name.lower().endswith(".csv") and not name.startswith("__MACOSX")
            ]
            if not csv_members:
                raise FileNotFoundError(f"No .csv file found inside {source_path}")
            with zf.open(csv_members[0], "r") as raw_stream:
                text_stream = io.TextIOWrapper(raw_stream, encoding="utf-8", newline="")
                reader = csv.DictReader(text_stream)
                for row in reader:
                    yield row
    else:
        with source_path.open("r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                yield row


def run_etl(
    source_path: Path,
    db_path: Optional[Path] = None,
    limit: Optional[int] = None,
    batch_size: int = 10000,
    max_logged_exclusions: int = 25000,
    reset_trips: bool = True,
) -> Dict[str, object]:
    """Execute the full Extract -> Clean -> Enrich -> Load pipeline.

    Args:
        source_path: Path to train.zip or train.csv.
        db_path: Target SQLite database path (defaults to database/nyc_taxi.db).
        limit: Optional maximum number of raw rows to read (for fast dev runs).
        batch_size: Rows per SQLite transaction batch.
        max_logged_exclusions: Cap on detailed lines written to excluded_records.jsonl.
        reset_trips: If True, clears existing trips before loading.

    Returns:
        Summary dictionary with row counts and exclusion breakdown.
    """
    source_path = Path(source_path)
    if not source_path.exists():
        raise FileNotFoundError(f"Dataset file not found: {source_path}")

    started_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    target_db = init_database(db_path=db_path, reset_trips=reset_trips)
    LOGS_DIR.mkdir(parents=True, exist_ok=True)

    seen_ids = set()
    exclusion_counts: Dict[str, int] = {}
    total_rows = 0
    valid_rows = 0
    excluded_rows = 0
    logged_exclusions = 0
    batch = []

    conn = get_connection(target_db)
    # Speed up bulk loading while maintaining integrity
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA journal_mode = WAL;")

    try:
        with EXCLUDED_LOG_PATH.open("w", encoding="utf-8") as exc_log:
            for row_idx, raw_row in enumerate(_iter_csv_rows(source_path), start=1):
                if limit is not None and total_rows >= limit:
                    break
                total_rows += 1

                cleaned, reason = clean_record(raw_row, seen_ids)
                if cleaned is not None:
                    batch.append(cleaned)
                    valid_rows += 1
                    if len(batch) >= batch_size:
                        conn.executemany(INSERT_TRIP_SQL, batch)
                        conn.commit()
                        batch.clear()
                else:
                    excluded_rows += 1
                    reason_key = reason or "unknown_error"
                    exclusion_counts[reason_key] = exclusion_counts.get(reason_key, 0) + 1
                    if logged_exclusions < max_logged_exclusions:
                        log_entry = {
                            "row_number": row_idx,
                            "trip_id": raw_row.get("id", ""),
                            "reason": reason_key,
                            "pickup_datetime": raw_row.get("pickup_datetime", ""),
                            "trip_duration": raw_row.get("trip_duration", ""),
                            "passenger_count": raw_row.get("passenger_count", ""),
                        }
                        exc_log.write(json.dumps(log_entry) + "\n")
                        logged_exclusions += 1

            if batch:
                conn.executemany(INSERT_TRIP_SQL, batch)
                conn.commit()
                batch.clear()

        completed_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        summary = {
            "started_at": started_at,
            "completed_at": completed_at,
            "source_file": str(source_path.name),
            "total_rows": total_rows,
            "valid_rows": valid_rows,
            "excluded_rows": excluded_rows,
            "retention_rate_pct": round((valid_rows / total_rows) * 100.0, 2) if total_rows else 0.0,
            "exclusions_by_reason": exclusion_counts,
            "excluded_log_file": str(EXCLUDED_LOG_PATH),
        }

        conn.execute(
            "INSERT INTO etl_runs "
            "(started_at, completed_at, source_file, total_rows, valid_rows, excluded_rows, summary_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                started_at,
                completed_at,
                str(source_path.name),
                total_rows,
                valid_rows,
                excluded_rows,
                json.dumps(summary),
            ),
        )
        conn.commit()
    finally:
        conn.close()

    CLEANING_REPORT_PATH.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary
