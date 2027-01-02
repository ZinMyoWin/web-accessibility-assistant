"""User-scoped scan history queries and response mapping."""

from __future__ import annotations

from typing import Literal
from uuid import UUID
from sqlalchemy import ColumnElement, Select, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.scan import ScanIssueRecord, ScanRun
from app.schemas.history import (
    SavedScanListItem,
    SavedScanListResponse,
    SavedScanResponse,
)
from app.schemas.scan import ScanIssue, ScanSummary
from app.utils.scan_urls import (
    _normalize_crawl_memory_url,
    _normalized_host,
)


ScanSort = Literal["newest", "oldest", "most", "fewest"]

# The database sorts all scans before it cuts out one page. Scans that are equal
# need a fixed order too, or one scan could be on two pages and another on none.
_SCAN_SORT_COLUMNS = {
    "newest": (ScanRun.started_at.desc(), ScanRun.id),
    "oldest": (ScanRun.started_at.asc(), ScanRun.id),
    "most": (ScanRun.total_issues.desc(), ScanRun.started_at.desc(), ScanRun.id),
    "fewest": (ScanRun.total_issues.asc(), ScanRun.started_at.desc(), ScanRun.id),
}


def url_contains(text: str) -> ColumnElement[bool]:
    """Find scans by a part of their address, in capital or small letters.

    For a database, "%" means "any text" and "_" means "any letter". With
    ``autoescape`` they are only the characters that the user typed.
    """
    return or_(
        ScanRun.requested_url.icontains(text, autoescape=True),
        ScanRun.final_url.icontains(text, autoescape=True),
    )


def list_saved_scans(
    session: Session,
    *,
    user_id: UUID,
    limit: int,
    offset: int,
    status: str | None = None,
    mode: str | None = None,
    q: str | None = None,
    sort: ScanSort = "newest",
) -> SavedScanListResponse:
    base_query = select(ScanRun).where(ScanRun.user_id == user_id)

    if status:
        base_query = base_query.where(ScanRun.status == status)
    if mode:
        base_query = base_query.where(ScanRun.mode == mode)
    if q:
        base_query = base_query.where(url_contains(q))

    total = session.scalar(select(func.count()).select_from(base_query.subquery())) or 0

    rows = session.scalars(
        base_query.order_by(*_SCAN_SORT_COLUMNS[sort]).offset(offset).limit(limit)
    ).all()

    # Queued/running rows (and legacy complete rows) can have an empty
    # scanned_page_urls list. Resolve their fallback page URLs with one
    # column-only query for the whole page instead of lazy-loading the full
    # issue collections one row at a time (the historical N+1).
    fallback_ids = [row.id for row in rows if not row.scanned_page_urls]
    fallback_page_urls = _issue_page_urls_by_scan_run(session, fallback_ids)

    return SavedScanListResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=[
            to_saved_scan_list_item(
                row,
                issue_page_urls=fallback_page_urls.get(row.id, []),
            )
            for row in rows
        ],
    )


def get_saved_scan(
    session: Session,
    scan_id: UUID,
    user_id: UUID,
    *,
    include_issues: bool = True,
) -> ScanRun | None:
    """Load one user-scoped scan run.

    ``include_issues=False`` skips the ``selectinload(ScanRun.issues)`` query
    entirely so queue polling is a single row read plus the summary columns.
    """
    statement: Select[tuple[ScanRun]] = select(ScanRun).where(
        ScanRun.id == scan_id, ScanRun.user_id == user_id
    )
    if include_issues:
        statement = statement.options(selectinload(ScanRun.issues))
    return session.scalar(statement)


def clear_saved_scans(session: Session, user_id: UUID) -> int:
    deleted_count = (
        session.query(ScanRun)
        .filter(ScanRun.user_id == user_id)
        .delete(synchronize_session=False)
    )
    session.commit()
    return int(deleted_count or 0)


def to_saved_scan_list_item(
    scan_run: ScanRun,
    *,
    issue_page_urls: list[str] | None = None,
) -> SavedScanListItem:
    """Map a scan run to the saved-scan list schema.

    ``issue_page_urls`` lets batch callers (the history list) supply the
    per-scan issue page URLs fetched in one column-only query instead of
    lazy-loading ``scan_run.issues`` once per row (the historical N+1).
    Pass ``[]`` to disable reading issue rows entirely (lightweight polling).
    """
    return SavedScanListItem(
        id=str(scan_run.id),
        url=scan_run.final_url or scan_run.requested_url,
        requested_url=scan_run.requested_url,
        final_url=scan_run.final_url,
        status=scan_run.status,
        mode=scan_run.mode,
        wcag_standard=(scan_run.scan_options or {}).get("wcag_standard"),
        page_limit=scan_run.page_limit,
        pages_scanned=scan_run.pages_scanned,
        pages_skipped=scan_run.pages_skipped or 0,
        scanned_page_urls=scan_run.scanned_page_urls
        or _fallback_scanned_page_urls(scan_run, issue_page_urls),
        skipped_page_urls=scan_run.skipped_page_urls or [],
        unscanned_pages=scan_run.unscanned_pages or [],
        queued_page_urls=scan_run.queued_page_urls or [],
        excluded_page_urls=scan_run.excluded_page_urls or [],
        current_page_url=scan_run.current_page_url,
        worker_attempts=scan_run.worker_attempts or 0,
        max_worker_attempts=scan_run.max_worker_attempts or 3,
        last_error=scan_run.last_error,
        started_at=scan_run.started_at.isoformat(),
        completed_at=scan_run.completed_at.isoformat() if scan_run.completed_at else None,
        duration_seconds=scan_run.duration_seconds,
        cancel_requested_at=(
            scan_run.cancel_requested_at.isoformat()
            if scan_run.cancel_requested_at
            else None
        ),
        summary=ScanSummary(
            total_issues=scan_run.total_issues,
            high=scan_run.high_count,
            medium=scan_run.medium_count,
            low=scan_run.low_count,
        ),
        score=scan_run.score if scan_run.status == "complete" and scan_run.pages_scanned > 0 else None,
        error_message=scan_run.error_message,
    )


