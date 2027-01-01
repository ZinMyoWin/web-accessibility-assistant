"""In-process background scan execution and persistence callbacks."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
import logging
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import SCAN_EXECUTION_MODE_BACKGROUND, get_scan_execution_mode
from app.db import get_session_factory
from app.repositories.scan_repository import (
    complete_running_scan,
    fail_running_scan,
    get_scan_queue_state,
    get_unfinished_background_scan_ids,
    is_scan_cancel_requested,
    mark_scan_cancelled,
    update_scan_progress,
)
from app.services.page_scanner import (
    CrawlQueueControl,
    CrawlQueueState,
    ScanCancelled,
    ScanError,
    ScanOptions,
    scan_page,
)


logger = logging.getLogger("app.scan_jobs")


def run_multi_page_scan_job(scan_id: UUID, requested_url: str, options: ScanOptions) -> None:
    session_factory = get_session_factory()
    db = session_factory()
    try:
        result = scan_page(requested_url, options, _build_queue_control(db, scan_id))
        result.scan_id = str(scan_id)
        if is_scan_cancel_requested(db, scan_id):
            mark_scan_cancelled(db, scan_id)
            return
        complete_running_scan(
            db,
            scan_id,
            result=result,
            completed_at=datetime.fromisoformat(result.scanned_at),
        )
    except ScanCancelled:
        mark_scan_cancelled(db, scan_id)
    except ValueError as exc:
        fail_running_scan(
            db,
            scan_id,
            error_message=str(exc),
            completed_at=datetime.now(UTC),
        )
    except ScanError as exc:
        fail_running_scan(
            db,
            scan_id,
            error_message=exc.message,
            completed_at=datetime.now(UTC),
        )
    except Exception:
        db.rollback()
        fail_running_scan(
            db,
            scan_id,
            error_message="Unexpected error while running multi-page scan.",
            completed_at=datetime.now(UTC),
        )
    finally:
        db.close()


def fail_interrupted_scans() -> None:
    """End the scans that stopped together with the API. Call this when the API starts.

    In ``background`` mode a scan runs inside the API program, so nobody is left
    to finish it after a restart. In ``worker`` mode the scans run in another
    program, which has its own clean-up (``recover_stale_running_scans``).
    """
    if get_scan_execution_mode() != SCAN_EXECUTION_MODE_BACKGROUND:
        return
    try:
        with get_session_factory()() as db:
            for scan_id in get_unfinished_background_scan_ids(db):
                fail_running_scan(
                    db,
                    scan_id,
                    error_message="The server restarted. Please scan again.",
                    completed_at=datetime.now(UTC),
                )
    except SQLAlchemyError:
        # The API must also start when the database is not ready yet.
        logger.exception("Could not end the scans that a restart interrupted.")


def _build_queue_control(
    db: Session,
    scan_id: UUID,
    *,
    worker_attempt: int | None = None,
    note_progress: Callable[[], None] | None = None,
) -> CrawlQueueControl:
    published_page_count = 0

    def publish(state: CrawlQueueState) -> None:
        nonlocal published_page_count
        update_scan_progress(
            db,
            scan_id,
            current_page_url=state.current_page_url,
            queued_page_urls=state.queued_page_urls,
            scanned_page_urls=state.scanned_page_urls,
            skipped_page_urls=state.skipped_page_urls,
            unscanned_pages=list(state.unscanned_pages),
            issues=list(state.issues),
            worker_attempt=worker_attempt,
            completed_page_urls=state.scanned_page_urls[published_page_count:],
        )
        published_page_count = len(state.scanned_page_urls)
        if note_progress is not None:
            note_progress()

    def refresh() -> tuple[list[str], set[str]]:
        return get_scan_queue_state(db, scan_id)

    def should_cancel() -> bool:
        return is_scan_cancel_requested(db, scan_id, worker_attempt=worker_attempt)

    return CrawlQueueControl(
        publish=publish,
        refresh=refresh,
        should_cancel=should_cancel,
    )


def serialize_scan_options(options: ScanOptions) -> dict[str, object]:
    return {
        "mode": options.mode,
        "page_limit": options.page_limit,
        "crawl_depth": options.crawl_depth,
        "request_delay_ms": options.request_delay_ms,
        "page_timeout_ms": options.page_timeout_ms,
        "ignored_url_patterns": list(options.ignored_url_patterns),
        "stay_within_domain": options.stay_within_domain,
        "respect_robots_txt": options.respect_robots_txt,
        "skip_previously_scanned_pages": options.skip_previously_scanned_pages,
        "previously_scanned_urls": sorted(options.previously_scanned_urls),
        "wcag_standard": options.wcag_standard,
        "include_best_practices": options.include_best_practices,
    }
