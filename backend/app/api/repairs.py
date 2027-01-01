"""Grouped AI repair guidance and export HTTP endpoints."""

from __future__ import annotations

from uuid import UUID
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.db import get_db_session
from app.repositories.scan_repository import get_saved_scan
from app.repositories.repair_suggestion_repository import (
    get_existing_suggestion,
    get_repair_suggestion_group,
    list_repair_suggestion_groups,
    save_repair_suggestion,
    to_repair_suggestion_response,
)
from app.schemas.repair_suggestion import (
    GenerateRepairSuggestionRequest,
    RepairSuggestionBundleResponse,
    RepairSuggestionGroupsResponse,
    RepairSuggestionResponse,
)
from app.services.repair_bundle_service import RepairBundleError, build_repair_bundle
from app.services.repair_suggestion_service import (
    RepairSuggestionGenerationError,
    generate_grouped_repair_suggestion,
    normalize_repair_suggestion_provider,
    resolve_repair_suggestion_model,
)
from app.repositories.preferences_repository import get_preferences
from app.services import rate_limit
from app.utils.encryption import decrypt_api_key
from app.api.dependencies import (
    _enforce_rate_limit,
    _get_user_from_authorization_header,
)

router = APIRouter()


@router.get(
    "/scans/{scan_id}/repair-suggestion-groups",
    response_model=RepairSuggestionGroupsResponse,
)
def get_repair_suggestion_groups(
    scan_id: UUID,
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db_session),
):
    current_user = _get_user_from_authorization_header(db, authorization)
    scan_run = get_saved_scan(db, scan_id, current_user.id)
    if scan_run is None:
        raise HTTPException(status_code=404, detail="Scan not found")

    return RepairSuggestionGroupsResponse(
        scan_id=str(scan_run.id),
        groups=list_repair_suggestion_groups(db, scan_run),
    )


@router.post(
    "/scans/{scan_id}/repair-suggestion-groups/{group_key}/generate",
    response_model=RepairSuggestionResponse,
)
def generate_repair_suggestion_group(
    scan_id: UUID,
    group_key: str,
    request: GenerateRepairSuggestionRequest,
    http_request: Request,
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db_session),
):
    current_user = _get_user_from_authorization_header(db, authorization)
    scan_run = get_saved_scan(db, scan_id, current_user.id)
    if scan_run is None:
        raise HTTPException(status_code=404, detail="Scan not found")

    group = get_repair_suggestion_group(scan_run, group_key)
    if group is None:
        raise HTTPException(status_code=404, detail="Repair suggestion group not found")

    existing = get_existing_suggestion(
        db,
        scan_run_id=scan_run.id,
        user_id=current_user.id,
        group_key=group_key,
    )
    if existing is not None and not request.force:
        return to_repair_suggestion_response(existing)

    prefs = get_preferences(db, current_user.id)
    provider = normalize_repair_suggestion_provider(
        prefs.active_suggestion_provider or prefs.ai_provider
    )
    model = resolve_repair_suggestion_model(provider, prefs.ai_model)
    api_key = decrypt_api_key(prefs.encrypted_api_key)
    if not api_key:
        raise HTTPException(
            status_code=400,
            detail="Add an AI provider API key in Preferences before generating repair suggestions.",
        )

    # Keep the id in a plain variable for use after the session is closed.
    user_id = current_user.id

    # Checked here, so only requests that really call the AI use the limit.
    _enforce_rate_limit(
        http_request,
        scope=rate_limit.REPAIR_SCOPE,
        identity=f"user:{user_id}",
    )

    # The AI can take 45 seconds. Give the database connection back first,
    # because a few waiting AI calls would otherwise use up the whole pool.
    db.close()

    try:
        draft = generate_grouped_repair_suggestion(
            provider=provider,
            model=model,
            api_key=api_key,
            group=group,
        )
    except RepairSuggestionGenerationError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    # Read the scan again: the user may have deleted it while the AI was busy.
    scan_run = get_saved_scan(db, scan_id, user_id)
    if scan_run is None:
        raise HTTPException(status_code=404, detail="Scan not found")

    suggestion = save_repair_suggestion(
        db,
        scan_run=scan_run,
        group=group,
        provider=provider,
        model=model,
        draft=draft,
    )
    return to_repair_suggestion_response(suggestion)


@router.get(
    "/scans/{scan_id}/repair-suggestion-bundle",
    response_model=RepairSuggestionBundleResponse,
)
def get_repair_suggestion_bundle(
    scan_id: UUID,
    bundle_format: str = Query(default="markdown", alias="format"),
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db_session),
):
    """Export every repair suggestion for a scan as one downloadable document.

    ``format`` accepts ``markdown`` (default) or ``json``; any other value is a
    400 so clients fail loudly instead of silently getting markdown.
    """
    current_user = _get_user_from_authorization_header(db, authorization)
    scan_run = get_saved_scan(db, scan_id, current_user.id)
    if scan_run is None:
        raise HTTPException(status_code=404, detail="Scan not found")

    groups = list_repair_suggestion_groups(db, scan_run)
    try:
        return build_repair_bundle(scan_run, groups, bundle_format=bundle_format)
    except RepairBundleError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
