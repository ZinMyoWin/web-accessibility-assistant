from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.preferences import AppPreferences
from app.schemas.preferences import AppPreferencesUpdate
from app.utils.encryption import encrypt_api_key


def _find_preferences(db: Session, user_id: UUID) -> AppPreferences | None:
    return db.query(AppPreferences).filter(AppPreferences.user_id == user_id).first()


def _create_default_preferences(db: Session, user_id: UUID) -> AppPreferences:
    prefs = AppPreferences(user_id=user_id)
    db.add(prefs)
    try:
        db.commit()
    except IntegrityError:
        # The website asks for the settings several times at once. Two requests
        # can both see that there is no row yet, and the database accepts only
        # the first new row. That row is the right answer for both.
        db.rollback()
        existing = _find_preferences(db, user_id)
        if existing is None:
            raise
        return existing
    db.refresh(prefs)
    return prefs


def get_preferences(db: Session, user_id: UUID) -> AppPreferences:
    prefs = _find_preferences(db, user_id)
    if not prefs:
        prefs = _create_default_preferences(db, user_id)
    elif prefs.skip_previously_scanned_pages is None:
        prefs.skip_previously_scanned_pages = True
        db.commit()
        db.refresh(prefs)
    return prefs


def update_preferences(
    db: Session,
    user_id: UUID,
    update_data: AppPreferencesUpdate,
) -> AppPreferences:
    prefs = get_preferences(db, user_id)
    data = update_data.model_dump(exclude_unset=True)

    clear_api_key = bool(data.pop("clear_api_key", False))
    api_key_val = data.pop("api_key", None)

    if clear_api_key:
        prefs.encrypted_api_key = None
    elif api_key_val is not None and api_key_val.strip():
        prefs.encrypted_api_key = encrypt_api_key(api_key_val)

    for key, value in data.items():
        setattr(prefs, key, value)

    db.commit()
    db.refresh(prefs)
    return prefs


def reset_preferences(db: Session, user_id: UUID) -> AppPreferences:
    existing = _find_preferences(db, user_id)
    if existing:
        db.delete(existing)
        db.flush()

    return _create_default_preferences(db, user_id)
