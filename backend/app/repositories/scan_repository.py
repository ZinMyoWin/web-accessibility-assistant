"""Scan job creation, claiming, retries, completion and cancellation."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from uuid import UUID
from sqlalchemy import Select, func, or_, select, update
from sqlalchemy.orm import Session

from app.config import get_scan_worker_stale_after_seconds
from app.models.scan import ScanRun
from app.schemas.scan import ScanPageResponse
from app.services import metrics
from app.repositories.scan_history_repository import (
    _fallback_scanned_page_urls,
    _issue_page_urls_by_scan_run,
    clear_saved_scans,
    get_previously_scanned_page_urls_for_domain,
    get_saved_scan,
    list_saved_scans,
    to_saved_scan_list_item,
    to_saved_scan_response,
)
from app.repositories.scan_issue_repository import (
    _apply_issue_summary_counts,
    _build_issue_record,
    _replace_scan_issue_records,
    append_scan_issue_records,
    get_latest_scan_issue_id,
)
from app.repositories.scan_queue_repository import (
    get_running_scan_for_update,
    get_scan_queue_state,
    prioritize_queued_scan_page,
    remove_queued_scan_page,
    update_scan_progress,
)
from app.utils.scan_urls import (
    _normalize_crawl_memory_url,
    _normalized_host,
    _unique_urls,
)


logger = logging.getLogger("app.scan_repository")


CANCELLED_STATUS = "cancelled"


CANCELLED_ERROR_MESSAGE = "Cancelled by user"


TERMINAL_SCAN_STATUSES = frozenset({"complete", "error", CANCELLED_STATUS})


ACTIVE_SCAN_STATUSES = frozenset({"queued", "running"})


def save_completed_scan(
    session: Session,
    *,
    user_id: UUID,
    requested_url: str,
    result: ScanPageResponse,
    started_at: datetime,
    completed_at: datetime,
    mode: str = "single",
    page_limit: int | None = None,
    scan_options: dict[str, object] | None = None,
) -> ScanRun:
    duration_seconds = _duration_seconds(started_at, completed_at)

    scan_run = ScanRun(
        user_id=user_id,
        requested_url=requested_url,
        final_url=result.url,
        status="complete",
        scan_options=scan_options,
        mode=mode,
        page_limit=page_limit,
        pages_scanned=result.pages_scanned,
        pages_skipped=result.pages_skipped,
        scanned_page_urls=result.scanned_page_urls,
        skipped_page_urls=result.skipped_page_urls,
        unscanned_pages=[page.model_dump() for page in result.unscanned_pages],
        queued_page_urls=[],
        excluded_page_urls=[],
        current_page_url=None,
        started_at=started_at,
        completed_at=completed_at,
        duration_seconds=duration_seconds,
        total_issues=result.summary.total_issues,
        high_count=result.summary.high,
        medium_count=result.summary.medium,
        low_count=result.summary.low,
        score=calculate_scan_score(result),
        error_message=None,
    )
    session.add(scan_run)
    session.flush()

    session.add_all(
        [
            _build_issue_record(scan_run.id, index, issue)
            for index, issue in enumerate(result.issues, start=1)
        ]
    )
    session.commit()
    session.refresh(scan_run)
    _record_scan_completion_metrics(scan_run, result)
    return scan_run


def create_scan_job(
    session: Session,
    *,
    user_id: UUID,
    requested_url: str,
    started_at: datetime,
    mode: str = "single",
    page_limit: int | None = None,
    status: str = "running",
    scan_options: dict[str, object] | None = None,
) -> ScanRun:
    scan_run = ScanRun(
        user_id=user_id,
        requested_url=requested_url,
        final_url=None,
        status=status,
        mode=mode,
        page_limit=page_limit,
        pages_scanned=0,
        pages_skipped=0,
        scanned_page_urls=[],
        skipped_page_urls=[],
        queued_page_urls=[],
        excluded_page_urls=[],
        current_page_url=None,
        scan_options=scan_options,
        worker_attempts=0,
        max_worker_attempts=3,
        worker_id=None,
        locked_at=None,
        heartbeat_at=None,
        last_error=None,
        started_at=started_at,
        completed_at=None,
        duration_seconds=None,
        total_issues=0,
        high_count=0,
        medium_count=0,
        low_count=0,
        score=None,
        error_message=None,
    )
    session.add(scan_run)
    session.commit()
    session.refresh(scan_run)
    return scan_run


def claim_next_queued_scan(session: Session, *, worker_id: str | None = None) -> ScanRun | None:
    statement: Select[tuple[ScanRun]] = (
        select(ScanRun)
        .where(ScanRun.status == "queued")
        .order_by(ScanRun.started_at.asc())
        .with_for_update(skip_locked=True)
        .limit(1)
    )
    scan_run = session.scalar(statement)
    if scan_run is None:
        return None

    now = datetime.now(UTC)
    previous_attempts = scan_run.worker_attempts or 0
    scan_run.status = "running"
    scan_run.worker_attempts = previous_attempts + 1
    scan_run.worker_id = worker_id
    scan_run.locked_at = now
    scan_run.heartbeat_at = now
    scan_run.current_page_url = None
    scan_run.last_error = None
    session.commit()
    session.refresh(scan_run)
    return scan_run


def worker_scan_is_stale(scan_run: ScanRun) -> bool:
    if scan_run.status != "running" or not scan_run.worker_attempts:
        return False
    heartbeat = scan_run.heartbeat_at
    if heartbeat is None:
        return True
    # SQLite test data can return naive UTC timestamps.
    if heartbeat.tzinfo is None:
        heartbeat = heartbeat.replace(tzinfo=UTC)
    return heartbeat < _stale_worker_cutoff(get_scan_worker_stale_after_seconds())


def refresh_worker_heartbeat(session: Session, scan_id: UUID, worker_attempt: int) -> bool:
    """Renew only the currently running attempt, without rewriting progress."""
    refreshed = session.execute(
        update(ScanRun)
        .where(
            ScanRun.id == scan_id,
            ScanRun.status == "running",
            ScanRun.worker_attempts == worker_attempt,
        )
        .values(heartbeat_at=datetime.now(UTC))
        .returning(ScanRun.id)
    ).scalar_one_or_none()
    session.commit()
    return refreshed is not None


def _stale_worker_cutoff(stale_after_seconds: int) -> datetime:
    return datetime.now(UTC) - timedelta(seconds=stale_after_seconds)


def recover_stale_running_scans(
    session: Session,
    *,
    stale_after_seconds: int,
    user_id: UUID | None = None,
    scan_id: UUID | None = None,
) -> int:
    stale_before = _stale_worker_cutoff(stale_after_seconds)
    statement = (
        select(ScanRun)
        .where(
            ScanRun.status == "running",
            ScanRun.worker_attempts > 0,
            or_(ScanRun.heartbeat_at.is_(None), ScanRun.heartbeat_at < stale_before),
        )
        .with_for_update(skip_locked=True)
        .execution_options(populate_existing=True)
    )
    if user_id is not None:
        statement = statement.where(ScanRun.user_id == user_id)
    if scan_id is not None:
        statement = statement.where(ScanRun.id == scan_id)

    recovered_count = 0
    for scan_run in session.scalars(statement).all():
        if scan_run.cancel_requested_at is not None:
            # The user asked to stop; never requeue a cancelled scan.
            _apply_cancelled_state(scan_run, datetime.now(UTC))
            _record_scan_terminal_status(CANCELLED_STATUS)
            recovered_count += 1
            continue
        attempts = scan_run.worker_attempts or 0
        max_attempts = scan_run.max_worker_attempts or 3
        scan_run.current_page_url = None
        scan_run.worker_id = None
        scan_run.locked_at = None
        scan_run.heartbeat_at = None
        if attempts >= max_attempts:
            scan_run.status = "error"
            scan_run.completed_at = datetime.now(UTC)
            scan_run.duration_seconds = _duration_seconds(
                scan_run.started_at,
                scan_run.completed_at,
            )
            scan_run.error_message = scan_run.last_error = (
                "Scan worker stopped responding and retry attempts were exhausted."
            )
            _record_scan_terminal_status("error")
        else:
            scan_run.status = "queued"
            scan_run.last_error = "Scan worker stopped responding; job was requeued."
        recovered_count += 1

    if recovered_count:
        session.commit()
    else:
        session.rollback()

    return recovered_count


def complete_running_scan(
    session: Session,
    scan_id: UUID,
    *,
    result: ScanPageResponse,
    completed_at: datetime,
    worker_attempt: int | None = None,
) -> ScanRun | None:
    scan_run = get_running_scan_for_update(session, scan_id, worker_attempt)
    if scan_run is None:
        return None
    if _is_cancel_pending(scan_run):
        return mark_scan_cancelled(session, scan_id, worker_attempt=worker_attempt)

    duration_seconds = _duration_seconds(scan_run.started_at, completed_at)

    scan_run.final_url = result.url
    scan_run.status = "complete"
    scan_run.pages_scanned = result.pages_scanned
    scan_run.pages_skipped = result.pages_skipped
    scan_run.scanned_page_urls = result.scanned_page_urls
    scan_run.skipped_page_urls = result.skipped_page_urls
    scan_run.unscanned_pages = [page.model_dump() for page in result.unscanned_pages]
    scan_run.queued_page_urls = []
    scan_run.current_page_url = None
    scan_run.completed_at = completed_at
    scan_run.duration_seconds = duration_seconds
    scan_run.score = calculate_scan_score(result)
    scan_run.error_message = None
    scan_run.last_error = None
    scan_run.worker_id = None
    scan_run.locked_at = None
    scan_run.heartbeat_at = None

    _replace_scan_issue_records(session, scan_run, result.issues)
    session.commit()
    session.refresh(scan_run)
    _record_scan_completion_metrics(scan_run, result)
    return scan_run


def fail_running_scan(
    session: Session,
    scan_id: UUID,
    *,
    error_message: str,
    completed_at: datetime,
) -> ScanRun | None:
    scan_run = session.get(ScanRun, scan_id)
    if scan_run is None:
        return None
    if _is_cancel_pending(scan_run):
        _apply_cancelled_state(scan_run, completed_at)
        session.commit()
        session.refresh(scan_run)
        _record_scan_terminal_status(CANCELLED_STATUS)
        return scan_run

    duration_seconds = _duration_seconds(scan_run.started_at, completed_at)

    scan_run.status = "error"
    scan_run.completed_at = completed_at
    scan_run.duration_seconds = duration_seconds
    scan_run.error_message = error_message
    scan_run.last_error = error_message
    scan_run.current_page_url = None
    scan_run.queued_page_urls = scan_run.queued_page_urls or []
    scan_run.worker_id = None
    scan_run.locked_at = None
    scan_run.heartbeat_at = None
    session.commit()
    session.refresh(scan_run)
    _record_scan_terminal_status("error")
    return scan_run


def get_unfinished_background_scan_ids(session: Session) -> list[UUID]:
    """Scans that run inside the API. A separate worker counts its attempts from 1."""
    return list(
        session.scalars(
            select(ScanRun.id).where(
                ScanRun.status == "running",
                func.coalesce(ScanRun.worker_attempts, 0) == 0,
            )
        )
    )


def retry_or_fail_running_scan(
    session: Session,
    scan_id: UUID,
    *,
    error_message: str,
    failed_at: datetime,
    worker_attempt: int | None = None,
    attempt_limit: int | None = None,
) -> ScanRun | None:
    """Queue a failed scan again, or end it when no attempts are left.

    ``attempt_limit`` lowers the scan's own limit for errors where many
    attempts do not help. ``1`` ends the scan now.
    """
    scan_run = get_running_scan_for_update(session, scan_id, worker_attempt)
    if scan_run is None:
        return None
    if _is_cancel_pending(scan_run):
        _apply_cancelled_state(scan_run, failed_at)
        session.commit()
        session.refresh(scan_run)
        _record_scan_terminal_status(CANCELLED_STATUS)
        return scan_run

    attempts = scan_run.worker_attempts or 0
    max_attempts = scan_run.max_worker_attempts or 3
    if attempt_limit is not None:
        max_attempts = min(max_attempts, attempt_limit)
    scan_run.last_error = error_message
    scan_run.current_page_url = None
    scan_run.worker_id = None
    scan_run.locked_at = None
    scan_run.heartbeat_at = None

    if attempts < max_attempts:
        scan_run.status = "queued"
        scan_run.error_message = None
        scan_run.queued_page_urls = scan_run.queued_page_urls or []
    else:
        duration_seconds = _duration_seconds(scan_run.started_at, failed_at)
        scan_run.status = "error"
        scan_run.completed_at = failed_at
        scan_run.duration_seconds = duration_seconds
        scan_run.error_message = error_message

    session.commit()
    session.refresh(scan_run)
    if scan_run.status == "error":
        _record_scan_terminal_status("error")
    return scan_run


def save_failed_scan(
    session: Session,
    *,
    user_id: UUID,
    requested_url: str,
    error_message: str,
    started_at: datetime,
    completed_at: datetime,
    mode: str = "single",
    page_limit: int | None = None,
    scan_options: dict[str, object] | None = None,
) -> ScanRun:
    duration_seconds = _duration_seconds(started_at, completed_at)

    scan_run = ScanRun(
        user_id=user_id,
        requested_url=requested_url,
        final_url=None,
        status="error",
        scan_options=scan_options,
        mode=mode,
        page_limit=page_limit,
        pages_scanned=0,
        pages_skipped=0,
        scanned_page_urls=[],
        skipped_page_urls=[],
        queued_page_urls=[],
        excluded_page_urls=[],
        current_page_url=None,
        started_at=started_at,
        completed_at=completed_at,
        duration_seconds=duration_seconds,
        total_issues=0,
        high_count=0,
        medium_count=0,
        low_count=0,
        score=None,
        error_message=error_message,
        last_error=error_message,
    )
    session.add(scan_run)
    session.commit()
    session.refresh(scan_run)
    _record_scan_terminal_status("error")
    return scan_run


def request_scan_cancel(
    session: Session,
    scan_id: UUID,
    user_id: UUID,
) -> ScanRun | None:
    """Cancel a queued or stale scan or ask a live one to stop between pages.

    Returns ``None`` when the scan does not exist for this user. Terminal scans
    are returned unchanged so callers can decide the HTTP status.
    """
    scan_run = session.scalar(
        select(ScanRun)
        .where(ScanRun.id == scan_id, ScanRun.user_id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if scan_run is None:
        return None

    requested_at = datetime.now(UTC)
    if scan_run.status == "queued" or worker_scan_is_stale(scan_run):
        scan_run.cancel_requested_at = requested_at
        _apply_cancelled_state(scan_run, requested_at)
    elif scan_run.status == "running":
        scan_run.cancel_requested_at = requested_at
    else:
        return scan_run

    session.commit()
    session.refresh(scan_run)
    if scan_run.status == CANCELLED_STATUS:
        _record_scan_terminal_status(CANCELLED_STATUS)
    return scan_run


def is_scan_cancel_requested(
    session: Session, scan_id: UUID, *, worker_attempt: int | None = None
) -> bool:
    """Check for a cancellation request or a worker attempt that lost its claim."""
    statement = select(
        ScanRun.cancel_requested_at, ScanRun.status, ScanRun.worker_attempts
    ).where(ScanRun.id == scan_id)
    row = session.execute(statement).first()
    if row is None:
        return worker_attempt is not None
    cancel_requested_at, status, attempts = row
    if worker_attempt is not None and (status != "running" or attempts != worker_attempt):
        return True
    return cancel_requested_at is not None or status == CANCELLED_STATUS


def mark_scan_cancelled(
    session: Session, scan_id: UUID, *, worker_attempt: int | None = None
) -> ScanRun | None:
    """Mark a claimed/running scan cancelled without touching partial results.

    Called by the worker (or the in-process background job) once a cancel
    request is observed. Already-terminal scans are left untouched so a late
    cancellation can never overwrite a completed result.
    """
    scan_run = (
        session.get(ScanRun, scan_id) if worker_attempt is None
        else get_running_scan_for_update(session, scan_id, worker_attempt)
    )
    if scan_run is None:
        return None
    if scan_run.status in TERMINAL_SCAN_STATUSES:
        return scan_run

    _apply_cancelled_state(scan_run, datetime.now(UTC))
    session.commit()
    session.refresh(scan_run)
    _record_scan_terminal_status(CANCELLED_STATUS)
    return scan_run


def _apply_cancelled_state(scan_run: ScanRun, cancelled_at: datetime) -> None:
    scan_run.status = CANCELLED_STATUS
    scan_run.completed_at = cancelled_at
    scan_run.duration_seconds = _duration_seconds(scan_run.started_at, cancelled_at)
    scan_run.error_message = CANCELLED_ERROR_MESSAGE
    scan_run.last_error = None
    scan_run.current_page_url = None
    scan_run.queued_page_urls = []
    scan_run.worker_id = None
    scan_run.locked_at = None
    scan_run.heartbeat_at = None


def _is_cancel_pending(scan_run: ScanRun) -> bool:
    return (
        scan_run.cancel_requested_at is not None
        and scan_run.status not in TERMINAL_SCAN_STATUSES
    )


def calculate_scan_score(result: ScanPageResponse) -> int | None:
    if result.pages_scanned <= 0:
        return None
    issue_penalty = (
        result.summary.high * 12
        + result.summary.medium * 4
        + result.summary.low
    )
    normalized_penalty = issue_penalty / result.pages_scanned
    return max(0, min(100, round(100 - normalized_penalty)))


def _duration_seconds(started_at: datetime, completed_at: datetime) -> int:
    if started_at.tzinfo is None and completed_at.tzinfo is not None:
        completed_at = completed_at.replace(tzinfo=None)
    elif started_at.tzinfo is not None and completed_at.tzinfo is None:
        started_at = started_at.replace(tzinfo=None)
    return max(int((completed_at - started_at).total_seconds()), 0)


def _record_scan_terminal_status(status: str) -> None:
    """Record a terminal job status without ever breaking persistence."""
    try:
        metrics.record_scan_request(status)
    except Exception:  # pragma: no cover - observability must not fail requests
        logger.exception("failed to record scan status metric")


def _record_scan_completion_metrics(
    scan_run: ScanRun,
    result: ScanPageResponse,
) -> None:
    """Record duration/issues metrics and emit the slow-scan log line."""
    try:
        metrics.record_scan_completion(
            scan_id=scan_run.id,
            mode=scan_run.mode,
            pages_scanned=scan_run.pages_scanned,
            duration_seconds=float(scan_run.duration_seconds or 0),
            summary=result.summary,
            # The scanner engine may add phase timings; read defensively so the
            # repository works whether or not that contract has landed.
            timings=getattr(result, "timings", None),
        )
        metrics.record_scan_request("complete")
    except Exception:  # pragma: no cover - observability must not fail requests
        logger.exception("failed to record scan completion metrics")
