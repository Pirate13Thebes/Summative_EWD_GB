"""End-to-end tests for ETL cleaning, SQLite loading, and Flask API endpoints."""

from pathlib import Path
import sys
import tempfile
import unittest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from backend.app import create_app
from backend.etl.cleaner import clean_record
from backend.etl.pipeline import run_etl
from scripts.generate_sample_data import generate_sample_csv


class TestETLAndAPI(unittest.TestCase):
    def test_clean_record_valid_and_exclusions(self):
        seen = set()
        valid_row = {
            "id": "id0001",
            "vendor_id": "2",
            "pickup_datetime": "2016-03-14 08:15:00",
            "dropoff_datetime": "2016-03-14 08:30:00",
            "passenger_count": "2",
            "pickup_longitude": "-73.9857",
            "pickup_latitude": "40.7484",
            "dropoff_longitude": "-73.9566",
            "dropoff_latitude": "40.7736",
            "store_and_fwd_flag": "N",
            "trip_duration": "900",
        }
        cleaned, reason = clean_record(valid_row, seen)
        self.assertIsNone(reason)
        self.assertIsNotNone(cleaned)
        self.assertEqual(cleaned[0], "id0001")

        # Duplicate ID rejected
        _, dup_reason = clean_record(valid_row, seen)
        self.assertEqual(dup_reason, "duplicate_trip_id")

        # Out-of-NYC coordinates rejected
        bad_coords = dict(valid_row, id="id0002", pickup_latitude="0.0", pickup_longitude="0.0")
        _, coord_reason = clean_record(bad_coords, seen)
        self.assertEqual(coord_reason, "coordinates_outside_nyc")

        # Zero passengers rejected
        bad_pax = dict(valid_row, id="id0003", passenger_count="0")
        _, pax_reason = clean_record(bad_pax, seen)
        self.assertEqual(pax_reason, "passenger_count_out_of_range")

    def test_full_pipeline_and_api_endpoints(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            csv_path = tmp / "mini_train.csv"
            db_path = tmp / "test_nyc.db"

            generate_sample_csv(csv_path, num_rows=600, seed=7)
            summary = run_etl(csv_path, db_path=db_path, reset_trips=True)

            self.assertEqual(summary["total_rows"], 600)
            self.assertGreater(summary["valid_rows"], 500)
            self.assertGreater(summary["excluded_rows"], 0)

            app = create_app(db_path=db_path)
            client = app.test_client()

            for endpoint in [
                "/api/health",
                "/api/metadata",
                "/api/summary",
                "/api/analytics/hourly",
                "/api/analytics/zones",
                "/api/analytics/top-routes?k=5&rank_by=trip_count",
                "/api/analytics/anomalies?metric=sec_per_km",
                "/api/analytics/distributions",
                "/api/analytics/heatmap",
                "/api/analytics/comparisons",
                "/api/analytics/estimate-route?pickup_zone_id=1&dropoff_zone_id=12&hour=18&day_type=weekday",
                "/api/trips?page=1&page_size=10&sort_by=avg_speed_kmh&sort_dir=desc",
                "/api/trips/export",
                "/api/etl-report",
            ]:
                resp = client.get(endpoint)
                self.assertEqual(resp.status_code, 200, f"Failed on {endpoint}")

            trips_data = client.get("/api/trips?page=1&page_size=5").get_json()
            self.assertGreater(len(trips_data["trips"]), 0)
            first_id = trips_data["trips"][0]["trip_id"]
            detail_resp = client.get(f"/api/trips/{first_id}")
            self.assertEqual(detail_resp.status_code, 200)


if __name__ == "__main__":
    unittest.main()
