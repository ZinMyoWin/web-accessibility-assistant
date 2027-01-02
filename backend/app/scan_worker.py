from __future__ import annotations

import json
import logging
import os
import socket
from collections.abc import Callable, Iterator
from contextlib import contextmanager, nullcontext
from datetime import UTC, datetime
from threading import Event, Thread
from time import perf_counter, sleep
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import get_scan_worker_stale_after_seconds
from app.db import get_session_factory
import app.models.auth  # noqa: F401 - register users table for scan_run.user_id FK
from app.models.scan import ScanRun
from app.repositories.scan_repository import (
    claim_next_queued_scan,
    complete_running_scan,
    is_scan_cancel_requested,
    mark_scan_cancelled,
    recover_stale_running_scans,
    refresh_worker_heartbeat,
    retry_or_fail_running_scan,
)
from app.services.axe_scanner import warm_axe_cache
from app.services.scan_jobs import _build_queue_control
from app.services.page_scanner import (
    BrowserSession,
    ScanCancelled,
    ScanError,
    ScanOptions,
    scan_page,
)
from app.services.scan_options_resolver import DEFAULT_WCAG_STANDARD


logger = logging.getLogger("scan-worker")
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))

DEFAULT_POLL_INTERVAL_SECONDS = 0.5
DEFAULT_BROWSER_MAX_JOBS = 250

# A wrong address stays wrong, so it is not tried again. A website that was
# slow or down for a moment gets one more chance. A crash of our own browser
# keeps the scan's full number of attempts.
PERMANENT_ERROR_ATTEMPTS = 1
TEMPORARY_ERROR_ATTEMPTS = 2


def browser_reuse_enabled() -> bool:
    """Return whether the worker should keep one browser across scan jobs."""
    raw_value = os.getenv("SCAN_BROWSER_REUSE_ENABLED", "").strip().lower()
    return raw_value not in {"0", "false", "no", "off"}


def get_browser_max_jobs() -> int:
    """Return how many completed jobs a persistent browser serves before recycling."""
    raw_value = os.getenv("SCAN_BROWSER_MAX_JOBS", "").strip()
    if not raw_value:
        return DEFAULT_BROWSER_MAX_JOBS
    try:
        return max(int(raw_value), 1)
    except ValueError:
        return DEFAULT_BROWSER_MAX_JOBS


def _session_is_healthy(session) -> bool:
    checker = getattr(session, "is_usable", None) or getattr(session, "is_connected", None)
    if checker is None:
        return True
    try:
        return bool(checker())
    except Exception:
        return False


class WorkerBrowserManager:
    """Owns the process-level Playwright browser reused across scan jobs.

    The browser is created lazily, replaced when it disconnects or a job raises
    a browser-level error, proactively recycled after ``SCAN_BROWSER_MAX_JOBS``
    completed jobs (controls memory growth), and closed on worker shutdown.
    When ``SCAN_BROWSER_REUSE_ENABLED`` is false every job falls back to the old
    per-scan create/close behaviour.
    """

    def __init__(self, *, session_factory=None, enabled: bool | None = None, max_jobs: int | None = None) -> None:
        self._session_factory = session_factory or BrowserSession
        self._enabled = browser_reuse_enabled() if enabled is None else bool(enabled)
        self._max_jobs = get_browser_max_jobs() if max_jobs is None else max(int(max_jobs), 1)
        self._session = None
        self._jobs_completed = 0

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def jobs_completed(self) -> int:
        return self._jobs_completed

    def acquire(self):
        """Return a healthy session for the next job, or None when reuse is off."""
        if not self._enabled:
            return None
        if self._session is not None and (
            self._jobs_completed >= self._max_jobs
            or not _session_is_healthy(self._session)
        ):
            self.reset()
        if self._session is None:
            self._session = self._session_factory()
        return self._session

    def warm_up(self) -> None:
        """Open the browser while the worker has nothing to do.

        Opening it takes one to three seconds. Without this, the first user
        after a start, a crash or a recycle would wait for it.
        """
        if self._enabled and self._session is None:
            self.acquire().warm_up()

    def job_finished(self, *, browser_error: bool = False) -> None:
        """Record a finished job; recycle the browser when due or after a crash."""
        if not self._enabled:
            return
        self._jobs_completed += 1
        if browser_error or self._jobs_completed >= self._max_jobs:
            self.reset()

    def reset(self) -> None:
        session = self._session
        self._session = None
        self._jobs_completed = 0
        if session is not None:
            try:
                session.close()
            except Exception:
                logger.warning("failed to close reused browser session", exc_info=True)

    def close(self) -> None:
        self.reset()


