from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import uuid

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.models.auth import EmailVerificationToken, PasswordResetToken, User, UserSession
from app.models.mcp import McpAccountLink
from app.models.preferences import AppPreferences
from app.schemas.auth import UserResponse
from app.services.auth_service import (
    decode_session_token,
    hash_session_token,
    unusable_password_hash,
)


class EmailAlreadyUsedError(Exception):
    """Another request saved an account with this address first."""


def get_user_by_email(session: Session, email: str) -> User | None:
    return session.scalar(select(User).where(User.email == email.lower()))


def create_user(
    session: Session,
    *,
    name: str,
    email: str,
    password_hash: str,
    email_verified_at: datetime | None = None,
) -> User:
    user = User(
        name=name,
        email=email.lower(),
        password_hash=password_hash,
        email_verified_at=email_verified_at,
    )
    session.add(user)
    try:
        session.commit()
    except IntegrityError as exc:
        # Two requests at the same moment can both see that the address is
        # free. The database accepts only the first one.
        session.rollback()
        raise EmailAlreadyUsedError from exc
    session.refresh(user)
    return user


def get_or_create_oauth_user(
    session: Session,
    *,
    name: str,
    email: str,
) -> User:
    """Return the account for an email address that Google has already checked.

    * No account yet: create one that is confirmed. It has no usable password
      until the user sets one through "Forgot password".
    * Confirmed account: both sign-ins belong to the same person, so use it.
    * Unconfirmed account: somebody else may have made it, so the Google user
      takes it over and the earlier login stops working.
    """
    existing = get_user_by_email(session, email)
    if existing is None:
        try:
            return create_user(
                session,
                name=name,
                email=email,
                password_hash=unusable_password_hash(),
                email_verified_at=datetime.now(UTC),
            )
        except EmailAlreadyUsedError:
            existing = get_user_by_email(session, email)
            if existing is None:
                raise
    if existing.email_verified_at is None:
        existing.name = name
        claim_unconfirmed_account(
            session, user=existing, password_hash=unusable_password_hash()
        )
    return existing


def claim_unconfirmed_account(session: Session, *, user: User, password_hash: str) -> None:
    """Give an unconfirmed account to the person who proved to own its email.

    The person who made the account may be somebody else. Every way back in is
    removed: the password, open logins, unused links and the ChatGPT link. The
    saved AI key and notification address could be theirs too. Scans stay.
    """
    session.execute(delete(McpAccountLink).where(McpAccountLink.user_id == user.id))
    session.execute(
        update(AppPreferences)
        .where(AppPreferences.user_id == user.id)
        .values(encrypted_api_key=None, email_address=None)
    )
    invalidate_unused_password_reset_tokens(session, user=user)
    update_user_password(session, user=user, password_hash=password_hash)
    # Last on purpose. If the server stops halfway, the account stays
    # unconfirmed and the old password never works on a confirmed one.
    mark_email_verified(session, user=user)


def mark_email_verified(session: Session, *, user: User) -> None:
    """Remember that the address is confirmed. Its links are not needed anymore."""
    user.email_verified_at = datetime.now(UTC)
    session.execute(
        delete(EmailVerificationToken).where(EmailVerificationToken.user_id == user.id)
    )
    session.commit()


def create_email_verification_token(
    session: Session,
    *,
    user: User,
    token_hash: str,
    expires_at: datetime,
) -> None:
    session.add(
        EmailVerificationToken(user_id=user.id, token_hash=token_hash, expires_at=expires_at)
    )
    session.commit()


def get_valid_email_verification_token(
    session: Session, token_hash: str
) -> EmailVerificationToken | None:
    return session.scalar(
        select(EmailVerificationToken)
        .options(joinedload(EmailVerificationToken.user))
        .where(
            EmailVerificationToken.token_hash == token_hash,
            EmailVerificationToken.expires_at > datetime.now(UTC),
        )
    )


def count_recent_links(
    session: Session,
    model: type[EmailVerificationToken] | type[PasswordResetToken],
    *,
    user: User,
) -> int:
    """Count the links of one kind that were made for the user in the last hour."""
    return session.scalar(
        select(func.count())
        .select_from(model)
        .where(
            model.user_id == user.id,
            model.created_at > datetime.now(UTC) - timedelta(hours=1),
        )
    ) or 0


def update_user_password(session: Session, *, user: User, password_hash: str) -> User:
    """Change the password and end all open sessions of the user.

    Somebody who stole the old password may still be signed in.
    """
    user.password_hash = password_hash
    session.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    session.commit()
    session.refresh(user)
    return user


