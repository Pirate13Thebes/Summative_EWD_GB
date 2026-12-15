-- NYC Urban Mobility Analytics - Normalized Relational Schema (3NF)
-- Database: SQLite 3 (with Foreign Key enforcement enabled)

PRAGMA foreign_keys = ON;

-- 1. Vendors dimension table
CREATE TABLE IF NOT EXISTS vendors (
    vendor_id   INTEGER PRIMARY KEY,
    vendor_name TEXT NOT NULL UNIQUE,
    description TEXT
);

-- 2. Spatial Zones dimension table (NYC Boroughs & Key Hubs)
CREATE TABLE IF NOT EXISTS zones (
    zone_id     INTEGER PRIMARY KEY,
    zone_name   TEXT NOT NULL UNIQUE,
    borough     TEXT NOT NULL,
    center_lat  REAL NOT NULL,
    center_lon  REAL NOT NULL
);

-- 3. Temporal Slots dimension table (Hour x Day-of-Week = 168 canonical slots)
CREATE TABLE IF NOT EXISTS time_slots (
    time_slot_id INTEGER PRIMARY KEY,
    hour_of_day  INTEGER NOT NULL CHECK (hour_of_day BETWEEN 0 AND 23),
    day_of_week  INTEGER NOT NULL CHECK (day_of_week BETWEEN 0 AND 6), -- 0=Monday .. 6=Sunday
    is_weekend   INTEGER NOT NULL CHECK (is_weekend IN (0, 1)),
    period_label TEXT NOT NULL CHECK (
        period_label IN ('Late Night', 'Morning Rush', 'Midday', 'Evening Rush', 'Night')
    ),
    UNIQUE(hour_of_day, day_of_week)
);

-- 4. Fact table: Cleaned & Enriched Taxi Trips
CREATE TABLE IF NOT EXISTS trips (
    trip_id            TEXT PRIMARY KEY,
    vendor_id          INTEGER NOT NULL,
    pickup_zone_id     INTEGER NOT NULL,
    dropoff_zone_id    INTEGER NOT NULL,
    time_slot_id       INTEGER NOT NULL,
    pickup_datetime    TEXT NOT NULL,     -- ISO-8601 UTC/local string: YYYY-MM-DD HH:MM:SS
    dropoff_datetime   TEXT NOT NULL,
    passenger_count    INTEGER NOT NULL CHECK (passenger_count BETWEEN 1 AND 6),
    pickup_lat         REAL NOT NULL,
    pickup_lon         REAL NOT NULL,
    dropoff_lat        REAL NOT NULL,
    dropoff_lon        REAL NOT NULL,
    store_and_fwd_flag TEXT NOT NULL CHECK (store_and_fwd_flag IN ('Y', 'N')),
    trip_duration_sec  INTEGER NOT NULL CHECK (trip_duration_sec > 0),
    -- Derived analytical features
    distance_km        REAL NOT NULL CHECK (distance_km > 0),
    avg_speed_kmh      REAL NOT NULL CHECK (avg_speed_kmh > 0),
    sec_per_km         REAL NOT NULL CHECK (sec_per_km > 0),
    estimated_fare_usd REAL NOT NULL CHECK (estimated_fare_usd >= 2.50),

    FOREIGN KEY (vendor_id)       REFERENCES vendors(vendor_id),
    FOREIGN KEY (pickup_zone_id)  REFERENCES zones(zone_id),
    FOREIGN KEY (dropoff_zone_id) REFERENCES zones(zone_id),
    FOREIGN KEY (time_slot_id)    REFERENCES time_slots(time_slot_id)
);

-- 5. ETL Audit & Data Quality Transparency table
CREATE TABLE IF NOT EXISTS etl_runs (
    run_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at    TEXT NOT NULL,
    completed_at  TEXT NOT NULL,
    source_file   TEXT NOT NULL,
    total_rows    INTEGER NOT NULL,
    valid_rows    INTEGER NOT NULL,
    excluded_rows INTEGER NOT NULL,
    summary_json  TEXT NOT NULL
);

-- Performance Indexes for Analytical & Dashboard Queries
CREATE INDEX IF NOT EXISTS idx_trips_pickup_datetime ON trips(pickup_datetime);
CREATE INDEX IF NOT EXISTS idx_trips_time_slot       ON trips(time_slot_id);
CREATE INDEX IF NOT EXISTS idx_trips_pickup_zone     ON trips(pickup_zone_id);
CREATE INDEX IF NOT EXISTS idx_trips_dropoff_zone    ON trips(dropoff_zone_id);
CREATE INDEX IF NOT EXISTS idx_trips_corridor        ON trips(pickup_zone_id, dropoff_zone_id);
CREATE INDEX IF NOT EXISTS idx_trips_speed_dist      ON trips(avg_speed_kmh, distance_km);
CREATE INDEX IF NOT EXISTS idx_trips_duration        ON trips(trip_duration_sec);
CREATE INDEX IF NOT EXISTS idx_trips_vendor_pax      ON trips(vendor_id, passenger_count);
CREATE INDEX IF NOT EXISTS idx_trips_fare            ON trips(estimated_fare_usd);