def run_worker_loop(*, run_once: bool = False) -> None:
    poll_interval = _get_poll_interval_seconds()
    stale_after_seconds = get_scan_worker_stale_after_seconds()
    worker_id = _get_worker_id()
    session_factory = get_session_factory()
    browser_manager = WorkerBrowserManager()

    if not warm_axe_cache():
        logger.warning("axe-core cache warm-up failed; the first scan may be slower")
    logger.info("scan worker started as %s", worker_id)
    try:
        while True:
            db = session_factory()
            try:
                recovered = recover_stale_running_scans(
                    db,
                    stale_after_seconds=stale_after_seconds,
                )
                if recovered:
                    logger.info("recovered %s stale scan job(s)", recovered)

                scan_run = claim_next_queued_scan(db, worker_id=worker_id)
                if scan_run is None:
                    if run_once:
                        return
                    browser_manager.warm_up()
                    sleep(poll_interval)
                    continue

                logger.info("claimed scan job %s", scan_run.id)
                _run_claimed_scan(
                    db, scan_run, browser_manager=browser_manager, session_factory=session_factory
                )
            finally:
                db.close()

            if run_once:
                return
    finally:
        browser_manager.close()


def _run_claimed_scan(
    db: Session,
    scan_run: ScanRun,
    *,
    browser_manager: WorkerBrowserManager | None = None,
    session_factory: Callable[[], Session] | None = None,
) -> None:
    scan_id = scan_run.id
    worker_attempt = scan_run.worker_attempts
    browser_error = False
    started_at = perf_counter()
    try:
        if is_scan_cancel_requested(db, scan_id, worker_attempt=worker_attempt):
            mark_scan_cancelled(db, scan_id, worker_attempt=worker_attempt)
            return
        browser_session = browser_manager.acquire() if browser_manager is not None else None
        options = _scan_options_from_payload(scan_run.scan_options or {})
        heartbeat = (
            _keep_scan_claim_alive(session_factory, scan_id, worker_attempt, options)
            if session_factory is not None
            else nullcontext()
        )
        with heartbeat as note_progress:
            result = scan_page(
                scan_run.requested_url,
                options,
                _build_queue_control(
                    db, scan_id, worker_attempt=worker_attempt, note_progress=note_progress
                ),
                browser_session=browser_session,
            )
        result.scan_id = str(scan_id)
        _log_scan_timings(scan_run, result, (perf_counter() - started_at) * 1000)
        completed = complete_running_scan(
            db,
            scan_id,
            result=result,
            completed_at=datetime.fromisoformat(result.scanned_at),
            worker_attempt=worker_attempt,
        )
        if completed is not None:
            logger.info("scan job %s ended as %s", scan_id, completed.status)
    except ScanCancelled:
        mark_scan_cancelled(db, scan_id, worker_attempt=worker_attempt)
    except ValueError as exc:
        _fail_scan(
            db, scan_id, str(exc), worker_attempt=worker_attempt,
            attempt_limit=PERMANENT_ERROR_ATTEMPTS,
        )
    except ScanError as exc:
        _fail_scan(
            db, scan_id, exc.message, worker_attempt=worker_attempt,
            attempt_limit=(
                TEMPORARY_ERROR_ATTEMPTS if exc.retryable else PERMANENT_ERROR_ATTEMPTS
            ),
        )
    except Exception:
        browser_error = True
        db.rollback()
        logger.exception("unexpected scan worker failure for job %s", scan_id)
        _fail_scan(
            db, scan_id, "Unexpected error while running queued scan.",
            worker_attempt=worker_attempt,
        )
    finally:
        if browser_manager is not None:
            browser_manager.job_finished(browser_error=browser_error)


