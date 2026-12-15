"""Flask REST API & static dashboard server for NYC Urban Mobility Analytics."""

import json
import os
from pathlib import Path
import sys
from typing import Any, Dict, List

from flask import Flask, Response, jsonify, request, send_from_directory
import csv
import io

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.algorithms.custom_analytics import (
    detect_iqr_anomalies,
    merge_sort,
    top_k_by_key,
)
from backend.config import DEFAULT_DB_PATH, FRONTEND_DIR
from backend.db import get_connection, init_database
from backend.queries import BASE_TRIP_JOINS, build_trip_filters


def create_app(db_path: Path = DEFAULT_DB_PATH) -> Flask:
    """Application factory so tests and production can configure db_path cleanly."""
    app = Flask(
        __name__,
        static_folder=str(FRONTEND_DIR),
        static_url_path="",
    )
    app.config["DB_PATH"] = Path(db_path)

    # Ensure database schema exists even before first ETL run
    if not app.config["DB_PATH"].exists():
        init_database(app.config["DB_PATH"])

    def _conn():
        return get_connection(app.config["DB_PATH"])

    @app.route("/")
    def index():
        return send_from_directory(str(FRONTEND_DIR), "index.html")

    @app.route("/api/bg-images")
    def bg_images():
        """Return URLs of NYC background images available for the animated backdrop."""
        bg_dir = FRONTEND_DIR / "assets" / "bg"
        exts = {".jpg", ".jpeg", ".png", ".webp", ".avif"}
        if not bg_dir.exists():
            return jsonify({"images": []})
        files = sorted(
            f"/assets/bg/{p.name}"
            for p in bg_dir.iterdir()
            if p.is_file() and p.suffix.lower() in exts
        )
        return jsonify({"images": files})

    @app.route("/api/health")
    def health():
        conn = _conn()
        try:
            trip_count = conn.execute("SELECT COUNT(*) FROM trips").fetchone()[0]
            zone_count = conn.execute("SELECT COUNT(*) FROM zones").fetchone()[0]
            return jsonify({
                "status": "ok",
                "trip_count": trip_count,
                "zone_count": zone_count,
                "db_path": str(app.config["DB_PATH"].name),
            })
        finally:
            conn.close()

    @app.route("/api/metadata")
    def metadata():
        """Return reference dimensions (zones, boroughs, vendors, periods) for filter dropdowns."""
        conn = _conn()
        try:
            zones = [
                dict(row)
                for row in conn.execute(
                    "SELECT zone_id, zone_name, borough, center_lat, center_lon "
                    "FROM zones ORDER BY zone_id"
                ).fetchall()
            ]
            vendors = [
                dict(row)
                for row in conn.execute(
                    "SELECT vendor_id, vendor_name, description FROM vendors ORDER BY vendor_id"
                ).fetchall()
            ]
            boroughs = sorted({z["borough"] for z in zones})
            periods = ["Late Night", "Morning Rush", "Midday", "Evening Rush", "Night"]
            return jsonify({
                "zones": zones,
                "boroughs": boroughs,
                "vendors": vendors,
                "periods": periods,
            })
        finally:
            conn.close()

    @app.route("/api/summary")
    def summary():
        """Return filtered KPI metrics and peak-hour summary."""
        where_sql, params = build_trip_filters(request.args)
        conn = _conn()
        try:
            row = conn.execute(
                f"""
                SELECT
                    COUNT(*) AS total_trips,
                    ROUND(AVG(t.trip_duration_sec), 1) AS avg_duration_sec,
                    ROUND(AVG(t.distance_km), 2) AS avg_distance_km,
                    ROUND(AVG(t.avg_speed_kmh), 2) AS avg_speed_kmh,
                    ROUND(AVG(t.sec_per_km), 1) AS avg_sec_per_km,
                    ROUND(AVG(t.estimated_fare_usd), 2) AS avg_fare_usd,
                    ROUND(SUM(t.distance_km), 1) AS total_distance_km
                {BASE_TRIP_JOINS}
                WHERE {where_sql}
                """,
                params,
            ).fetchone()

            peak_row = conn.execute(
                f"""
                SELECT ts.hour_of_day, COUNT(*) AS cnt
                {BASE_TRIP_JOINS}
                WHERE {where_sql}
                GROUP BY ts.hour_of_day
                ORDER BY cnt DESC
                LIMIT 1
                """,
                params,
            ).fetchone()

            data = dict(row) if row else {}
            data["peak_hour"] = peak_row["hour_of_day"] if peak_row else None
            data["peak_hour_trips"] = peak_row["cnt"] if peak_row else 0
            return jsonify(data)
        finally:
            conn.close()

    @app.route("/api/analytics/hourly")
    def analytics_hourly():
        """Return 24-hour mobility rhythm (volume, avg speed, avg duration, congestion)."""
        where_sql, params = build_trip_filters(request.args)
        conn = _conn()
        try:
            rows = conn.execute(
                f"""
                SELECT
                    ts.hour_of_day AS hour,
                    ts.period_label AS period,
                    COUNT(*) AS trip_count,
                    ROUND(AVG(t.avg_speed_kmh), 2) AS avg_speed_kmh,
                    ROUND(AVG(t.trip_duration_sec) / 60.0, 2) AS avg_duration_min,
                    ROUND(AVG(t.distance_km), 2) AS avg_distance_km,
                    ROUND(AVG(t.sec_per_km), 1) AS avg_sec_per_km,
                    ROUND(AVG(t.estimated_fare_usd), 2) AS avg_fare_usd
                {BASE_TRIP_JOINS}
                WHERE {where_sql}
                GROUP BY ts.hour_of_day
                ORDER BY ts.hour_of_day ASC
                """,
                params,
            ).fetchall()
            return jsonify({"hourly": [dict(r) for r in rows]})
        finally:
            conn.close()

    @app.route("/api/analytics/zones")
    def analytics_zones():
        """Return pickup demand, average speed, and congestion per NYC zone."""
        where_sql, params = build_trip_filters(request.args)
        conn = _conn()
        try:
            rows = conn.execute(
                f"""
                SELECT
                    pz.zone_id,
                    pz.zone_name,
                    pz.borough,
                    pz.center_lat,
                    pz.center_lon,
                    COUNT(*) AS pickup_count,
                    ROUND(AVG(t.avg_speed_kmh), 2) AS avg_speed_kmh,
                    ROUND(AVG(t.distance_km), 2) AS avg_distance_km,
                    ROUND(AVG(t.trip_duration_sec) / 60.0, 2) AS avg_duration_min,
                    ROUND(AVG(t.sec_per_km), 1) AS avg_sec_per_km,
                    ROUND(AVG(t.estimated_fare_usd), 2) AS avg_fare_usd
                {BASE_TRIP_JOINS}
                WHERE {where_sql}
                GROUP BY pz.zone_id
                """,
                params,
            ).fetchall()
            zone_list = [dict(r) for r in rows]
            # Ranked using our custom Merge Sort implementation
            ranked_zones = merge_sort(
                zone_list, key_fn=lambda z: z["pickup_count"], reverse=True
            )
            return jsonify({"zones": ranked_zones})
        finally:
            conn.close()

    @app.route("/api/analytics/top-routes")
    def analytics_top_routes():
        """Return Top-K Origin-Destination corridors using custom MinHeap Top-K algorithm."""
        where_sql, params = build_trip_filters(request.args)
        k = min(max(request.args.get("k", default=8, type=int), 1), 25)
        rank_by = (request.args.get("rank_by") or "trip_count").strip()
        valid_metrics = {"trip_count", "avg_sec_per_km", "avg_distance_km", "avg_fare_usd"}
        if rank_by not in valid_metrics:
            rank_by = "trip_count"

        conn = _conn()
        try:
            rows = conn.execute(
                f"""
                SELECT
                    pz.zone_id AS pickup_zone_id,
                    pz.zone_name AS pickup_zone,
                    pz.center_lat AS pickup_lat,
                    pz.center_lon AS pickup_lon,
                    dz.zone_id AS dropoff_zone_id,
                    dz.zone_name AS dropoff_zone,
                    dz.center_lat AS dropoff_lat,
                    dz.center_lon AS dropoff_lon,
                    COUNT(*) AS trip_count,
                    ROUND(AVG(t.avg_speed_kmh), 2) AS avg_speed_kmh,
                    ROUND(AVG(t.distance_km), 2) AS avg_distance_km,
                    ROUND(AVG(t.trip_duration_sec) / 60.0, 2) AS avg_duration_min,
                    ROUND(AVG(t.sec_per_km), 1) AS avg_sec_per_km,
                    ROUND(AVG(t.estimated_fare_usd), 2) AS avg_fare_usd
                {BASE_TRIP_JOINS}
                WHERE {where_sql}
                GROUP BY pz.zone_id, dz.zone_id
                HAVING COUNT(*) >= 5
                """,
                params,
            ).fetchall()

            corridors = [dict(r) for r in rows]
            # Custom O(N log K) MinHeap Top-K extraction (no built-in heapq/sort)
            top_routes = top_k_by_key(
                corridors,
                k=k,
                key_fn=lambda item: float(item[rank_by]),
            )
            return jsonify({
                "algorithm": "Custom Binary MinHeap Top-K (O(N log K))",
                "rank_by": rank_by,
                "k": k,
                "total_corridors_evaluated": len(corridors),
                "routes": top_routes,
            })
        finally:
            conn.close()

    @app.route("/api/analytics/anomalies")
    def analytics_anomalies():
        """Detect extreme congestion or speed anomalies using custom MergeSort + IQR."""
        where_sql, params = build_trip_filters(request.args)
        metric = (request.args.get("metric") or "sec_per_km").strip()
        if metric not in {"sec_per_km", "avg_speed_kmh", "trip_duration_sec"}:
            metric = "sec_per_km"
        sample_limit = min(max(request.args.get("sample_limit", default=5000, type=int), 100), 15000)
        top_n = min(max(request.args.get("top_n", default=15, type=int), 5), 50)

        conn = _conn()
        try:
            rows = conn.execute(
                f"""
                SELECT
                    t.trip_id,
                    t.pickup_datetime,
                    pz.zone_name AS pickup_zone,
                    dz.zone_name AS dropoff_zone,
                    t.trip_duration_sec,
                    t.distance_km,
                    t.avg_speed_kmh,
                    t.sec_per_km,
                    t.estimated_fare_usd,
                    ts.period_label
                {BASE_TRIP_JOINS}
                WHERE {where_sql}
                LIMIT ?
                """,
                params + [sample_limit],
            ).fetchall()

            trips = [dict(r) for r in rows]
            report = detect_iqr_anomalies(
                trips,
                metric_key=metric,
                multiplier=1.5,
                top_n=top_n,
            )
            report["algorithm"] = "Custom Merge Sort (O(N log N)) + Tukey IQR + MinHeap Top-K"
            return jsonify(report)
        finally:
            conn.close()

    @app.route("/api/analytics/distributions")
    def analytics_distributions():
        """Return speed histogram and period-of-day breakdown for charts."""
        where_sql, params = build_trip_filters(request.args)
        conn = _conn()
        try:
            period_rows = conn.execute(
                f"""
                SELECT
                    ts.period_label,
                    COUNT(*) AS trip_count,
                    ROUND(AVG(t.avg_speed_kmh), 2) AS avg_speed_kmh,
                    ROUND(AVG(t.sec_per_km), 1) AS avg_sec_per_km,
                    ROUND(AVG(t.estimated_fare_usd), 2) AS avg_fare_usd
                {BASE_TRIP_JOINS}
                WHERE {where_sql}
                GROUP BY ts.period_label
                """,
                params,
            ).fetchall()

            speed_rows = conn.execute(
                f"""
                SELECT
                    CASE
                        WHEN t.avg_speed_kmh < 8 THEN '0-8 km/h (Gridlock)'
                        WHEN t.avg_speed_kmh < 15 THEN '8-15 km/h (Slow)'
                        WHEN t.avg_speed_kmh < 25 THEN '15-25 km/h (Moderate)'
                        WHEN t.avg_speed_kmh < 40 THEN '25-40 km/h (Fast)'
                        ELSE '40+ km/h (Express)'
                    END AS speed_bucket,
                    COUNT(*) AS trip_count
                {BASE_TRIP_JOINS}
                WHERE {where_sql}
                GROUP BY speed_bucket
                """,
                params,
            ).fetchall()

            return jsonify({
                "by_period": [dict(r) for r in period_rows],
                "speed_buckets": [dict(r) for r in speed_rows],
            })
        finally:
            conn.close()

    @app.route("/api/analytics/heatmap")
    def analytics_heatmap():
        """Return 7-day x 24-hour mobility matrix for the congestion/demand heatmap."""
        where_sql, params = build_trip_filters(request.args)
        conn = _conn()
        try:
            rows = conn.execute(
                f"""
                SELECT
                    ts.day_of_week,
                    ts.hour_of_day,
                    COUNT(*) AS trip_count,
                    ROUND(AVG(t.avg_speed_kmh), 2) AS avg_speed_kmh,
                    ROUND(AVG(t.sec_per_km), 1) AS avg_sec_per_km,
                    ROUND(AVG(t.estimated_fare_usd), 2) AS avg_fare_usd
                {BASE_TRIP_JOINS}
                WHERE {where_sql}
                GROUP BY ts.day_of_week, ts.hour_of_day
                ORDER BY ts.day_of_week ASC, ts.hour_of_day ASC
                """,
                params,
            ).fetchall()
            return jsonify({"cells": [dict(r) for r in rows]})
        finally:
            conn.close()

    @app.route("/api/analytics/comparisons")
    def analytics_comparisons():
        """Return Weekday vs Weekend hourly curves and passenger count breakdown."""
        where_sql, params = build_trip_filters(request.args)
        conn = _conn()
        try:
            daytype_rows = conn.execute(
                f"""
                SELECT
                    ts.is_weekend,
                    ts.hour_of_day AS hour,
                    COUNT(*) AS trip_count,
                    ROUND(AVG(t.avg_speed_kmh), 2) AS avg_speed_kmh
                {BASE_TRIP_JOINS}
                WHERE {where_sql}
                GROUP BY ts.is_weekend, ts.hour_of_day
                ORDER BY ts.hour_of_day ASC
                """,
                params,
            ).fetchall()

            pax_rows = conn.execute(
                f"""
                SELECT
                    t.passenger_count,
                    COUNT(*) AS trip_count,
                    ROUND(AVG(t.estimated_fare_usd), 2) AS avg_fare_usd
                {BASE_TRIP_JOINS}
                WHERE {where_sql}
                GROUP BY t.passenger_count
                ORDER BY t.passenger_count ASC
                """,
                params,
            ).fetchall()

            return jsonify({
                "weekday_vs_weekend": [dict(r) for r in daytype_rows],
                "passengers": [dict(r) for r in pax_rows],
            })
        finally:
            conn.close()

    @app.route("/api/analytics/estimate-route")
    def analytics_estimate_route():
        """Historical corridor trip duration, speed, and fare estimator."""
        p_zone = request.args.get("pickup_zone_id", type=int)
        d_zone = request.args.get("dropoff_zone_id", type=int)
        hour = request.args.get("hour", default=18, type=int)
        day_type = (request.args.get("day_type") or "weekday").strip().lower()
        is_weekend = 1 if day_type == "weekend" else 0

        if not p_zone or not d_zone:
            return jsonify({"error": "pickup_zone_id and dropoff_zone_id are required"}), 400

        conn = _conn()
        try:
            # Specific hour window (+/- 1 hour for robust sample size)
            h_low = max(0, hour - 1)
            h_high = min(23, hour + 1)
            row = conn.execute(
                """
                SELECT
                    COUNT(*) AS sample_trips,
                    ROUND(AVG(t.trip_duration_sec) / 60.0, 1) AS est_duration_min,
                    ROUND(AVG(t.distance_km), 2) AS avg_distance_km,
                    ROUND(AVG(t.avg_speed_kmh), 1) AS est_speed_kmh,
                    ROUND(AVG(t.sec_per_km), 1) AS est_sec_per_km,
                    ROUND(AVG(t.estimated_fare_usd), 2) AS est_fare_usd
                FROM trips t
                JOIN time_slots ts ON t.time_slot_id = ts.time_slot_id
                WHERE t.pickup_zone_id = ?
                  AND t.dropoff_zone_id = ?
                  AND ts.is_weekend = ?
                  AND ts.hour_of_day BETWEEN ? AND ?
                """,
                (p_zone, d_zone, is_weekend, h_low, h_high),
            ).fetchone()

            # Fallback to all-day corridor average if specific hour window has < 5 trips
            fallback_used = False
            if not row or row["sample_trips"] < 5:
                fallback_used = True
                row = conn.execute(
                    """
                    SELECT
                        COUNT(*) AS sample_trips,
                        ROUND(AVG(t.trip_duration_sec) / 60.0, 1) AS est_duration_min,
                        ROUND(AVG(t.distance_km), 2) AS avg_distance_km,
                        ROUND(AVG(t.avg_speed_kmh), 1) AS est_speed_kmh,
                        ROUND(AVG(t.sec_per_km), 1) AS est_sec_per_km,
                        ROUND(AVG(t.estimated_fare_usd), 2) AS est_fare_usd
                    FROM trips t
                    WHERE t.pickup_zone_id = ? AND t.dropoff_zone_id = ?
                    """,
                    (p_zone, d_zone),
                ).fetchone()

            best_hour_row = conn.execute(
                """
                SELECT ts.hour_of_day AS best_hour, ROUND(AVG(t.avg_speed_kmh), 1) AS best_speed_kmh
                FROM trips t
                JOIN time_slots ts ON t.time_slot_id = ts.time_slot_id
                WHERE t.pickup_zone_id = ? AND t.dropoff_zone_id = ?
                GROUP BY ts.hour_of_day
                HAVING COUNT(*) >= 10
                ORDER BY best_speed_kmh DESC
                LIMIT 1
                """,
                (p_zone, d_zone),
            ).fetchone()

            data = dict(row) if row else {}
            speed = data.get("est_speed_kmh") or 0
            if speed == 0:
                risk = "No Data"
            elif speed < 12:
                risk = "Severe Congestion"
            elif speed < 18:
                risk = "Moderate Traffic"
            else:
                risk = "Free Flowing"

            data["congestion_risk"] = risk
            data["fallback_all_day"] = fallback_used
            data["best_hour"] = best_hour_row["best_hour"] if best_hour_row else None
            data["best_speed_kmh"] = best_hour_row["best_speed_kmh"] if best_hour_row else None
            return jsonify(data)
        finally:
            conn.close()

    @app.route("/api/trips/export")
    def export_trips_csv():
        """Download up to 5,000 filtered trips as a CSV file."""
        where_sql, params = build_trip_filters(request.args)
        conn = _conn()
        try:
            rows = conn.execute(
                f"""
                SELECT
                    t.trip_id,
                    t.pickup_datetime,
                    t.dropoff_datetime,
                    v.vendor_name,
                    pz.zone_name AS pickup_zone,
                    pz.borough AS pickup_borough,
                    dz.zone_name AS dropoff_zone,
                    dz.borough AS dropoff_borough,
                    t.passenger_count,
                    t.trip_duration_sec,
                    t.distance_km,
                    t.avg_speed_kmh,
                    t.sec_per_km,
                    t.estimated_fare_usd,
                    ts.period_label
                {BASE_TRIP_JOINS}
                WHERE {where_sql}
                ORDER BY t.pickup_datetime DESC
                LIMIT 5000
                """,
                params,
            ).fetchall()

            output = io.StringIO()
            writer = csv.writer(output)
            headers = [
                "trip_id", "pickup_datetime", "dropoff_datetime", "vendor_name",
                "pickup_zone", "pickup_borough", "dropoff_zone", "dropoff_borough",
                "passenger_count", "trip_duration_sec", "distance_km",
                "avg_speed_kmh", "sec_per_km", "estimated_fare_usd", "period_label",
            ]
            writer.writerow(headers)
            for r in rows:
                writer.writerow([r[h] for h in headers])

            return Response(
                output.getvalue(),
                mimetype="text/csv",
                headers={"Content-Disposition": "attachment; filename=nyc_taxi_filtered_trips.csv"},
            )
        finally:
            conn.close()

    @app.route("/api/trips")
    def list_trips():
        """Paginated, filterable, sortable trip explorer endpoint."""
        where_sql, params = build_trip_filters(request.args)
        page = max(request.args.get("page", default=1, type=int), 1)
        page_size = min(max(request.args.get("page_size", default=20, type=int), 5), 100)
        sort_by = (request.args.get("sort_by") or "pickup_datetime").strip()
        sort_dir = (request.args.get("sort_dir") or "desc").strip().lower()

        allowed_sorts = {
            "pickup_datetime": "t.pickup_datetime",
            "trip_duration_sec": "t.trip_duration_sec",
            "distance_km": "t.distance_km",
            "avg_speed_kmh": "t.avg_speed_kmh",
            "sec_per_km": "t.sec_per_km",
            "estimated_fare_usd": "t.estimated_fare_usd",
            "passenger_count": "t.passenger_count",
        }
        order_col = allowed_sorts.get(sort_by, "t.pickup_datetime")
        order_dir = "ASC" if sort_dir == "asc" else "DESC"
        offset = (page - 1) * page_size

        conn = _conn()
        try:
            total = conn.execute(
                f"SELECT COUNT(*) {BASE_TRIP_JOINS} WHERE {where_sql}",
                params,
            ).fetchone()[0]

            rows = conn.execute(
                f"""
                SELECT
                    t.trip_id,
                    t.pickup_datetime,
                    t.dropoff_datetime,
                    v.vendor_name,
                    pz.zone_name AS pickup_zone,
                    pz.borough AS pickup_borough,
                    dz.zone_name AS dropoff_zone,
                    dz.borough AS dropoff_borough,
                    t.passenger_count,
                    t.trip_duration_sec,
                    t.distance_km,
                    t.avg_speed_kmh,
                    t.sec_per_km,
                    t.estimated_fare_usd,
                    ts.period_label,
                    ts.is_weekend
                {BASE_TRIP_JOINS}
                WHERE {where_sql}
                ORDER BY {order_col} {order_dir}
                LIMIT ? OFFSET ?
                """,
                params + [page_size, offset],
            ).fetchall()

            return jsonify({
                "page": page,
                "page_size": page_size,
                "total": total,
                "total_pages": (total + page_size - 1) // page_size if total else 0,
                "trips": [dict(r) for r in rows],
            })
        finally:
            conn.close()

    @app.route("/api/trips/<trip_id>")
    def trip_detail(trip_id: str):
        """Return full detail for a single trip record."""
        conn = _conn()
        try:
            row = conn.execute(
                f"""
                SELECT
                    t.*,
                    v.vendor_name,
                    pz.zone_name AS pickup_zone,
                    pz.borough AS pickup_borough,
                    dz.zone_name AS dropoff_zone,
                    dz.borough AS dropoff_borough,
                    ts.hour_of_day,
                    ts.day_of_week,
                    ts.is_weekend,
                    ts.period_label
                {BASE_TRIP_JOINS}
                WHERE t.trip_id = ?
                """,
                (trip_id,),
            ).fetchone()
            if not row:
                return jsonify({"error": "Trip not found"}), 404
            return jsonify(dict(row))
        finally:
            conn.close()

    @app.route("/api/etl-report")
    def etl_report():
        """Return the latest ETL cleaning & exclusion transparency report."""
        conn = _conn()
        try:
            row = conn.execute(
                "SELECT run_id, started_at, completed_at, source_file, "
                "total_rows, valid_rows, excluded_rows, summary_json "
                "FROM etl_runs ORDER BY run_id DESC LIMIT 1"
            ).fetchone()
            if not row:
                return jsonify({"status": "no_runs"})
            payload = dict(row)
            payload["details"] = json.loads(payload.pop("summary_json"))
            return jsonify(payload)
        finally:
            conn.close()

    return app


if __name__ == "__main__":
    app = create_app()
    port = int(os.environ.get("PORT", "5000"))
    print(f"NYC Urban Mobility Dashboard running at http://127.0.0.1:{port}")
    app.run(host="127.0.0.1", port=port, debug=False)
