"""Phase timing shared by orchestration and browser analysis."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from time import perf_counter


class PhaseTimer:
    """Lightweight accumulator for scanner phase durations (milliseconds)."""

    def __init__(self) -> None:
        self.phases: dict[str, float] = {}
        self.counts: dict[str, int] = {}

    def add(self, name: str, duration_ms: float) -> None:
        self.phases[name] = self.phases.get(name, 0.0) + max(duration_ms, 0.0)
        self.counts[name] = self.counts.get(name, 0) + 1

    def count(self, name: str, amount: int = 1) -> None:
        self.counts[name] = self.counts.get(name, 0) + amount

    @contextmanager
    def measure(self, name: str):
        start = perf_counter()
        try:
            yield
        finally:
            self.add(name, (perf_counter() - start) * 1000)

    def snapshot(self) -> dict[str, float]:
        snapshot = {name: round(value, 2) for name, value in sorted(self.phases.items())}
        snapshot.update(
            {f"{name}_count": float(value) for name, value in sorted(self.counts.items())}
        )
        return snapshot


_active_timer: ContextVar[PhaseTimer | None] = ContextVar(
    "scan_phase_timer", default=None
)


@contextmanager
def _measure_phase(name: str):
    """Measure a scanner phase into the active timer, when one is recording."""
    timer = _active_timer.get()
    if timer is None:
        yield
        return
    start = perf_counter()
    try:
        yield
    finally:
        timer.add(name, (perf_counter() - start) * 1000)


def _count_scanned_page() -> None:
    timer = _active_timer.get()
    if timer is not None:
        timer.count("page")