def to_saved_scan_response(
    scan_run: ScanRun,
    *,
    include_issues: bool = True,
    latest_issue_id: UUID | None = None,
) -> SavedScanResponse:
    """Map a scan run to the detail response.

    Lightweight status responses omit issue rows. During a retry they can
    include the latest issue ID so equal-count replacements are visible.
    """
    issue_rows = scan_run.issues if include_issues else []
    if issue_rows and (scan_run.worker_attempts or 0) > 1:
        latest_issue_id = issue_rows[-1].id
    return SavedScanResponse(
        **to_saved_scan_list_item(
            scan_run,
            issue_page_urls=None if include_issues else [],
        ).model_dump(),
        latest_issue_id=str(latest_issue_id) if latest_issue_id else None,
        issues=[
            ScanIssue(
                rule_id=issue.rule_id,
                severity=issue.severity,
                element=issue.element,
                message=issue.message,
                recommendation=issue.recommendation,
                line=issue.line,
                column=issue.column,
                source_hint=issue.source_hint,
                dom_path=issue.dom_path,
                text_preview=issue.text_preview,
                screenshot_data_url=issue.screenshot_data_url,
                page_url=issue.page_url,
                wcag_criteria=issue.wcag_criteria,
                source=issue.source,
            )
            for issue in issue_rows
        ],
    )


def get_previously_scanned_page_urls_for_domain(
    session: Session,
    user_id: UUID,
    root_url: str,
) -> set[str]:
    """Return normalized URLs the user has already scanned on this host.

    Only the three URL-bearing columns are selected for the user's complete
    scans. The historical implementation eager-loaded every issue of every
    complete scan (20,200 ORM rows per call in the baseline for 200 scans x 100
    issues); this version materializes one plain row per scan and no ORM issue
    instances. Issue-derived page URLs are not needed because completed scans
    always persist their ``scanned_page_urls``; legacy rows with an empty list
    still contribute their requested/final URL.
    """
    root_host = _normalized_host(root_url)
    if not root_host:
        return set()

    statement = select(
        ScanRun.requested_url,
        ScanRun.final_url,
        ScanRun.scanned_page_urls,
    ).where(ScanRun.status == "complete", ScanRun.user_id == user_id)

    scanned_urls: set[str] = set()
    for requested_url, final_url, scanned_page_urls in session.execute(statement):
        for candidate_url in (requested_url, final_url, *(scanned_page_urls or [])):
            if not candidate_url:
                continue
            if _normalized_host(candidate_url) != root_host:
                continue
            scanned_urls.add(_normalize_crawl_memory_url(candidate_url))

    return scanned_urls


def _fallback_scanned_page_urls(
    scan_run: ScanRun,
    issue_page_urls: list[str] | None = None,
) -> list[str]:
    """Build a scanned-page list for rows with no persisted ``scanned_page_urls``.

    ``issue_page_urls`` may be supplied by batch callers so this never triggers
    a lazy load of ``scan_run.issues``. ``None`` keeps the legacy lazy fallback
    for single-scan callers that already loaded the issues.
    """
    urls = []
    if issue_page_urls is None:
        issue_page_urls = [issue.page_url for issue in scan_run.issues]
    for page_url in issue_page_urls:
        if page_url and page_url not in urls:
            urls.append(page_url)
    return urls


def _issue_page_urls_by_scan_run(
    session: Session,
    scan_run_ids: list[UUID],
) -> dict[UUID, list[str]]:
    """Fetch distinct issue page URLs for many scan runs in one column-only query.

    Returns an ordered (by ``position``) de-duplicated list per scan. Used by
    the saved-scan history list to avoid one lazy issue load per row.
    """
    if not scan_run_ids:
        return {}
    rows = session.execute(
        select(ScanIssueRecord.scan_run_id, ScanIssueRecord.page_url)
        .where(
            ScanIssueRecord.scan_run_id.in_(scan_run_ids),
            ScanIssueRecord.page_url.is_not(None),
        )
        .order_by(ScanIssueRecord.scan_run_id, ScanIssueRecord.position)
    ).all()

    urls_by_scan: dict[UUID, list[str]] = {}
    seen_by_scan: dict[UUID, set[str]] = {}
    for scan_run_id, page_url in rows:
        if not page_url:
            continue
        seen = seen_by_scan.setdefault(scan_run_id, set())
        if page_url in seen:
            continue
        seen.add(page_url)
        urls_by_scan.setdefault(scan_run_id, []).append(page_url)
    return urls_by_scan
