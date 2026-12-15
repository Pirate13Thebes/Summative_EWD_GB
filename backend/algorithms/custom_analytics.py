"""Custom algorithms and data structures implemented from scratch in pure Python.

Strictly avoids built-in sorting/heap/counting libraries (no heapq, sorted, .sort,
Counter, statistics, or numpy).

Implemented components:
1. MinHeap (Binary Min-Heap) & top_k_by_key()
   - Solves streaming Top-K corridor/trip ranking in O(N log K) time, O(K) space.
2. merge_sort()
   - Deterministic O(N log N) time, O(N) space divide-and-conquer sort.
3. detect_iqr_anomalies()
   - Combines custom merge_sort (for exact quartiles Q1/Q2/Q3) with custom MinHeap
     Top-K extraction to identify and rank urban traffic / speed anomalies.
"""

from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple


class MinHeap:
    """Array-backed binary min-heap keyed by numeric priority.

    Each node is stored as a tuple: (priority_score, tie_breaker_index, payload).
    Parent index of i: (i - 1) // 2
    Left child of i:   2 * i + 1
    Right child of i:  2 * i + 2

    Time Complexity:
        - push:         O(log K)
        - pop:          O(log K)
        - replace_root: O(log K)
        - peek:         O(1)
    Space Complexity:
        - O(K) where K is the number of elements stored in the heap.
    """

    def __init__(self) -> None:
        self._data: List[Tuple[float, int, Any]] = []
        self._seq: int = 0

    def __len__(self) -> int:
        return len(self._data)

    def peek(self) -> Optional[Tuple[float, int, Any]]:
        """Return the minimum (score, seq, payload) tuple without removing it."""
        if not self._data:
            return None
        return self._data[0]

    def push(self, score: float, payload: Any) -> None:
        """Insert a new item and restore heap invariant by sifting up."""
        self._seq += 1
        self._data.append((score, self._seq, payload))
        self._sift_up(len(self._data) - 1)

    def pop(self) -> Tuple[float, int, Any]:
        """Remove and return the minimum element, then restore heap invariant."""
        if not self._data:
            raise IndexError("Cannot pop from an empty MinHeap")
        root = self._data[0]
        last = self._data.pop()
        if self._data:
            self._data[0] = last
            self._sift_down(0)
        return root

    def replace_root(self, score: float, payload: Any) -> None:
        """Replace the root element and sift down in a single O(log K) pass."""
        self._seq += 1
        if not self._data:
            self._data.append((score, self._seq, payload))
            return
        self._data[0] = (score, self._seq, payload)
        self._sift_down(0)

    def _sift_up(self, idx: int) -> None:
        while idx > 0:
            parent = (idx - 1) // 2
            if self._is_less(idx, parent):
                self._data[idx], self._data[parent] = self._data[parent], self._data[idx]
                idx = parent
            else:
                break

    def _sift_down(self, idx: int) -> None:
        size = len(self._data)
        while True:
            left = 2 * idx + 1
            right = 2 * idx + 2
            smallest = idx

            if left < size and self._is_less(left, smallest):
                smallest = left
            if right < size and self._is_less(right, smallest):
                smallest = right

            if smallest != idx:
                self._data[idx], self._data[smallest] = self._data[smallest], self._data[idx]
                idx = smallest
            else:
                break

    def _is_less(self, i: int, j: int) -> bool:
        a = self._data[i]
        b = self._data[j]
        if a[0] != b[0]:
            return a[0] < b[0]
        return a[1] < b[1]


def top_k_by_key(
    records: Iterable[Any],
    k: int,
    key_fn: Callable[[Any], float],
) -> List[Any]:
    """Extract the Top-K highest-scoring records using a bounded MinHeap.

    Pseudo-code:
        heap <- empty MinHeap
        for record in records:
            score <- key_fn(record)
            if len(heap) < k:
                heap.push(score, record)
            else if score > heap.peek().score:
                heap.replace_root(score, record)
        result <- empty list of size len(heap)
        for i from len(heap) - 1 down to 0:
            result[i] <- heap.pop().payload
        return result

    Complexity:
        Time:  O(N log K)
        Space: O(K)
    """
    if k <= 0:
        return []

    heap = MinHeap()
    for record in records:
        score = float(key_fn(record))
        if len(heap) < k:
            heap.push(score, record)
        else:
            root = heap.peek()
            if root is not None and score > root[0]:
                heap.replace_root(score, record)

    # Popping from min-heap yields ascending order; fill result from back to front
    count = len(heap)
    result: List[Any] = [None] * count
    for idx in range(count - 1, -1, -1):
        _, _, payload = heap.pop()
        result[idx] = payload
    return result


