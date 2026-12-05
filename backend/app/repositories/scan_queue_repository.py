"""Persist scan progress and user queue edits."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.scan import ScanRun
from app.schemas.scan import ScanIssue
from app.repositories.scan_issue_repository import (
    append_scan_issue_records,
)
from app.utils.scan_urls import (
    _normalize_crawl_memory_url,
    _unique_urls,
)


def update_scan_progress(
    session: Session,
    scan_id: UUID,
    *,
    current_page_url: str | None = None,
    queued_page_urls: list[str] | None = None,
    scanned_page_urls: list[str] | None = None,
    skipped_page_urls: list[str] | None = None,
    issues: list[ScanIssue] | None = None,
) -> None:
    scan_run = session.get(ScanRun, scan_id)
    if scan_run is None:
        return
    session.refresh(scan_run)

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
    if scanned_page_urls is not None:
        scan_run.scanned_page_urls = _unique_urls(scanned_page_urls)
        scan_run.pages_scanned = len(scan_run.scanned_page_urls)
    if skipped_page_urls is not None:
        scan_run.skipped_page_urls = _unique_urls(skipped_page_urls)
        scan_run.pages_skipped = len(scan_run.skipped_page_urls)
    if issues is not None:
        append_scan_issue_records(session, scan_run, issues)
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
        select(ScanRun).where(ScanRun.id == scan_id, ScanRun.user_id == user_id)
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
    scan_run.heartbeat_at = datetime.now(UTC)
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
        select(ScanRun).where(ScanRun.id == scan_id, ScanRun.user_id == user_id)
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
    scan_run.heartbeat_at = datetime.now(UTC)
    session.commit()
    session.refresh(scan_run)
    return scan_run
