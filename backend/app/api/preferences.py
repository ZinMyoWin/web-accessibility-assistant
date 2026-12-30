"""User preference HTTP endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header
from sqlalchemy.orm import Session

from app.db import get_db_session
from app.schemas.preferences import AppPreferencesResponse, AppPreferencesUpdate
from app.repositories.preferences_repository import (
    get_preferences,
    reset_preferences,
    update_preferences,
)
from app.api.dependencies import (
    _get_user_from_authorization_header,
)

router = APIRouter()


@router.get("/preferences", response_model=AppPreferencesResponse)
def get_app_preferences(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db_session),
):
    current_user = _get_user_from_authorization_header(db, authorization)
    prefs = get_preferences(db, current_user.id)
    # Expose if a key is stored, but do not expose the encrypted key itself
    has_api_key = bool(prefs.encrypted_api_key)
    return AppPreferencesResponse.model_validate(prefs).model_copy(update={"has_api_key": has_api_key})


@router.put("/preferences", response_model=AppPreferencesResponse)
def update_app_preferences(
    update_data: AppPreferencesUpdate,
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db_session),
):
    current_user = _get_user_from_authorization_header(db, authorization)
    prefs = update_preferences(db, current_user.id, update_data)
    has_api_key = bool(prefs.encrypted_api_key)
    return AppPreferencesResponse.model_validate(prefs).model_copy(update={"has_api_key": has_api_key})


@router.post("/preferences/reset", response_model=AppPreferencesResponse)
def reset_app_preferences(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db_session),
):
    current_user = _get_user_from_authorization_header(db, authorization)
    prefs = reset_preferences(db, current_user.id)
    has_api_key = bool(prefs.encrypted_api_key)
    return AppPreferencesResponse.model_validate(prefs).model_copy(update={"has_api_key": has_api_key})
