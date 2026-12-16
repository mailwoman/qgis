# SPDX-License-Identifier: GPL-2.0-or-later
"""Pure-Python unit tests verifying bounded streaming windows, concurrency, and throttling."""

from __future__ import annotations

import threading
import time
import unittest

from mailwoman_qgis.streaming import BoundedLRUCache, ProgressThrottler, iter_chunks, stream_batches


class TestStreamingPipeline(unittest.TestCase):
    def test_generator_is_not_materialized_upfront(self) -> None:
        total_items = 200
        chunk_size = 10
        max_in_flight = 3
        pulled = 0
        max_lead = 0
        written = 0

        def lazy_source():
            nonlocal pulled
            for i in range(total_items):
                pulled += 1
                yield i

        def process_chunk(chunk: list[int]) -> list[int]:
            time.sleep(0.002)
            return [x * 2 for x in chunk]

        def on_result(chunk: list[int], doubled: list[int]) -> None:
            nonlocal written, max_lead
            self.assertEqual(doubled, [x * 2 for x in chunk])
            lead = pulled - written
            max_lead = max(max_lead, lead)
            written += len(chunk)

        completed = stream_batches(
            iter_chunks(lazy_source(), chunk_size),
            process_chunk,
            on_result,
            max_workers=2,
            max_in_flight=max_in_flight,
        )
        self.assertTrue(completed)
        self.assertEqual(written, total_items)
        # Never materialized all 200 items at once; lead stays bounded by window size.
        self.assertLessEqual(max_lead, max_in_flight * chunk_size)

    def test_concurrent_execution_preserves_order_and_uses_multiple_threads(self) -> None:
        worker_threads: set[int] = set()
        lock = threading.Lock()
        received: list[int] = []

        def process_chunk(chunk: list[int]) -> list[int]:
            with lock:
                worker_threads.add(threading.get_ident())
            # Reverse sleep timing so later chunks finish faster than earlier chunks.
            time.sleep(0.015 if chunk[0] % 20 == 0 else 0.002)
            return chunk

        def on_result(chunk: list[int], result: list[int]) -> None:
            received.extend(result)

        completed = stream_batches(
            iter_chunks(range(100), 10),
            process_chunk,
            on_result,
            max_workers=4,
        )
        self.assertTrue(completed)
        self.assertEqual(received, list(range(100)))
        self.assertGreater(len(worker_threads), 1)

    def test_cancellation_stops_pulling_remaining_chunks(self) -> None:
        pulled = 0
        canceled = False
        written_chunks = 0

        def lazy_source():
            nonlocal pulled
            for i in range(500):
                pulled += 1
                yield i

        def on_result(chunk: list[int], result: list[int]) -> None:
            nonlocal canceled, written_chunks
            written_chunks += 1
            if written_chunks == 2:
                canceled = True

        completed = stream_batches(
            iter_chunks(lazy_source(), 10),
            lambda c: c,
            on_result,
            max_workers=2,
            max_in_flight=2,
            is_canceled=lambda: canceled,
        )
        self.assertFalse(completed)
        self.assertEqual(written_chunks, 2)
        self.assertLess(pulled, 100)

    def test_progress_throttler_limits_callback_frequency(self) -> None:
        now = 0.0
        emitted: list[float] = []

        def clock() -> float:
            return now

        throttler = ProgressThrottler(emitted.append, min_delta_percent=1.0, min_interval_s=0.1, clock=clock)
        for i in range(1, 10_001):
            now += 0.0001
            throttler.update(100.0 * i / 10_000)

        self.assertGreaterEqual(len(emitted), 95)
        self.assertLessEqual(len(emitted), 115)
        self.assertEqual(emitted[-1], 100.0)

    def test_bounded_lru_cache_eviction(self) -> None:
        cache: BoundedLRUCache[str, int] = BoundedLRUCache(maxsize=2)
        cache.put("a", 1)
        cache.put("b", 2)
        self.assertEqual(cache.get("a"), (True, 1))
        cache.put("c", 3)  # evicts "b"
        self.assertEqual(cache.get("b"), (False, None))
        self.assertEqual(cache.get("a"), (True, 1))
        self.assertEqual(cache.get("c"), (True, 3))
        self.assertEqual(len(cache), 2)


if __name__ == "__main__":
    unittest.main()
