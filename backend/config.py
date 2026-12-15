"""Central configuration for the NYC Taxi Mobility application."""

from pathlib import Path
import os

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATABASE_DIR = PROJECT_ROOT / "database"
DATA_DIR = PROJECT_ROOT / "data"
LOGS_DIR = PROJECT_ROOT / "logs"
FRONTEND_DIR = PROJECT_ROOT / "frontend"

SCHEMA_PATH = DATABASE_DIR / "schema.sql"
DEFAULT_DB_PATH = Path(
    os.environ.get("NYC_TAXI_DB_PATH", str(DATABASE_DIR / "nyc_taxi.db"))
)
EXCLUDED_LOG_PATH = LOGS_DIR / "excluded_records.jsonl"
CLEANING_REPORT_PATH = LOGS_DIR / "cleaning_report.json"

# Geographic bounding box for New York City (+ airports)
NYC_LAT_MIN = 40.4774
NYC_LAT_MAX = 40.9176
NYC_LON_MIN = -74.2591
NYC_LON_MAX = -73.7004

# Cleaning thresholds (justified in documentation)
MIN_DURATION_SEC = 30          # Trips < 30s are typically immediate cancellations
MAX_DURATION_SEC = 14400       # Trips > 4 hours are meter-left-on anomalies
MIN_DISTANCE_KM = 0.1          # Sub-100m trips are stationary GPS jitter
MAX_DISTANCE_KM = 120.0        # Beyond metro-area range
MIN_SPEED_KMH = 1.0            # Effectively parked
MAX_SPEED_KMH = 120.0          # Unrealistic average speed for NYC streets/highways
MIN_PASSENGERS = 1
MAX_PASSENGERS = 6

# Canonical NYC Mobility Zones (centroid-based nearest-hub mapping)
NYC_ZONES = [
    (1,  "Midtown Manhattan",  "Manhattan",     40.7549, -73.9840),
    (2,  "Lower Manhattan",    "Manhattan",     40.7128, -74.0060),
    (3,  "Upper East Side",    "Manhattan",     40.7736, -73.9566),
    (4,  "Upper West Side",    "Manhattan",     40.7870, -73.9754),
    (5,  "Harlem & Upper Man", "Manhattan",     40.8116, -73.9465),
    (6,  "Downtown Brooklyn",  "Brooklyn",      40.6928, -73.9903),
    (7,  "Williamsburg",       "Brooklyn",      40.7081, -73.9571),
    (8,  "South Brooklyn",     "Brooklyn",      40.6300, -73.9500),
    (9,  "Long Island City",   "Queens",        40.7447, -73.9485),
    (10, "Astoria & Queens",   "Queens",        40.7644, -73.9235),
    (11, "LaGuardia Airport",  "Queens",        40.7769, -73.8740),
    (12, "JFK Airport",        "Queens",        40.6413, -73.7781),
    (13, "The Bronx",          "Bronx",         40.8448, -73.8648),
    (14, "Staten Island",      "Staten Island", 40.5795, -74.1502),
]

VENDORS = [
    (1, "Creative Mobile Technologies", "CMT TPEP Provider"),
    (2, "VeriFone Inc.",                "VTS TPEP Provider"),
]
