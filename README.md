# NYC Urban Mobility Intelligence Dashboard

An enterprise-grade fullstack analytics application for exploring real-world New York City taxi trip data (`train.zip` from the Kaggle NYC Taxi Trip Duration dataset). It cleans and enriches raw trip records, stores them in a normalized SQLite relational database, runs custom pure-Python algorithms (Binary Min-Heap Top-K & Merge Sort + Tukey IQR anomaly detection), and serves an interactive web dashboard.

> **Video Walkthrough:** _[Add your 5-minute video walkthrough link here]_  
> **Team Participation Sheet:** _[Add your team participation Google Sheet link here]_

---

## System Architecture

```mermaid
flowchart LR
    Raw["Raw NYC Dataset<br/>(train.zip / train.csv)"] --> ETL["ETL Cleaning Pipeline<br/>(backend/etl/)"]
    ETL --> Logs["Excluded Records Log<br/>(logs/excluded_records.jsonl)"]
    ETL --> DB[("Normalized SQLite DB<br/>(3NF + Indexes)")]
    DB --> API["Flask REST API<br/>(backend/app.py)"]
    Algo["Custom Pure-Python Algorithms<br/>(MinHeap Top-K, MergeSort, IQR)"] <--> API
    API --> UI["Interactive Web Dashboard<br/>(HTML / CSS / JS / Chart.js / Leaflet)"]
```

---

## Project Structure

```text
nyc-taxi-mobility/
├── backend/
│   ├── algorithms/
│   │   └── custom_analytics.py   # Custom MinHeap Top-K, Merge Sort, and IQR Anomaly Detector
│   ├── etl/
│   │   ├── cleaner.py            # Validation, normalization, and 5 derived features
│   │   └── pipeline.py           # Streaming .zip/.csv ingestion & exclusion logging
│   ├── app.py                    # Flask REST API + static dashboard server
│   ├── config.py                 # Paths, NYC bounding box, thresholds, canonical zones
│   ├── db.py                     # SQLite connection, schema init, dimension seeding
│   └── queries.py                # Parameterized dynamic SQL filter builder
├── database/
│   └── schema.sql                # Normalized 3NF schema (5 tables + 9 indexes)
├── frontend/
│   ├── index.html                # Responsive executive dashboard UI
│   ├── css/styles.css            # Dark-slate + NYC taxi amber theme
│   └── js/dashboard.js           # Filter state, charts, Leaflet map, modals, table
├── scripts/
│   ├── load_data.py              # CLI to ingest raw train.zip or train.csv
│   └── generate_sample_data.py   # Generates realistic sample CSV for quick dev testing
├── tests/
│   ├── test_algorithms.py        # Unit tests for custom data structures & algorithms
│   └── test_etl_and_api.py       # End-to-end ETL + Flask API tests
├── requirements.txt
└── README.md
```

---

## Quick Start

### 1. Prerequisites
- Python 3.9+
- `pip`

### 2. Install Dependencies
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 3. Load the Raw NYC Taxi Dataset (`train.zip`)
Run the ETL pipeline directly against your downloaded `train.zip` (or extracted `train.csv`):

```bash
# Full dataset (~1.45M rows)
python3 scripts/load_data.py --input /path/to/train.zip

# Or load a faster 100,000-row slice during development
python3 scripts/load_data.py --input /path/to/train.zip --limit 100000
```

> **No `train.zip` handy yet?** Generate and load a realistic 12,000-row sample CSV:
> ```bash
> python3 scripts/generate_sample_data.py --rows 12000
> python3 scripts/load_data.py --input data/sample_train.csv
> ```

Excluded or suspicious rows are logged to `logs/excluded_records.jsonl` and summarized in `logs/cleaning_report.json` (and viewable live inside the dashboard's **Data Quality Report** modal).

### 4. Launch the Application
```bash
python3 backend/app.py
```
Open **http://127.0.0.1:5000** in your browser.

### 5. Run Automated Tests
```bash
python3 -m unittest discover -s tests -v
```

---

## Derived Features (ETL Pipeline)
1. **`distance_km`** — Great-circle distance computed via the Haversine formula from pickup/dropoff coordinates.
2. **`avg_speed_kmh`** — Mean trip velocity (`distance_km / (trip_duration_sec / 3600)`), serving as a direct proxy for urban road congestion.
3. **`sec_per_km`** — Traffic friction / congestion index (seconds spent per kilometer).
4. **`pickup_zone_id` & `dropoff_zone_id`** — Nearest-centroid mapping to 14 canonical NYC mobility hubs (Midtown, Lower Manhattan, JFK, LaGuardia, Brooklyn, Queens, Bronx, Staten Island).
5. **`time_slot_id` & `estimated_fare_usd`** — Normalized 168-slot weekly temporal key (Hour × Day-of-Week) plus NYC TLC yellow cab meter fare estimation (when raw `fare_amount` is absent from Kaggle `train.zip`).

---

## Custom Algorithms & Complexity (`backend/algorithms/custom_analytics.py`)
All implemented from scratch without `heapq`, `sorted()`, `.sort()`, `Counter`, or `statistics`:

| Algorithm / Data Structure | Purpose in Application | Time Complexity | Space Complexity |
| :--- | :--- | :--- | :--- |
| **`MinHeap` + `top_k_by_key()`** | Extracts Top-K busiest, most congested, or longest origin–destination corridors in `/api/analytics/top-routes` | $O(N \log K)$ | $O(K)$ |
| **`merge_sort()`** | Deterministic stable sorting for zone demand rankings and exact quartile computation | $O(N \log N)$ | $O(N)$ |
| **`detect_iqr_anomalies()`** | Computes Q1, Median, Q3, and Tukey IQR fences via `merge_sort`, then ranks top extreme traffic anomalies via `MinHeap` | $O(N \log N)$ | $O(N)$ |

---

## REST API Endpoints
- `GET /api/health` — Database health and loaded trip count
- `GET /api/metadata` — Reference zones, boroughs, vendors, and time periods
- `GET /api/bg-images` — Lists NYC background photos for the animated Ken Burns backdrop
- `GET /api/summary` — Filtered KPIs (trip count, avg speed, duration, distance, congestion, est. fare, peak hour)
- `GET /api/analytics/hourly` — 24-hour volume and speed rhythm
- `GET /api/analytics/zones` — Zone pickup demand ranked via custom `merge_sort`
- `GET /api/analytics/top-routes` — Top-K corridors via custom `MinHeap` (`?k=8&rank_by=trip_count`)
- `GET /api/analytics/anomalies` — Statistical anomaly report via custom `merge_sort` + IQR (`?metric=sec_per_km`)
- `GET /api/analytics/distributions` — Speed bucket & period-of-day distributions
- `GET /api/analytics/heatmap` — 7-day × 24-hour (168-cell) mobility & congestion heatmap
- `GET /api/analytics/comparisons` — Weekday vs. Weekend speed curves and passenger count breakdown
- `GET /api/analytics/estimate-route` — Historical corridor duration, speed, and fare estimator
- `GET /api/trips` — Paginated, filterable, sortable trip explorer
- `GET /api/trips/export` — Downloads up to 5,000 filtered trips as CSV
- `GET /api/trips/<trip_id>` — Full single-trip detail view
- `GET /api/etl-report` — Latest ETL run cleaning & exclusion transparency report
