from __future__ import annotations

import threading
import time
import tracemalloc
from dataclasses import dataclass

import psutil


@dataclass(frozen=True)
class MemorySnapshot:
    peak_python_tracked_mb: float
    peak_rss_mb: float
    rss_sampling_method: str = "sampled"


class MemorySampler:
    def __init__(self, interval_seconds: float = 0.05) -> None:
        self._interval_seconds = interval_seconds
        self._process = psutil.Process()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._peak_rss_bytes = 0
        self._tracing_was_active = False
        self.snapshot = MemorySnapshot(peak_python_tracked_mb=0.0, peak_rss_mb=0.0)

    def _sample_loop(self) -> None:
        while not self._stop_event.wait(self._interval_seconds):
            rss = int(self._process.memory_info().rss)
            if rss > self._peak_rss_bytes:
                self._peak_rss_bytes = rss

    def __enter__(self) -> MemorySampler:
        self._tracing_was_active = tracemalloc.is_tracing()
        if not self._tracing_was_active:
            tracemalloc.start()
        else:
            tracemalloc.reset_peak()
        self._peak_rss_bytes = int(self._process.memory_info().rss)
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._sample_loop, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=1.0)
        final_rss = int(self._process.memory_info().rss)
        if final_rss > self._peak_rss_bytes:
            self._peak_rss_bytes = final_rss
        _, peak_py_bytes = tracemalloc.get_traced_memory()
        if not self._tracing_was_active:
            tracemalloc.stop()
        self.snapshot = MemorySnapshot(
            peak_python_tracked_mb=round(peak_py_bytes / (1024.0 * 1024.0), 2),
            peak_rss_mb=round(self._peak_rss_bytes / (1024.0 * 1024.0), 2),
            rss_sampling_method="sampled",
        )


def measure_wall_ms(started_at: float) -> int:
    return max(round((time.perf_counter() - started_at) * 1000), 0)
