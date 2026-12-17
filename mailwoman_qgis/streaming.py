# SPDX-License-Identifier: GPL-2.0-or-later
"""Bounded streaming chunk pipeline, LRU cache, and throttled progress reporting.

This module does not import QGIS or PyQt so streaming invariants (bounded memory,
lazy iteration, concurrency, cancellation, and progress throttling) can be verified
directly with pure-Python unit tests.
"""

from __future__ import annotations

import itertools
import threading
import time
from collections import OrderedDict, deque
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Generic, TypeVar

T = TypeVar("T")
R = TypeVar("R")
K = TypeVar("K")
V = TypeVar("V")


def iter_chunks(items: Iterable[T], chunk_size: int) -> Iterator[list[T]]:
    """Lazily yield lists of at most ``chunk_size`` items from ``items``.

    Never materializes the full source iterable into memory.
    """
    if chunk_size < 1:
        raise ValueError("chunk_size must be at least 1")
    iterator = iter(items)
    while True:
        chunk = list(itertools.islice(iterator, chunk_size))
        if not chunk:
            return
        yield chunk


class BoundedLRUCache(Generic[K, V]):
    """Thread-safe bounded LRU cache for deduplicating repeated queries across chunks."""

    def __init__(self, maxsize: int = 10_000) -> None:
        if maxsize < 0:
            raise ValueError("maxsize must be non-negative")
        self._maxsize = maxsize
        self._lock = threading.Lock()
        self._data: OrderedDict[K, V] = OrderedDict()

    def get(self, key: K) -> tuple[bool, V | None]:
        if self._maxsize == 0:
            return False, None
        with self._lock:
            if key not in self._data:
                return False, None
            self._data.move_to_end(key)
            return True, self._data[key]

    def put(self, key: K, value: V) -> None:
        if self._maxsize == 0:
            return
        with self._lock:
            if key in self._data:
                self._data.move_to_end(key)
            self._data[key] = value
            while len(self._data) > self._maxsize:
                self._data.popitem(last=False)

    def __len__(self) -> int:
        with self._lock:
            return len(self._data)


class ProgressThrottler:
    """Rate-limit progress callbacks to at most every 1% or 100 ms."""

    def __init__(
        self,
        callback: Callable[[float], None],
        *,
        min_delta_percent: float = 1.0,
        min_interval_s: float = 0.1,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._callback = callback
        self._min_delta = min_delta_percent
        self._min_interval = min_interval_s
        self._clock = clock
        self._last_percent: float = -1.0
        self._last_time: float = 0.0

    def update(self, percent: float, *, force: bool = False) -> bool:
        clamped = max(0.0, min(100.0, float(percent)))
        now = self._clock()
        if (
            force
            or self._last_percent < 0.0
            or clamped >= 100.0
            and self._last_percent < 100.0
            or (clamped - self._last_percent) >= self._min_delta
            or (now - self._last_time) >= self._min_interval
        ):
            self._last_percent = clamped
            self._last_time = now
            self._callback(clamped)
            return True
        return False


def stream_batches(
    chunks: Iterable[list[T]],
    process_chunk: Callable[[list[T]], R],
    on_result: Callable[[list[T], R], None],
    *,
    max_workers: int = 4,
    max_in_flight: int | None = None,
    is_canceled: Callable[[], bool] = lambda: False,
) -> bool:
    """Process lazily pulled chunks with bounded in-flight concurrency in deterministic order.

    At most ``max_in_flight`` chunks (defaults to ``max(2, max_workers * 2)``) are pulled
    ahead from ``chunks`` at any moment, guaranteeing bounded memory even on multi-million
    row tables. ``on_result`` is always invoked on the caller's thread in chunk arrival order.

    Returns ``True`` if all chunks completed, or ``False`` if stopped early by cancellation.
    """
    workers = max(1, int(max_workers))
    window = max(1, int(max_in_flight)) if max_in_flight is not None else max(2, workers * 2)

    if workers == 1:
        for chunk in chunks:
            if is_canceled():
                return False
            result = process_chunk(chunk)
            if is_canceled():
                return False
            on_result(chunk, result)
        return True

    chunk_iter = iter(chunks)
    pending: deque[tuple[list[T], Future[R]]] = deque()
    exhausted = False

    def _cancel_pending() -> None:
        for _, fut in pending:
            fut.cancel()
        pending.clear()

    with ThreadPoolExecutor(max_workers=workers) as executor:
        try:
            while True:
                while not exhausted and len(pending) < window:
                    if is_canceled():
                        _cancel_pending()
                        return False
                    try:
                        chunk = next(chunk_iter)
                    except StopIteration:
                        exhausted = True
                        break
                    pending.append((chunk, executor.submit(process_chunk, chunk)))

                if not pending:
                    return True

                chunk, future = pending.popleft()
                if is_canceled():
                    future.cancel()
                    _cancel_pending()
                    return False

                result = future.result()
                if is_canceled():
                    _cancel_pending()
                    return False

                on_result(chunk, result)
        except Exception:
            _cancel_pending()
            raise