@contextmanager
def _keep_scan_claim_alive(
    session_factory: Callable[[], Session],
    scan_id: UUID,
    worker_attempt: int,
    options: ScanOptions,
) -> Iterator[Callable[[], None]]:
    stale_after_seconds = get_scan_worker_stale_after_seconds()
    interval = min(15.0, stale_after_seconds / 3)
    # Allow for navigation and a fallback fetch, then let a quiet claim expire.
    renewal_window = max(stale_after_seconds, 2 * options.page_timeout_ms / 1000)
    last_progress = perf_counter()
    stopped = Event()

    def note_progress() -> None:
        nonlocal last_progress
        last_progress = perf_counter()

    def renew() -> None:
        while not stopped.wait(interval):
            if perf_counter() - last_progress >= renewal_window:
                continue
            try:
                with session_factory() as heartbeat_db:
                    if not refresh_worker_heartbeat(heartbeat_db, scan_id, worker_attempt):
                        return
            except SQLAlchemyError:
                logger.warning("could not renew scan heartbeat for %s", scan_id, exc_info=True)

    # Browser analysis blocks the scan thread. The heartbeat owns its own DB session.
    thread = Thread(target=renew, name="scan-heartbeat", daemon=True)
    thread.start()
    try:
        yield note_progress
    finally:
        stopped.set()
        thread.join(timeout=1)


def _log_scan_timings(scan_run: ScanRun, result, elapsed_ms: float) -> None:
    """Emit one structured JSON line with the scan's phase timings."""
    payload = {
        "scan_id": str(scan_run.id),
        "url": getattr(scan_run, "requested_url", None),
        "mode": getattr(result, "mode", None),
        "pages": getattr(result, "pages_scanned", 0),
        "total_ms": round(float(elapsed_ms), 1),
        "phases": getattr(result, "timings", None) or {},
    }
    logger.info("scan_timing %s", json.dumps(payload, default=str, sort_keys=True))


def _fail_scan(
    db: Session,
    scan_id: UUID,
    message: str,
    *,
    worker_attempt: int,
    attempt_limit: int | None = None,
) -> None:
    scan_run = retry_or_fail_running_scan(
        db,
        scan_id,
        error_message=message,
        failed_at=datetime.now(UTC),
        worker_attempt=worker_attempt,
        attempt_limit=attempt_limit,
    )
    if scan_run is not None:
        logger.info("scan job %s ended as %s after failure: %s", scan_id, scan_run.status, message)


def _scan_options_from_payload(payload: dict[str, object]) -> ScanOptions:
    return ScanOptions(
        mode=str(payload.get("mode") or "multi"),
        page_limit=_int_option(payload, "page_limit", 5),
        crawl_depth=_int_option(payload, "crawl_depth", 3),
        request_delay_ms=_int_option(payload, "request_delay_ms", 250),
        page_timeout_ms=_int_option(payload, "page_timeout_ms", 15000),
        ignored_url_patterns=tuple(_string_list(payload.get("ignored_url_patterns"))),
        stay_within_domain=bool(payload.get("stay_within_domain", True)),
        respect_robots_txt=bool(payload.get("respect_robots_txt", True)),
        skip_previously_scanned_pages=bool(
            payload.get("skip_previously_scanned_pages", True)
        ),
        previously_scanned_urls=frozenset(
            _string_list(payload.get("previously_scanned_urls"))
        ),
        run_browser_analysis_for_multi=True,
        wcag_standard=str(payload.get("wcag_standard") or DEFAULT_WCAG_STANDARD),
        include_best_practices=bool(payload.get("include_best_practices", True)),
    )


def _int_option(payload: dict[str, object], name: str, default: int) -> int:
    """Read a number; ``0`` is a real choice, only a missing value uses the default."""
    value = payload.get(name)
    return default if value is None else int(value)


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


def _get_poll_interval_seconds() -> float:
    raw_value = os.getenv("SCAN_WORKER_POLL_INTERVAL_SECONDS", "").strip()
    if not raw_value:
        return DEFAULT_POLL_INTERVAL_SECONDS
    try:
        return max(float(raw_value), 0.25)
    except ValueError:
        return DEFAULT_POLL_INTERVAL_SECONDS


def _get_worker_id() -> str:
    explicit_id = os.getenv("SCAN_WORKER_ID", "").strip()
    if explicit_id:
        return explicit_id
    return f"{socket.gethostname()}:{os.getpid()}"


if __name__ == "__main__":
    run_worker_loop()
