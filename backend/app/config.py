"""Application settings read from the process environment."""

from __future__ import annotations

import os


LOCAL_CORS_ORIGINS = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:3001",
    "http://127.0.0.1:3001",
]


SCAN_EXECUTION_MODE_BACKGROUND = "background"


SCAN_EXECUTION_MODE_WORKER = "worker"


def get_scan_worker_stale_after_seconds() -> int:
    raw_value = os.getenv("SCAN_WORKER_STALE_AFTER_SECONDS", "").strip()
    try:
        return max(int(raw_value), 30)
    except ValueError:
        return 300


def get_allowed_origins() -> list[str]:
    origins = list(LOCAL_CORS_ORIGINS)

    frontend_url = os.getenv("FRONTEND_URL", "").strip()
    if frontend_url:
        origins.append(frontend_url)

    extra_origins = os.getenv("CORS_ALLOWED_ORIGINS", "")
    if extra_origins:
        origins.extend(origin.strip() for origin in extra_origins.split(","))

    deduplicated_origins: list[str] = []
    seen_origins: set[str] = set()

    for origin in origins:
        normalized_origin = origin.rstrip("/")
        if not normalized_origin or normalized_origin in seen_origins:
            continue
        seen_origins.add(normalized_origin)
        deduplicated_origins.append(normalized_origin)

    return deduplicated_origins


def get_allowed_origin_regex() -> str | None:
    allowed_origin_regex = os.getenv("CORS_ALLOWED_ORIGIN_REGEX", "").strip()
    return allowed_origin_regex or None


def get_scan_execution_mode() -> str:
    mode = os.getenv("SCAN_EXECUTION_MODE", SCAN_EXECUTION_MODE_BACKGROUND).strip().lower()
    if mode == SCAN_EXECUTION_MODE_WORKER:
        return SCAN_EXECUTION_MODE_WORKER
    return SCAN_EXECUTION_MODE_BACKGROUND


def get_password_reset_link_logging_enabled() -> bool:
    return os.getenv("PASSWORD_RESET_LOG_LINKS", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
