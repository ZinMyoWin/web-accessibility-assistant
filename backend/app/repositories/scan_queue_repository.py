"""Persist scan progress and user queue edits."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.scan import ScanRun
from app.schemas.scan import ScanIssue, UnscannedPage
from app.repositories.scan_issue_repository import (
    append_scan_issue_records,
    replace_page_issue_records,
)
from app.utils.scan_urls import (
    _normalize_crawl_memory_url,
    _unique_urls,
)


def get_running_scan_for_update(
    session: Session, scan_id: UUID, worker_attempt: int | None
) -> ScanRun | None:
    """Lock the row and reject writes from an attempt that lost its claim."""
    statement = select(ScanRun).where(ScanRun.id == scan_id, ScanRun.status == "running")
    if worker_attempt is not None:
        statement = statement.where(ScanRun.worker_attempts == worker_attempt)
    return session.scalar(statement.with_for_update().execution_options(populate_existing=True))


def update_scan_progress(
    session: Session,
    scan_id: UUID,
    *,
    current_page_url: str | None = None,
    queued_page_urls: list[str] | None = None,
    scanned_page_urls: list[str] | None = None,
    skipped_page_urls: list[str] | None = None,
    unscanned_pages: list[UnscannedPage] | None = None,
    issues: list[ScanIssue] | None = None,
    worker_attempt: int | None = None,
    completed_page_urls: list[str] | None = None,
) -> None:
    scan_run = get_running_scan_for_update(session, scan_id, worker_attempt)
    if scan_run is None:
        return

    scan_run.current_page_url = current_page_url
    if queued_page_urls is not None:
        incoming_urls = _unique_urls(queued_page_urls)
        excluded_urls = {
            _normalize_crawl_memory_url(url) for url in (scan_run.excluded_page_urls or [])
        }
        incoming_urls = [
            url
            for url in incoming_urls
            if _normalize_crawl_memory_url(url) not in excluded_urls
        ]
        existing_urls = scan_run.queued_page_urls or []
        incoming_lookup = {_normalize_crawl_memory_url(url): url for url in incoming_urls}
        ordered_urls = [
            incoming_lookup[_normalize_crawl_memory_url(url)]
            for url in existing_urls
            if _normalize_crawl_memory_url(url) in incoming_lookup
        ]
        ordered_urls.extend(
            url
            for url in incoming_urls
            if _normalize_crawl_memory_url(url)
            not in {_normalize_crawl_memory_url(existing_url) for existing_url in ordered_urls}
        )
        scan_run.queued_page_urls = ordered_urls
    retrying = (scan_run.worker_attempts or 0) > 1
    if scanned_page_urls is not None:
        if retrying:
            scanned_page_urls = [*(scan_run.scanned_page_urls or []), *scanned_page_urls]
        scan_run.scanned_page_urls = _unique_urls(scanned_page_urls)
        scan_run.pages_scanned = len(scan_run.scanned_page_urls)
    if skipped_page_urls is not None:
        if retrying:
            scanned_urls = set(scan_run.scanned_page_urls or [])
            skipped_page_urls = [
                url for url in [*(scan_run.skipped_page_urls or []), *skipped_page_urls]
                if url not in scanned_urls
            ]
        scan_run.skipped_page_urls = _unique_urls(skipped_page_urls)
        scan_run.pages_skipped = len(scan_run.skipped_page_urls)
    if unscanned_pages is not None:
        # A retry crawls again from the start, so its own list is the right one.
        scan_run.unscanned_pages = [page.model_dump() for page in unscanned_pages]
    if issues is not None:
        if not retrying:
            append_scan_issue_records(session, scan_run, issues)
        elif completed_page_urls:
            replace_page_issue_records(session, scan_run, set(completed_page_urls), issues)
    scan_run.heartbeat_at = datetime.now(UTC)
    session.commit()


def get_scan_queue_state(session: Session, scan_id: UUID) -> tuple[list[str], set[str]]:
    scan_run = session.get(ScanRun, scan_id)
    if scan_run is None:
        return [], set()
    session.refresh(scan_run)
    return scan_run.queued_page_urls or [], set(scan_run.excluded_page_urls or [])


def remove_queued_scan_page(
    session: Session,
    scan_id: UUID,
    user_id: UUID,
    url: str,
) -> ScanRun | None:
    scan_run = session.scalar(
        select(ScanRun)
        .where(ScanRun.id == scan_id, ScanRun.user_id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if scan_run is None:
        return None
    if scan_run.status not in {"queued", "running"}:
        return scan_run

    normalized_url = _normalize_crawl_memory_url(url)
    queued_urls = [
        existing_url
        for existing_url in (scan_run.queued_page_urls or [])
        if _normalize_crawl_memory_url(existing_url) != normalized_url
    ]
    excluded_urls = _unique_urls([*(scan_run.excluded_page_urls or []), normalized_url])
    scan_run.queued_page_urls = queued_urls
    scan_run.excluded_page_urls = excluded_urls
    session.commit()
    session.refresh(scan_run)
    return scan_run


def prioritize_queued_scan_page(
    session: Session,
    scan_id: UUID,
    user_id: UUID,
    url: str,
) -> ScanRun | None:
    scan_run = session.scalar(
        select(ScanRun)
        .where(ScanRun.id == scan_id, ScanRun.user_id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if scan_run is None:
        return None
    if scan_run.status not in {"queued", "running"}:
        return scan_run

    normalized_url = _normalize_crawl_memory_url(url)
    queued_urls = scan_run.queued_page_urls or []
    matching_url = next(
        (
            existing_url
            for existing_url in queued_urls
            if _normalize_crawl_memory_url(existing_url) == normalized_url
        ),
        None,
    )
    if matching_url is None:
        return scan_run

    scan_run.queued_page_urls = [
        matching_url,
        *[
            existing_url
            for existing_url in queued_urls
            if _normalize_crawl_memory_url(existing_url) != normalized_url
        ],
    ]
    session.commit()
    session.refresh(scan_run)
    return scan_run
