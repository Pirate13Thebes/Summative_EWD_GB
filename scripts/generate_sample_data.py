#!/usr/bin/env python3
"""Generate a realistic sample NYC Taxi CSV matching Kaggle train.zip schema (for local testing)."""

import argparse
import csv
from datetime import datetime, timedelta
from pathlib import Path
import random
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from backend.config import DATA_DIR, NYC_ZONES
from backend.etl.cleaner import haversine_km

HEADERS = [
    "id",
    "vendor_id",
    "pickup_datetime",
    "dropoff_datetime",
    "passenger_count",
    "pickup_longitude",
    "pickup_latitude",
    "dropoff_longitude",
    "dropoff_latitude",
    "store_and_fwd_flag",
    "trip_duration",
]

# Weighted hub probabilities reflecting real Manhattan-heavy yellow cab demand
ZONE_WEIGHTS = [28, 16, 14, 12, 5, 6, 5, 2, 3, 2, 3, 2.5, 1, 0.5]

# Hourly demand profile (0-23h)
HOUR_WEIGHTS = [
    2.5, 1.8, 1.3, 1.0, 0.8, 1.2,
    2.5, 4.5, 6.2, 6.0, 5.2, 5.4,
    5.8, 5.6, 5.8, 5.5, 5.2, 6.5,
    7.8, 7.6, 6.6, 5.8, 5.0, 3.8,
]


def _speed_for_hour(hour: int, is_weekend: bool, is_airport: bool) -> float:
    """Return realistic NYC taxi speed (km/h) with rush-hour congestion."""
    if is_airport:
        base = 34.0 if (hour < 7 or hour >= 21) else 24.0
    elif is_weekend:
        base = 23.0 if (hour < 10 or hour >= 22) else 17.5
    else:
        if 8 <= hour <= 10 or 16 <= hour <= 19:
            base = 11.5  # Peak weekday congestion
        elif 11 <= hour <= 15:
            base = 13.5
        elif hour >= 22 or hour <= 5:
            base = 26.5
        else:
            base = 18.0
    return max(3.0, random.gauss(base, base * 0.22))


def generate_sample_csv(output_path: Path, num_rows: int = 12000, seed: int = 42) -> Path:
    """Create a realistic sample CSV including ~5% intentional dirty/anomalous rows."""
    rng = random.Random(seed)
    random.seed(seed)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    start_date = datetime(2016, 1, 1, 0, 0, 0)
    hours = list(range(24))

    with output_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(HEADERS)

        for i in range(1, num_rows + 1):
            trip_id = f"id{i:07d}"
            vendor_id = rng.choice([1, 2])
            day_offset = rng.randint(0, 180)
            hour = rng.choices(hours, weights=HOUR_WEIGHTS, k=1)[0]
            minute = rng.randint(0, 59)
            second = rng.randint(0, 59)
            pickup_dt = start_date + timedelta(
                days=day_offset, hours=hour, minutes=minute, seconds=second
            )
            is_weekend = pickup_dt.weekday() >= 5

            p_zone = rng.choices(NYC_ZONES, weights=ZONE_WEIGHTS, k=1)[0]
            d_zone = rng.choices(NYC_ZONES, weights=ZONE_WEIGHTS, k=1)[0]

            p_lat = round(p_zone[3] + rng.gauss(0, 0.008), 6)
            p_lon = round(p_zone[4] + rng.gauss(0, 0.008), 6)
            d_lat = round(d_zone[3] + rng.gauss(0, 0.010), 6)
            d_lon = round(d_zone[4] + rng.gauss(0, 0.010), 6)

            dist_km = max(0.35, haversine_km(p_lat, p_lon, d_lat, d_lon))
            is_airport = p_zone[0] in (11, 12) or d_zone[0] in (11, 12)
            speed_kmh = _speed_for_hour(hour, is_weekend, is_airport)

            # Inject 1.5% legitimate extreme congestion outliers (still valid, detectable by IQR)
            if rng.random() < 0.015:
                speed_kmh = rng.uniform(1.8, 4.2)

            duration_sec = max(45, int(round((dist_km / speed_kmh) * 3600)))
            dropoff_dt = pickup_dt + timedelta(seconds=duration_sec)
            passengers = rng.choices([1, 2, 3, 4, 5, 6], weights=[70, 15, 5, 4, 4, 2], k=1)[0]
            flag = "Y" if rng.random() < 0.008 else "N"

            # Inject ~5% dirty records to exercise every cleaning rule
            dirty_roll = rng.random()
            if dirty_roll < 0.008:
                trip_id = "id0000001"  # Duplicate ID
            elif dirty_roll < 0.016:
                p_lat, p_lon = 0.0, 0.0  # Coordinates outside NYC
            elif dirty_roll < 0.024:
                passengers = 0  # Invalid passenger count
            elif dirty_roll < 0.032:
                duration_sec = rng.choice([5, 12, 86500])  # Extreme duration
                dropoff_dt = pickup_dt + timedelta(seconds=duration_sec)
            elif dirty_roll < 0.040:
                d_lat, d_lon = p_lat, p_lon  # Zero distance
            elif dirty_roll < 0.048:
                duration_sec = 35  # Implausibly fast teleportation (>120 km/h)
                d_lat, d_lon = 40.6413, -73.7781
                dropoff_dt = pickup_dt + timedelta(seconds=duration_sec)

            writer.writerow([
                trip_id,
                vendor_id,
                pickup_dt.strftime("%Y-%m-%d %H:%M:%S"),
                dropoff_dt.strftime("%Y-%m-%d %H:%M:%S"),
                passengers,
                p_lon,
                p_lat,
                d_lon,
                d_lat,
                flag,
                duration_sec,
            ])

    return output_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate realistic sample NYC Taxi CSV.")
    parser.add_argument(
        "--output",
        "-o",
        type=Path,
        default=DATA_DIR / "sample_train.csv",
        help="Output CSV path",
    )
    parser.add_argument("--rows", "-n", type=int, default=12000, help="Number of rows to generate")
    args = parser.parse_args()

    out = generate_sample_csv(args.output, num_rows=args.rows)
    print(f"Generated {args.rows} sample rows at {out}")


if __name__ == "__main__":
    main()
