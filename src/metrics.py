"""Per-stage turn latency metrics (M10).

Lesson #12: latency is death-by-a-thousand-cuts and must be MEASURED from logs,
not assumed. ``TurnMetrics`` times each stage of a turn and logs a single line
(``[latency] guard=… extract=… route=… total=…ms``) plus feeds a rolling p50
so regressions are visible per call and in aggregate.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from statistics import median

from loguru import logger


class TurnMetrics:
    def __init__(self) -> None:
        self.stages: dict[str, float] = {}

    @contextmanager
    def stage(self, name: str) -> Iterator[None]:
        t0 = time.monotonic()
        try:
            yield
        finally:
            self.stages[name] = (time.monotonic() - t0) * 1000.0

    def add(self, name: str, ms: float) -> None:
        self.stages[name] = ms

    def total_ms(self) -> float:
        return sum(self.stages.values())

    def log(self, prefix: str = "") -> None:
        parts = " ".join(f"{k}={v:.0f}ms" for k, v in self.stages.items())
        logger.info(f"[latency] {prefix}{parts} total={self.total_ms():.0f}ms")


class LatencyStats:
    """Rolling per-stage latency samples with p50/p95 readouts."""

    def __init__(self) -> None:
        self._samples: dict[str, list[float]] = {}

    def record(self, metrics: TurnMetrics) -> None:
        for name, ms in {**metrics.stages, "total": metrics.total_ms()}.items():
            self._samples.setdefault(name, []).append(ms)

    def p50(self, stage: str = "total") -> float:
        s = self._samples.get(stage) or []
        return median(s) if s else 0.0

    def p95(self, stage: str = "total") -> float:
        s = sorted(self._samples.get(stage) or [])
        if not s:
            return 0.0
        return s[min(len(s) - 1, round(0.95 * (len(s) - 1)))]

    def summary(self) -> dict[str, dict[str, float]]:
        return {
            stage: {"p50": self.p50(stage), "p95": self.p95(stage), "n": len(s)}
            for stage, s in self._samples.items()
        }
