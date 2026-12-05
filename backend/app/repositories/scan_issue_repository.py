"""Issue row creation, incremental writes and authoritative replacement."""

from __future__ import annotations

from uuid import UUID
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.scan import ScanIssueRecord, ScanRun
from app.schemas.scan import ScanIssue


def append_scan_issue_records(
    session: Session,
    scan_run: ScanRun,
    issues: list[ScanIssue],
) -> int:
    """Append only the issue rows that are not persisted yet.

    Progress publishes send the ``issues`` list accumulated so far, so each
    publish is a superset of the previous one. Only ``issues[persisted_count:]``
    is inserted (with positions continuing from the current maximum), which
    removes the historical delete-all + re-insert-all write amplification: a
    5-page crawl with 100 issues per page now writes 500 rows instead of
    1500 INSERTs + 1000 DELETEs.

    Returns the number of rows appended by this call.
    """
    persisted_count, max_position = session.execute(
        select(
            func.count(ScanIssueRecord.id),
            func.max(ScanIssueRecord.position),
        ).where(ScanIssueRecord.scan_run_id == scan_run.id)
    ).one()
    persisted_count = int(persisted_count or 0)
    next_position = int(max_position or 0) + 1

    tail = issues[persisted_count:]
    if tail:
        session.add_all(
            [
                _build_issue_record(scan_run.id, position, issue)
                for position, issue in enumerate(tail, start=next_position)
            ]
        )
    _apply_issue_summary_counts(scan_run, issues)
    return len(tail)


def replace_page_issue_records(
    session: Session, scan_run: ScanRun, page_urls: set[str], issues: list[ScanIssue]
) -> None:
    """Save the retry's findings for finished pages and keep all other pages."""
    for_scan = ScanIssueRecord.scan_run_id == scan_run.id
    max_position = session.scalar(select(func.max(ScanIssueRecord.position)).where(for_scan))
    session.query(ScanIssueRecord).filter(
        for_scan, ScanIssueRecord.page_url.in_(page_urls)
    ).delete(synchronize_session=False)
    updated_issues = (issue for issue in issues if issue.page_url in page_urls)
    session.add_all(
        _build_issue_record(scan_run.id, position, issue)
        for position, issue in enumerate(updated_issues, start=(max_position or 0) + 1)
    )
    session.flush()
    counts = dict(session.execute(
        select(ScanIssueRecord.severity, func.count())
        .where(for_scan)
        .group_by(ScanIssueRecord.severity)
    ).all())
    scan_run.total_issues = sum(counts.values())
    scan_run.high_count = counts.get("high", 0)
    scan_run.medium_count = counts.get("medium", 0)
    scan_run.low_count = counts.get("low", 0)


def get_latest_scan_issue_id(session: Session, scan_id: UUID) -> UUID | None:
    return session.scalar(
        select(ScanIssueRecord.id)
        .where(ScanIssueRecord.scan_run_id == scan_id)
        .order_by(ScanIssueRecord.position.desc())
        .limit(1)
    )


def _replace_scan_issue_records(
    session: Session,
    scan_run: ScanRun,
    issues: list[ScanIssue],
) -> None:
    """Replace persisted issue records and summary counts for a scan run.

    Used for the final authoritative write on completion, so a completed scan
    always ends up with exactly the issue rows the scanner reported.
    """
    session.query(ScanIssueRecord).filter(
        ScanIssueRecord.scan_run_id == scan_run.id
    ).delete(synchronize_session=False)
    session.add_all(
        [
            _build_issue_record(scan_run.id, index, issue)
            for index, issue in enumerate(issues, start=1)
        ]
    )
    _apply_issue_summary_counts(scan_run, issues)


def _build_issue_record(
    scan_run_id: UUID,
    position: int,
    issue: ScanIssue,
) -> ScanIssueRecord:
    return ScanIssueRecord(
        scan_run_id=scan_run_id,
        position=position,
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


def _apply_issue_summary_counts(scan_run: ScanRun, issues: list[ScanIssue]) -> None:
    scan_run.total_issues = len(issues)
    scan_run.high_count = sum(issue.severity == "high" for issue in issues)
    scan_run.medium_count = sum(issue.severity == "medium" for issue in issues)
    scan_run.low_count = sum(issue.severity == "low" for issue in issues)
