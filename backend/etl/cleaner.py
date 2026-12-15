"""Row-level data validation, normalization, and feature engineering for NYC Taxi trips."""

from datetime import datetime
import math
from typing import Any, Dict, Optional, Set, Tuple

from backend.config import (
    MAX_DISTANCE_KM,
    MAX_DURATION_SEC,
    MAX_PASSENGERS,
    MAX_SPEED_KMH,
    MIN_DISTANCE_KM,
    MIN_DURATION_SEC,
    MIN_PASSENGERS,
    MIN_SPEED_KMH,
    NYC_LAT_MAX,
    NYC_LAT_MIN,
    NYC_LON_MAX,
    NYC_LON_MIN,
    NYC_ZONES,
)

EARTH_RADIUS_KM = 6371.0088
VALID_VENDORS = {1, 2}

# Precomputed zone centroids for fast nearest-zone lookup: (zone_id, lat, lon)
_ZONE_CENTROIDS = [(z[0], z[3], z[4]) for z in NYC_ZONES]


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle distance in kilometers between two WGS84 points."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lam = math.radians(lon2 - lon1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lam / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return EARTH_RADIUS_KM * c


def assign_zone(lat: float, lon: float) -> int:
    """Assign a coordinate to its nearest canonical NYC mobility zone centroid.

    Uses equirectangular projection scaling at NYC latitude (~40.73 deg) for
    fast, accurate local Euclidean distance comparison.
    """
    cos_lat = 0.7578  # cos(40.73 deg)
    best_zone_id = 1
    best_dist_sq = float("inf")
    for zone_id, z_lat, z_lon in _ZONE_CENTROIDS:
        d_lat = lat - z_lat
        d_lon = (lon - z_lon) * cos_lat
        dist_sq = d_lat * d_lat + d_lon * d_lon
        if dist_sq < best_dist_sq:
            best_dist_sq = dist_sq
            best_zone_id = zone_id
    return best_zone_id


def estimate_fare_usd(
    distance_km: float,
    duration_sec: int,
    pickup_hour: int,
    is_weekend: int,
    raw_fare: Optional[float] = None,
) -> float:
    """Return actual fare if provided, else estimate via NYC TLC yellow cab meter formula.

    Standard NYC TLC meter model (2016 baseline matching the Kaggle dataset):
      - Base initial charge: $2.50
      - Distance charge:     $1.56 / km ($2.50 / mile)
      - Slow/idle component: $0.35 / min (approximating traffic delay portion)
      - Overnight surcharge: +$0.50 (20:00 - 05:59)
      - Weekday rush hour:   +$1.00 (Mon-Fri 16:00 - 19:59)
    """
    if raw_fare is not None and raw_fare >= 2.50:
        return round(raw_fare, 2)

    base = 2.50
    dist_charge = distance_km * 1.56
    time_charge = (duration_sec / 60.0) * 0.35
    night_surcharge = 0.50 if (pickup_hour >= 20 or pickup_hour < 6) else 0.0
    rush_surcharge = 1.00 if (is_weekend == 0 and 16 <= pickup_hour <= 19) else 0.0
    return round(base + dist_charge + time_charge + night_surcharge + rush_surcharge, 2)


