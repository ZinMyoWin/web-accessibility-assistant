"""Scanner runtime limits and render settings."""

from __future__ import annotations

import os


DEFAULT_WCAG_STANDARD = "wcag21aa"


DEFAULT_RENDER_IDLE_TIMEOUT_MS = 1500


# How long the page must stay unchanged before it counts as finished.
DEFAULT_RENDER_QUIET_MS = 500


# Optional extra wait after the page became quiet.
DEFAULT_RENDER_SETTLE_MS = 0


DEFAULT_MAX_SCREENSHOTS = 20


DEFAULT_PAGE_CONCURRENCY = 2


MAX_PAGE_CONCURRENCY = 4


# A second open tab needs memory. Smaller servers stay with one tab.
MIN_MEMORY_FOR_CONCURRENCY = 1024**3


_CONTAINER_MEMORY_LIMIT_FILES = (
    "/sys/fs/cgroup/memory.max",
    "/sys/fs/cgroup/memory/memory.limit_in_bytes",
)


DEFAULT_MAX_SCAN_SECONDS = 240.0


_ENV_FALSE_VALUES = {"0", "false", "no", "off"}


def _get_env_int(name: str, default: int, *, minimum: int = 0) -> int:
    raw_value = os.getenv(name, "").strip()
    if not raw_value:
        return default
    try:
        return max(int(raw_value), minimum)
    except ValueError:
        return default


def _get_env_float(name: str, default: float, *, minimum: float = 0.0) -> float:
    raw_value = os.getenv(name, "").strip()
    if not raw_value:
        return default
    try:
        return max(float(raw_value), minimum)
    except ValueError:
        return default


def render_idle_timeout_ms() -> int:
    return _get_env_int(
        "SCAN_RENDER_IDLE_TIMEOUT_MS", DEFAULT_RENDER_IDLE_TIMEOUT_MS, minimum=250
    )


def render_settle_ms() -> int:
    return _get_env_int("SCAN_RENDER_SETTLE_MS", DEFAULT_RENDER_SETTLE_MS, minimum=0)


def render_quiet_ms() -> int:
    return _get_env_int("SCAN_RENDER_QUIET_MS", DEFAULT_RENDER_QUIET_MS, minimum=0)


def page_concurrency() -> int:
    """How many pages of one crawl may be open at the same time.

    ``1`` loads and checks one page after the other. With ``2`` the next page
    already loads while the current one is checked.
    """
    default = DEFAULT_PAGE_CONCURRENCY
    memory_limit = _container_memory_limit()
    if memory_limit is not None and memory_limit < MIN_MEMORY_FOR_CONCURRENCY:
        default = 1
    return min(
        _get_env_int("SCAN_PAGE_CONCURRENCY", default, minimum=1), MAX_PAGE_CONCURRENCY
    )


def _container_memory_limit() -> int | None:
    """Memory limit of the container in bytes, or None when there is no limit."""
    for path in _CONTAINER_MEMORY_LIMIT_FILES:
        try:
            with open(path, encoding="ascii") as limit_file:
                return int(limit_file.read().strip())
        except (OSError, ValueError):
            continue
    return None


def max_screenshots_per_page() -> int:
    return _get_env_int("SCAN_MAX_SCREENSHOTS", DEFAULT_MAX_SCREENSHOTS, minimum=0)


def max_scan_seconds() -> float:
    return _get_env_float("SCAN_MAX_SECONDS", DEFAULT_MAX_SCAN_SECONDS, minimum=0.0)
