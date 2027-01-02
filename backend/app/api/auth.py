"""Account, session and password-reset HTTP endpoints."""

from __future__ import annotations

import os
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request
from sqlalchemy import Connection, Engine
from sqlalchemy.orm import Session

from app.db import get_db_session
from app.models.auth import EmailVerificationToken, User
from app.repositories.auth_repository import (
    EmailAlreadyUsedError,
    claim_unconfirmed_account,
    count_recent_links,
    create_email_verification_token,
    create_user,
    create_user_session,
    drop_reset_link,
    get_or_create_oauth_user,
    get_user_by_email,
    get_valid_email_verification_token,
    get_valid_reset_token,
    invalidate_unused_password_reset_tokens,
    keep_reset_link,
    mark_email_verified,
    reserve_password_reset_link,
    revoke_user_session,
    to_user_response,
    update_user_password,
)
from app.schemas.auth import (
    AuthResponse,
    ForgotPasswordRequest,
    GoogleAuthRequest,
    LoginRequest,
    MessageResponse,
    ResetPasswordRequest,
    SignupRequest,
    UserResponse,
    VerifyEmailRequest,
)
from app.services.auth_service import (
    create_session_token,
    generate_email_verification_token,
    generate_reset_token,
    hash_password,
    hash_session_token,
    unusable_password_hash,
    verify_password,
)
from app.services import email_service, rate_limit
from app.api.dependencies import (
    _client_ip,
    _enforce_rate_limit,
    _get_bearer_token,
    _get_user_from_authorization_header,
    is_trusted_website_server,
)

router = APIRouter()

# Checking a password takes a moment on purpose. Doing it for unknown emails as
# well hides whether an account exists.
_UNKNOWN_USER_PASSWORD_HASH = unusable_password_hash()

_EMAIL_NOT_AVAILABLE = (
    "We cannot send emails right now, and we need one to confirm your address. "
    "Please try again later."
)
_RESET_NOT_AVAILABLE = (
    "We cannot send emails right now, so you cannot get a reset link. "
    "Please try again later."
)


def _account_exists_error() -> HTTPException:
    return HTTPException(
        status_code=409,
        detail='An account with this email already exists. Log in, or use "Forgot password?".',
    )


def _start_session(db: Session, user: User) -> AuthResponse:
    token, token_jti, expires_at = create_session_token(user.id)
    create_user_session(db, user=user, token_jti=token_jti, expires_at=expires_at)
    return AuthResponse(token=token, user=to_user_response(user))


def _send_confirmation_link(db: Session, user: User) -> None:
    """Email a new confirmation link.

    Older links keep working, because emails can arrive late or out of order.
    After five links in an hour no more are sent, so nobody can fill the inbox
    of a stranger. The user can still open one of those five.
    """
    if count_recent_links(db, EmailVerificationToken, user=user) >= email_service.MAX_EMAILS_PER_HOUR:
        return
    raw_token, token_hash, expires_at = generate_email_verification_token()
    try:
        email_service.send_confirmation_email(user.email, raw_token)
    except email_service.EmailNotSentError as exc:
        raise HTTPException(status_code=503, detail=_EMAIL_NOT_AVAILABLE) from exc
    # Saved after sending, so an email that failed does not count for the limit.
    create_email_verification_token(db, user=user, token_hash=token_hash, expires_at=expires_at)


def _send_reset_link(database: Engine | Connection, user_id: UUID, email: str) -> None:
    """Save a reset link, email it, then settle what that means for older links.

    This runs after the answer. Sending can take seconds, so no database
    connection is held meanwhile. Otherwise slow emails could use them all up.
    """
    raw_token, token_hash, expires_at = generate_reset_token()
    with Session(database) as db:
        link = reserve_password_reset_link(
            db,
            user_id=user_id,
            token_hash=token_hash,
            expires_at=expires_at,
            max_per_hour=email_service.MAX_EMAILS_PER_HOUR,
        )
    if link is None:
        return
    try:
        email_service.send_password_reset_email(email, raw_token)
        settle = keep_reset_link
    except email_service.EmailNotSentError:
        # Already in the server log. The visitor has their answer by now.
        settle = drop_reset_link
    with Session(database) as db:
        settle(db, link)


@router.post("/auth/signup", response_model=MessageResponse)
def signup(
    request: SignupRequest,
    http_request: Request,
    db: Session = Depends(get_db_session),
):
    _enforce_rate_limit(
        http_request,
        scope=rate_limit.AUTH_SCOPE,
        identity=_client_ip(http_request),
    )
    # Check first. Otherwise we would save an account that nobody can confirm.
    if not email_service.can_send_email():
        raise HTTPException(status_code=503, detail=_EMAIL_NOT_AVAILABLE)
    if get_user_by_email(db, request.email):
        raise _account_exists_error()

    try:
        user = create_user(
            db,
            name=request.name,
            email=request.email,
            password_hash=hash_password(request.password),
        )
    except EmailAlreadyUsedError as exc:
        raise _account_exists_error() from exc
    _send_confirmation_link(db, user)
    return MessageResponse(
        message="We sent you an email. Open the link in it to finish your account."
    )


