"""Scan execution, history, cancellation and queue HTTP endpoints."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID
from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    Header,
    HTTPException,
    Query,
    Request,
)
from sqlalchemy.orm import Session

from app.db import get_db_session
from app.repositories.scan_history_repository import ScanSort
from app.repositories.scan_repository import (
    ACTIVE_SCAN_STATUSES,
    clear_saved_scans,
    create_scan_job,
    get_previously_scanned_page_urls_for_domain,
    get_latest_scan_issue_id,
    get_saved_scan,
    list_saved_scans,
    prioritize_queued_scan_page,
    recover_stale_running_scans,
    remove_queued_scan_page,
    request_scan_cancel,
    save_completed_scan,
    save_failed_scan,
    to_saved_scan_response,
    worker_scan_is_stale,
)
from app.schemas.history import SavedScanListResponse, SavedScanResponse
from app.schemas.input_rules import StorableText
from app.schemas.scan import (
    ScanMode,
    ScanPageRequest,
    ScanPageResponse,
    ScanQueuePageRequest,
    ScanStatus,
)
from app.utils.url_utils import MAX_URL_LENGTH
from app.services.page_scanner import ScanError, ScanOptions, scan_page
from app.services.scan_options_resolver import resolve_scan_settings
from app.services import rate_limit
from app.repositories.preferences_repository import get_preferences
from app.config import (
    SCAN_EXECUTION_MODE_BACKGROUND,
    SCAN_EXECUTION_MODE_WORKER,
    get_scan_execution_mode,
    get_scan_worker_stale_after_seconds,
)
from app.api.dependencies import (
    _enforce_rate_limit,
    _get_user_from_authorization_header,
)
from app.services.scan_jobs import (
    run_multi_page_scan_job,
    serialize_scan_options,
)

router = APIRouter()


@router.post("/scan/page", response_model=ScanPageResponse)
def scan_single_page(
    request: ScanPageRequest,
    background_tasks: BackgroundTasks,
    http_request: Request,
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db_session),
):
    current_user = _get_user_from_authorization_header(db, authorization)
    _enforce_rate_limit(
        http_request,
        scope=rate_limit.SCAN_SCOPE,
        identity=f"user:{current_user.id}",
    )
    requested_url = str(request.url)
    started_at = datetime.now(UTC)
    preferences = get_preferences(db, current_user.id)
    settings = resolve_scan_settings(request, preferences)
    mode = settings.mode
    page_limit = settings.page_limit
    previously_scanned_urls = (
        get_previously_scanned_page_urls_for_domain(db, current_user.id, requested_url)
        if mode == "multi" and settings.skip_previously_scanned_pages
        else set()
    )
    options = ScanOptions(
        mode=mode,
        page_limit=page_limit or 1,
        crawl_depth=settings.crawl_depth,
        request_delay_ms=settings.request_delay_ms,
        page_timeout_ms=settings.page_timeout_ms,
        ignored_url_patterns=settings.ignored_url_patterns,
        stay_within_domain=settings.stay_within_domain,
        respect_robots_txt=settings.respect_robots_txt,
        skip_previously_scanned_pages=settings.skip_previously_scanned_pages,
        wcag_standard=settings.wcag_standard,
        include_best_practices=settings.include_best_practices,
        previously_scanned_urls=frozenset(previously_scanned_urls),
    )

    execution_mode = get_scan_execution_mode()
    should_enqueue_scan = mode == "multi" or execution_mode == SCAN_EXECUTION_MODE_WORKER

    if should_enqueue_scan:
        try:
            job_status = "queued" if execution_mode == SCAN_EXECUTION_MODE_WORKER else "running"
            scan_run = create_scan_job(
                db,
                user_id=current_user.id,
                requested_url=requested_url,
                started_at=started_at,
                mode=mode,
                page_limit=page_limit,
                status=job_status,
                scan_options=serialize_scan_options(options),
            )
        except Exception as exc:
            db.rollback()
            raise HTTPException(status_code=500, detail="Failed to create scan job") from exc

        background_options = replace(options, run_browser_analysis_for_multi=True)
        if mode == "multi" and execution_mode == SCAN_EXECUTION_MODE_BACKGROUND:
            background_tasks.add_task(
                run_multi_page_scan_job,
                scan_run.id,
                requested_url,
                background_options,
            )

        return ScanPageResponse(
            scan_id=str(scan_run.id),
            status=job_status,
            url=requested_url,
            scanned_at=started_at.isoformat(),
            mode=mode,
            pages_scanned=0,
            pages_skipped=0,
            scanned_page_urls=[],
            skipped_page_urls=[],
            queued_page_urls=[],
            excluded_page_urls=[],
            current_page_url=None,
            worker_attempts=0,
            max_worker_attempts=3,
            last_error=None,
            summary={"total_issues": 0, "high": 0, "medium": 0, "low": 0},
            issues=[],
        )

    try:
        result = scan_page(requested_url, options)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ScanError as exc:
        try:
            save_failed_scan(
                db,
                user_id=current_user.id,
                requested_url=requested_url,
                error_message=exc.message,
                started_at=started_at,
                completed_at=datetime.now(UTC),
                mode=mode,
                page_limit=page_limit,
                scan_options=serialize_scan_options(options),
            )
        except Exception:
            db.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    completed_at = datetime.fromisoformat(result.scanned_at)

    try:
        saved_scan = save_completed_scan(
            db,
            user_id=current_user.id,
            requested_url=requested_url,
            result=result,
            started_at=started_at,
            completed_at=completed_at,
            mode=mode,
            page_limit=page_limit,
            scan_options=serialize_scan_options(options),
        )
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail="Failed to save scan result") from exc

    result.scan_id = str(saved_scan.id)
    return result


@router.get("/scans", response_model=SavedScanListResponse)
def get_scans(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    status: ScanStatus | None = Query(default=None),
    mode: ScanMode | None = Query(default=None),
    q: StorableText | None = Query(default=None, max_length=MAX_URL_LENGTH),
    sort: ScanSort = Query(default="newest"),
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db_session),
):
    current_user = _get_user_from_authorization_header(db, authorization)
    user_id = current_user.id
    if get_scan_execution_mode() == SCAN_EXECUTION_MODE_WORKER:
        recover_stale_running_scans(
            db,
            stale_after_seconds=get_scan_worker_stale_after_seconds(),
            user_id=user_id,
        )
    return list_saved_scans(
        db,
        user_id=user_id,
        limit=limit,
        offset=offset,
        status=status,
        mode=mode,
        q=q,
        sort=sort,
    )


@router.get("/scans/{scan_id}", response_model=SavedScanResponse)
def get_scan(
    scan_id: UUID,
    include_issues: bool = Query(
        default=True,
        description=(
            "Set false for lightweight status polling: the response keeps the "
            "same shape with summary/queue metadata but an empty issues list."
        ),
    ),
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db_session),
):
    current_user = _get_user_from_authorization_header(db, authorization)
    user_id = current_user.id
    scan_run = get_saved_scan(
        db,
        scan_id,
        user_id,
        include_issues=include_issues,
    )
    if scan_run is None:
        raise HTTPException(status_code=404, detail="Scan not found")
    if worker_scan_is_stale(scan_run):
        recover_stale_running_scans(
            db,
            stale_after_seconds=get_scan_worker_stale_after_seconds(),
            user_id=user_id,
            scan_id=scan_id,
        )
        scan_run = get_saved_scan(
            db, scan_id, user_id, include_issues=include_issues
        )
        if scan_run is None:
            raise HTTPException(status_code=404, detail="Scan not found")
    latest_issue_id = None
    if not include_issues and (scan_run.worker_attempts or 0) > 1 and scan_run.total_issues:
        latest_issue_id = get_latest_scan_issue_id(db, scan_id)
    return to_saved_scan_response(
        scan_run, include_issues=include_issues, latest_issue_id=latest_issue_id
    )


@router.post("/scans/{scan_id}/cancel", response_model=SavedScanResponse)
def cancel_scan(
    scan_id: UUID,
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db_session),
):
    """Cancel a queued scan or request that a running scan stop between pages."""
    current_user = _get_user_from_authorization_header(db, authorization)
    scan_run = get_saved_scan(db, scan_id, current_user.id)
    if scan_run is None:
        raise HTTPException(status_code=404, detail="Scan not found")
    if scan_run.status not in ACTIVE_SCAN_STATUSES:
        raise HTTPException(
            status_code=409,
            detail="Scan is already finished and can no longer be cancelled.",
        )

    updated_scan = request_scan_cancel(db, scan_id, current_user.id)
    if updated_scan is None:
        raise HTTPException(status_code=404, detail="Scan not found")
    if updated_scan.status in {"complete", "error"}:
        raise HTTPException(
            status_code=409,
            detail="Scan is already finished and can no longer be cancelled.",
        )
    return to_saved_scan_response(updated_scan)


@router.post("/scans/{scan_id}/queue/remove", response_model=SavedScanResponse)
def remove_scan_queue_page(
    scan_id: UUID,
    request: ScanQueuePageRequest,
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db_session),
):
    current_user = _get_user_from_authorization_header(db, authorization)
    scan_run = remove_queued_scan_page(db, scan_id, current_user.id, request.url)
    if scan_run is None:
        raise HTTPException(status_code=404, detail="Scan not found")
    return to_saved_scan_response(scan_run)


@router.post("/scans/{scan_id}/queue/prioritize", response_model=SavedScanResponse)
def prioritize_scan_queue_page(
    scan_id: UUID,
    request: ScanQueuePageRequest,
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db_session),
):
    current_user = _get_user_from_authorization_header(db, authorization)
    scan_run = prioritize_queued_scan_page(db, scan_id, current_user.id, request.url)
    if scan_run is None:
        raise HTTPException(status_code=404, detail="Scan not found")
    return to_saved_scan_response(scan_run)


@router.delete("/scans")
def delete_scans(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db_session),
):
    current_user = _get_user_from_authorization_header(db, authorization)
    deleted = clear_saved_scans(db, current_user.id)
    return {"deleted_scan_runs": deleted}