def merge_sort(
    items: List[Any],
    key_fn: Callable[[Any], Any],
    reverse: bool = False,
) -> List[Any]:
    """Stable divide-and-conquer Merge Sort implemented from scratch.

    Pseudo-code:
        function MERGE_SORT(A):
            if length(A) <= 1: return copy(A)
            mid <- length(A) // 2
            left <- MERGE_SORT(A[0..mid])
            right <- MERGE_SORT(A[mid..n])
            return MERGE(left, right)

    Complexity:
        Time:  O(N log N) worst, average, and best case
        Space: O(N) auxiliary space
    """
    n = len(items)
    if n <= 1:
        return list(items)

    mid = n // 2
    left = merge_sort(items[:mid], key_fn=key_fn, reverse=reverse)
    right = merge_sort(items[mid:], key_fn=key_fn, reverse=reverse)
    return _merge(left, right, key_fn=key_fn, reverse=reverse)


def _merge(
    left: List[Any],
    right: List[Any],
    key_fn: Callable[[Any], Any],
    reverse: bool,
) -> List[Any]:
    merged: List[Any] = []
    i = 0
    j = 0
    len_l = len(left)
    len_r = len(right)

    while i < len_l and j < len_r:
        k_left = key_fn(left[i])
        k_right = key_fn(right[j])
        take_left = (k_left >= k_right) if reverse else (k_left <= k_right)
        if take_left:
            merged.append(left[i])
            i += 1
        else:
            merged.append(right[j])
            j += 1

    while i < len_l:
        merged.append(left[i])
        i += 1
    while j < len_r:
        merged.append(right[j])
        j += 1

    return merged


def _percentile_from_sorted(sorted_values: List[float], p: float) -> float:
    """Linear-interpolated percentile on an already-sorted list (p in [0, 100])."""
    n = len(sorted_values)
    if n == 0:
        return 0.0
    if n == 1:
        return sorted_values[0]
    rank = (p / 100.0) * (n - 1)
    lo = int(rank)
    hi = lo + 1 if lo + 1 < n else lo
    frac = rank - lo
    return sorted_values[lo] + frac * (sorted_values[hi] - sorted_values[lo])


def detect_iqr_anomalies(
    trips: List[Dict[str, Any]],
    metric_key: str = "sec_per_km",
    multiplier: float = 1.5,
    top_n: int = 20,
) -> Dict[str, Any]:
    """Detect statistical anomalies using custom Merge Sort + Tukey's IQR fences.

    Uses:
      1. Custom merge_sort() to order metric values in O(N log N)
      2. Exact Q1, Median, Q3, IQR calculation
      3. Custom MinHeap top_k_by_key() to extract the most extreme anomalies in O(M log K)

    Returns summary statistics, fences, total anomaly count, and top-N extreme trips.
    """
    if not trips:
        return {
            "metric": metric_key,
            "sample_size": 0,
            "q1": 0.0,
            "median": 0.0,
            "q3": 0.0,
            "iqr": 0.0,
            "lower_fence": 0.0,
            "upper_fence": 0.0,
            "anomaly_count": 0,
            "anomaly_rate_pct": 0.0,
            "top_anomalies": [],
        }

    values = [float(t[metric_key]) for t in trips]
    sorted_vals = merge_sort(values, key_fn=lambda x: x, reverse=False)

    q1 = _percentile_from_sorted(sorted_vals, 25.0)
    median = _percentile_from_sorted(sorted_vals, 50.0)
    q3 = _percentile_from_sorted(sorted_vals, 75.0)
    iqr = q3 - q1

    lower_fence = max(0.0, q1 - multiplier * iqr)
    upper_fence = q3 + multiplier * iqr

    anomalies: List[Dict[str, Any]] = []
    for trip in trips:
        val = float(trip[metric_key])
        if val > upper_fence or val < lower_fence:
            deviation = (val - upper_fence) if val > upper_fence else (lower_fence - val)
            enriched = dict(trip)
            enriched["anomaly_type"] = "high" if val > upper_fence else "low"
            enriched["fence_deviation"] = round(deviation, 2)
            anomalies.append(enriched)

    top_anomalies = top_k_by_key(
        anomalies,
        k=top_n,
        key_fn=lambda item: float(item["fence_deviation"]),
    )

    sample_size = len(trips)
    return {
        "metric": metric_key,
        "sample_size": sample_size,
        "q1": round(q1, 2),
        "median": round(median, 2),
        "q3": round(q3, 2),
        "iqr": round(iqr, 2),
        "lower_fence": round(lower_fence, 2),
        "upper_fence": round(upper_fence, 2),
        "anomaly_count": len(anomalies),
        "anomaly_rate_pct": round((len(anomalies) / sample_size) * 100.0, 2),
        "top_anomalies": top_anomalies,
    }