def create_password_reset_token(
    session: Session,
    *,
    user: User,
    token_hash: str,
    expires_at: datetime,
) -> PasswordResetToken:
    reset_token = PasswordResetToken(
        user_id=user.id,
        token_hash=token_hash,
        expires_at=expires_at,
    )
    session.add(reset_token)
    session.commit()
    return reset_token


@dataclass(frozen=True)
class ReservedResetLink:
    """A saved reset link whose email is still on its way."""

    id: uuid.UUID
    older_ids: list[uuid.UUID]


def reserve_password_reset_link(
    session: Session,
    *,
    user_id: uuid.UUID,
    token_hash: str,
    expires_at: datetime,
    max_per_hour: int,
) -> ReservedResetLink | None:
    """Save a new link before its email is sent, or return None at the limit.

    Saving first makes many requests at the same moment count each other. After
    sending, call ``keep_reset_link`` or ``drop_reset_link``.
    """
    # The lock lets requests for one user count one after the other.
    user = session.get(User, user_id, with_for_update=True)
    if user is None or count_recent_links(session, PasswordResetToken, user=user) >= max_per_hour:
        return None
    older_ids = list(
        session.scalars(
            select(PasswordResetToken.id).where(
                PasswordResetToken.user_id == user.id,
                PasswordResetToken.used_at.is_(None),
            )
        )
    )
    link = create_password_reset_token(
        session, user=user, token_hash=token_hash, expires_at=expires_at
    )
    return ReservedResetLink(id=link.id, older_ids=older_ids)


def keep_reset_link(session: Session, link: ReservedResetLink) -> None:
    """The email was sent, so the links from before it are not needed anymore."""
    session.execute(
        update(PasswordResetToken)
        .where(PasswordResetToken.id.in_(link.older_ids), PasswordResetToken.used_at.is_(None))
        .values(used_at=datetime.now(UTC))
    )
    session.commit()


def drop_reset_link(session: Session, link: ReservedResetLink) -> None:
    """The email was not sent. The link must not count, and older ones stay."""
    session.execute(delete(PasswordResetToken).where(PasswordResetToken.id == link.id))
    session.commit()


def invalidate_unused_password_reset_tokens(
    session: Session,
    *,
    user: User,
) -> int:
    consumed_at = datetime.now(UTC)
    reset_tokens = list(
        session.scalars(
            select(PasswordResetToken).where(
                PasswordResetToken.user_id == user.id,
                PasswordResetToken.used_at.is_(None),
            )
        )
    )
    for reset_token in reset_tokens:
        reset_token.used_at = consumed_at
    session.commit()
    return len(reset_tokens)


def get_valid_reset_token(
    session: Session, token_hash: str
) -> PasswordResetToken | None:
    return session.scalar(
        select(PasswordResetToken)
        .options(joinedload(PasswordResetToken.user))
        .where(
            PasswordResetToken.token_hash == token_hash,
            PasswordResetToken.used_at.is_(None),
            PasswordResetToken.expires_at > datetime.now(UTC),
        )
    )


def consume_reset_token(session: Session, reset_token: PasswordResetToken) -> None:
    reset_token.used_at = datetime.now(UTC)
    session.commit()


def create_user_session(
    session: Session,
    *,
    user: User,
    token_jti: str,
    expires_at: datetime,
) -> UserSession:
    user_session = UserSession(
        user_id=user.id,
        token_hash=hash_session_token(token_jti),
        expires_at=expires_at,
    )
    session.add(user_session)
    session.commit()
    session.refresh(user_session)
    return user_session


def get_user_for_token(session: Session, token: str) -> User | None:
    payload = decode_session_token(token)
    if payload is None:
        return None

    statement = (
        select(UserSession)
        .options(joinedload(UserSession.user))
        .where(
            UserSession.token_hash == hash_session_token(str(payload["jti"])),
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > datetime.now(UTC),
        )
    )
    user_session = session.scalar(statement)
    return user_session.user if user_session else None


def revoke_user_session(session: Session, token: str) -> bool:
    payload = decode_session_token(token)
    if payload is None:
        return False

    user_session = session.scalar(
        select(UserSession).where(
            UserSession.token_hash == hash_session_token(str(payload["jti"])),
            UserSession.revoked_at.is_(None),
        )
    )
    if user_session is None:
        return False

    user_session.revoked_at = datetime.now(UTC)
    session.commit()
    return True


def to_user_response(user: User) -> UserResponse:
    return UserResponse(
        id=str(user.id),
        name=user.name,
        email=user.email,
        created_at=user.created_at.isoformat(),
    )
