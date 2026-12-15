"""SQLite database connection management, schema initialization, and dimension seeding."""

from pathlib import Path
import sqlite3
from typing import Optional

from backend.config import DEFAULT_DB_PATH, NYC_ZONES, SCHEMA_PATH, VENDORS


def get_period_label(hour: int) -> str:
    """Map hour of day (0-23) to a semantic urban mobility time period."""
    if 0 <= hour <= 5:
        return "Late Night"
    if 6 <= hour <= 9:
        return "Morning Rush"
    if 10 <= hour <= 15:
        return "Midday"
    if 16 <= hour <= 19:
        return "Evening Rush"
    return "Night"


def get_connection(db_path: Optional[Path] = None) -> sqlite3.Connection:
    """Open a SQLite connection with row access by column name and foreign keys enabled."""
    target = Path(db_path) if db_path is not None else DEFAULT_DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_database(db_path: Optional[Path] = None, reset_trips: bool = False) -> Path:
    """Create schema tables/indexes and seed dimension tables (vendors, zones, time_slots)."""
    target = Path(db_path) if db_path is not None else DEFAULT_DB_PATH
    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")

    conn = get_connection(target)
    try:
        conn.executescript(schema_sql)
        if reset_trips:
            conn.execute("DELETE FROM trips;")

        conn.executemany(
            "INSERT OR IGNORE INTO vendors (vendor_id, vendor_name, description) VALUES (?, ?, ?)",
            VENDORS,
        )
        conn.executemany(
            "INSERT OR IGNORE INTO zones (zone_id, zone_name, borough, center_lat, center_lon) "
            "VALUES (?, ?, ?, ?, ?)",
            NYC_ZONES,
        )

        time_slot_rows = []
        for day_of_week in range(7):
            is_weekend = 1 if day_of_week >= 5 else 0
            for hour in range(24):
                slot_id = day_of_week * 24 + hour + 1
                time_slot_rows.append(
                    (slot_id, hour, day_of_week, is_weekend, get_period_label(hour))
                )
        conn.executemany(
            "INSERT OR IGNORE INTO time_slots "
            "(time_slot_id, hour_of_day, day_of_week, is_weekend, period_label) "
            "VALUES (?, ?, ?, ?, ?)",
            time_slot_rows,
        )
        conn.commit()
    finally:
        conn.close()

    return target
