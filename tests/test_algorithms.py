"""Unit tests for custom pure-Python algorithms (MinHeap, MergeSort, IQR Anomaly Detector)."""

from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from backend.algorithms.custom_analytics import (
    MinHeap,
    detect_iqr_anomalies,
    merge_sort,
    top_k_by_key,
)


class TestCustomAlgorithms(unittest.TestCase):
    def test_min_heap_push_pop_order(self):
        heap = MinHeap()
        for val in [15, 3, 22, 1, 9, 3, 7]:
            heap.push(val, f"item_{val}")
        popped = [heap.pop()[0] for _ in range(len(heap))]
        self.assertEqual(popped, [1, 3, 3, 7, 9, 15, 22])

    def test_top_k_by_key_returns_descending_top_k(self):
        records = [
            {"route": "A", "trips": 40},
            {"route": "B", "trips": 120},
            {"route": "C", "trips": 85},
            {"route": "D", "trips": 310},
            {"route": "E", "trips": 15},
            {"route": "F", "trips": 200},
        ]
        top3 = top_k_by_key(records, k=3, key_fn=lambda r: r["trips"])
        self.assertEqual([r["route"] for r in top3], ["D", "F", "B"])

    def test_merge_sort_ascending_and_descending(self):
        data = [{"id": 1, "v": 42}, {"id": 2, "v": 5}, {"id": 3, "v": 19}, {"id": 4, "v": 5}]
        asc = merge_sort(data, key_fn=lambda x: x["v"], reverse=False)
        self.assertEqual([x["v"] for x in asc], [5, 5, 19, 42])
        # Verify stability on ties
        self.assertEqual([x["id"] for x in asc[:2]], [2, 4])

        desc = merge_sort(data, key_fn=lambda x: x["v"], reverse=True)
        self.assertEqual([x["v"] for x in desc], [42, 19, 5, 5])

    def test_detect_iqr_anomalies_flags_extreme_outliers(self):
        trips = [{"trip_id": f"t{i}", "sec_per_km": 180.0 + (i % 20)} for i in range(50)]
        trips.append({"trip_id": "gridlock_1", "sec_per_km": 950.0})
        trips.append({"trip_id": "gridlock_2", "sec_per_km": 1200.0})

        report = detect_iqr_anomalies(trips, metric_key="sec_per_km", top_n=5)
        self.assertEqual(report["sample_size"], 52)
        self.assertGreaterEqual(report["anomaly_count"], 2)
        top_ids = [t["trip_id"] for t in report["top_anomalies"][:2]]
        self.assertEqual(top_ids, ["gridlock_2", "gridlock_1"])


if __name__ == "__main__":
    unittest.main()
