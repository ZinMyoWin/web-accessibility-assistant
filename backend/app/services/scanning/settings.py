"""Scanner runtime limits and render settings."""

from __future__ import annotations

import os


DEFAULT_WCAG_STANDARD = "wcag21aa"


DEFAULT_RENDER_IDLE_TIMEOUT_MS = 1500


DEFAULT_RENDER_SETTLE_MS = 100


DEFAULT_MAX_SCREENSHOTS = 10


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


def max_screenshots_per_page() -> int:
    return _get_env_int("SCAN_MAX_SCREENSHOTS", DEFAULT_MAX_SCREENSHOTS, minimum=0)


def max_scan_seconds() -> float:
    return _get_env_float("SCAN_MAX_SECONDS", DEFAULT_MAX_SCAN_SECONDS, minimum=0.0)