def _parse_timestamp(value: str) -> Optional[datetime]:
    """Parse standard NYC taxi timestamp formats into a datetime object."""
    text = value.strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S.%f"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def clean_record(
    raw: Dict[str, Any],
    seen_ids: Set[str],
) -> Tuple[Optional[Tuple[Any, ...]], Optional[str]]:
    """Validate, normalize, and enrich a single raw NYC taxi CSV row.

    Returns:
        (cleaned_row_tuple, None) if valid, or (None, exclusion_reason) if rejected.
    """
    trip_id = (raw.get("id") or "").strip()
    if not trip_id:
        return None, "missing_trip_id"
    if trip_id in seen_ids:
        return None, "duplicate_trip_id"

    # Vendor validation
    try:
        vendor_id = int(str(raw.get("vendor_id", "")).strip())
    except ValueError:
        return None, "invalid_vendor_id"
    if vendor_id not in VALID_VENDORS:
        return None, "unknown_vendor_id"

    # Timestamp parsing and chronological validation
    pickup_dt = _parse_timestamp(str(raw.get("pickup_datetime", "")))
    dropoff_dt = _parse_timestamp(str(raw.get("dropoff_datetime", "")))
    if pickup_dt is None or dropoff_dt is None:
        return None, "invalid_timestamp"

    delta_sec = int(round((dropoff_dt - pickup_dt).total_seconds()))
    if delta_sec <= 0:
        return None, "non_positive_timestamp_delta"

    # Trip duration validation & cross-check against timestamps
    try:
        trip_duration_sec = int(float(str(raw.get("trip_duration", "")).strip()))
    except ValueError:
        return None, "invalid_trip_duration"

    if abs(trip_duration_sec - delta_sec) > 5:
        return None, "duration_timestamp_mismatch"

    if trip_duration_sec < MIN_DURATION_SEC:
        return None, "duration_too_short"
    if trip_duration_sec > MAX_DURATION_SEC:
        return None, "duration_too_long"

    # Passenger count validation
    try:
        passenger_count = int(str(raw.get("passenger_count", "")).strip())
    except ValueError:
        return None, "invalid_passenger_count"
    if not (MIN_PASSENGERS <= passenger_count <= MAX_PASSENGERS):
        return None, "passenger_count_out_of_range"

    # Store-and-forward flag normalization
    flag = str(raw.get("store_and_fwd_flag", "")).strip().upper()
    if flag not in ("Y", "N"):
        return None, "invalid_store_and_fwd_flag"

    # Coordinates parsing and NYC bounding-box filtering
    try:
        pickup_lon = round(float(str(raw.get("pickup_longitude", "")).strip()), 6)
        pickup_lat = round(float(str(raw.get("pickup_latitude", "")).strip()), 6)
        dropoff_lon = round(float(str(raw.get("dropoff_longitude", "")).strip()), 6)
        dropoff_lat = round(float(str(raw.get("dropoff_latitude", "")).strip()), 6)
    except ValueError:
        return None, "invalid_coordinates"

    if not (
        NYC_LAT_MIN <= pickup_lat <= NYC_LAT_MAX
        and NYC_LON_MIN <= pickup_lon <= NYC_LON_MAX
        and NYC_LAT_MIN <= dropoff_lat <= NYC_LAT_MAX
        and NYC_LON_MIN <= dropoff_lon <= NYC_LON_MAX
    ):
        return None, "coordinates_outside_nyc"

    # Derived Feature 1: Haversine trip distance (km)
    distance_km = round(haversine_km(pickup_lat, pickup_lon, dropoff_lat, dropoff_lon), 3)
    if distance_km < MIN_DISTANCE_KM:
        return None, "distance_too_short"
    if distance_km > MAX_DISTANCE_KM:
        return None, "distance_too_long"

    # Derived Feature 2: Average trip speed (km/h)
    duration_hours = trip_duration_sec / 3600.0
    avg_speed_kmh = round(distance_km / duration_hours, 2)
    if avg_speed_kmh < MIN_SPEED_KMH:
        return None, "speed_too_slow"
    if avg_speed_kmh > MAX_SPEED_KMH:
        return None, "speed_too_fast"

    # Derived Feature 3: Traffic friction / congestion metric (seconds per km)
    sec_per_km = round(trip_duration_sec / distance_km, 2)

    # Derived Feature 4: Spatial zone mapping (pickup & dropoff hubs)
    pickup_zone_id = assign_zone(pickup_lat, pickup_lon)
    dropoff_zone_id = assign_zone(dropoff_lat, dropoff_lon)

    # Derived Feature 5: Temporal slot FK (day_of_week * 24 + hour + 1)
    day_of_week = pickup_dt.weekday()  # 0=Mon .. 6=Sun
    hour_of_day = pickup_dt.hour
    is_weekend = 1 if day_of_week >= 5 else 0
    time_slot_id = day_of_week * 24 + hour_of_day + 1

    # Optional raw fare if present in variant datasets, otherwise TLC estimate
    raw_fare_val: Optional[float] = None
    if raw.get("fare_amount"):
        try:
            raw_fare_val = float(raw["fare_amount"])
        except ValueError:
            raw_fare_val = None
    estimated_fare = estimate_fare_usd(
        distance_km, trip_duration_sec, hour_of_day, is_weekend, raw_fare_val
    )

    seen_ids.add(trip_id)

    cleaned_tuple = (
        trip_id,
        vendor_id,
        pickup_zone_id,
        dropoff_zone_id,
        time_slot_id,
        pickup_dt.strftime("%Y-%m-%d %H:%M:%S"),
        dropoff_dt.strftime("%Y-%m-%d %H:%M:%S"),
        passenger_count,
        pickup_lat,
        pickup_lon,
        dropoff_lat,
        dropoff_lon,
        flag,
        trip_duration_sec,
        distance_km,
        avg_speed_kmh,
        sec_per_km,
        estimated_fare,
    )
    return cleaned_tuple, None