@router.post("/auth/verify-email", response_model=AuthResponse)
def verify_email(
    request: VerifyEmailRequest,
    http_request: Request,
    db: Session = Depends(get_db_session),
):
    """Confirm an email address and log in.

    It needs two things from the same person: the link shows that they can read
    the inbox, and the password shows that they made the account. A click alone
    is not enough. Otherwise a stranger could sign up with your address and wait
    until you click.
    """
    _enforce_rate_limit(
        http_request,
        scope=rate_limit.AUTH_SCOPE,
        identity=_client_ip(http_request),
    )
    link = get_valid_email_verification_token(db, hash_session_token(request.token))
    if link is None:
        raise HTTPException(status_code=400, detail="This link is invalid or has expired.")
    user = link.user
    if not verify_password(request.password, user.password_hash):
        raise HTTPException(status_code=401, detail="The password is not correct.")

    mark_email_verified(db, user=user)
    return _start_session(db, user)


@router.post("/auth/login", response_model=AuthResponse)
def login(
    request: LoginRequest,
    http_request: Request,
    db: Session = Depends(get_db_session),
):
    _enforce_rate_limit(
        http_request,
        scope=rate_limit.AUTH_SCOPE,
        identity=_client_ip(http_request),
    )
    user = get_user_by_email(db, request.email)
    password_hash = user.password_hash if user else _UNKNOWN_USER_PASSWORD_HASH
    if not verify_password(request.password, password_hash) or user is None:
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    if user.email_verified_at is None:
        _send_confirmation_link(db, user)
        raise HTTPException(
            status_code=403,
            detail="Confirm your email address first. Open the link that we emailed to you.",
        )
    return _start_session(db, user)


@router.get("/auth/me", response_model=UserResponse)
def get_current_user(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db_session),
):
    user = _get_user_from_authorization_header(db, authorization)
    return to_user_response(user)


@router.post("/auth/logout")
def logout(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db_session),
):
    token = _get_bearer_token(authorization)
    revoke_user_session(db, token)
    return {"logged_out": True}


@router.post("/auth/google", response_model=AuthResponse)
def google_auth(
    request: GoogleAuthRequest,
    x_oauth_proxy_secret: str | None = Header(default=None),
    db: Session = Depends(get_db_session),
):
    """Exchange a Google-verified profile (forwarded by the trusted Next.js
    server after it completes the OAuth code exchange) for a backend session
    token. The shared OAUTH_PROXY_SECRET prevents arbitrary clients from
    minting tokens for any email.

    NOTE (scaffold): set OAUTH_PROXY_SECRET in both the backend and frontend
    environments to enable this endpoint.
    """
    if not os.getenv("OAUTH_PROXY_SECRET"):
        raise HTTPException(
            status_code=503,
            detail="Google sign-in is not configured on the server.",
        )
    if not is_trusted_website_server(x_oauth_proxy_secret):
        raise HTTPException(status_code=401, detail="Invalid OAuth proxy secret.")

    user = get_or_create_oauth_user(db, name=request.name, email=request.email)
    return _start_session(db, user)


@router.post("/auth/forgot-password", response_model=MessageResponse)
def forgot_password(
    request: ForgotPasswordRequest,
    http_request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db_session),
):
    """Email a link to set a new password.

    The answer is the same for every address, so nobody can find out which ones
    have an account. The link is made and emailed after the answer, because the
    extra waiting time would show it too.
    """
    _enforce_rate_limit(
        http_request,
        scope=rate_limit.AUTH_SCOPE,
        identity=_client_ip(http_request),
    )
    # Only looks at the settings, before the account, so it is equal for everybody.
    if not email_service.can_send_email():
        raise HTTPException(status_code=503, detail=_RESET_NOT_AVAILABLE)

    user = get_user_by_email(db, request.email)
    if user is not None:
        background_tasks.add_task(_send_reset_link, db.get_bind(), user.id, user.email)
    db.commit()  # Give the connection back now, not after the email.
    return MessageResponse(
        message="If an account exists for that email, a reset link has been sent."
    )


@router.post("/auth/reset-password", response_model=MessageResponse)
def reset_password(
    request: ResetPasswordRequest,
    http_request: Request,
    db: Session = Depends(get_db_session),
):
    """Set a new password and sign the user out on every device.

    This also confirms the address, because the link was in the user's inbox.
    """
    _enforce_rate_limit(
        http_request,
        scope=rate_limit.AUTH_SCOPE,
        identity=_client_ip(http_request),
    )
    reset_token = get_valid_reset_token(db, hash_session_token(request.token))
    if reset_token is None:
        raise HTTPException(
            status_code=400,
            detail="This reset link is invalid or has expired.",
        )

    user = reset_token.user
    password_hash = hash_password(request.password)
    if user.email_verified_at is None:
        # Only the owner of the inbox could open this link.
        claim_unconfirmed_account(db, user=user, password_hash=password_hash)
    else:
        update_user_password(db, user=user, password_hash=password_hash)
        invalidate_unused_password_reset_tokens(db, user=user)
    return MessageResponse(message="Your password has been updated. You can now log in.")
