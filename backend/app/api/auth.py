"""Account, session and password-reset HTTP endpoints."""

from __future__ import annotations

import os
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from app.db import get_db_session
from app.repositories.auth_repository import (
    create_password_reset_token,
    create_user,
    create_user_session,
    get_or_create_oauth_user,
    get_user_by_email,
    get_valid_reset_token,
    invalidate_unused_password_reset_tokens,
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
)
from app.services.auth_service import (
    create_session_token,
    generate_reset_token,
    hash_password,
    hash_session_token,
    unusable_password_hash,
    verify_password,
)
from app.services import rate_limit
from app.config import (
    get_password_reset_link_logging_enabled,
)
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


@router.post("/auth/signup", response_model=AuthResponse)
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
    if get_user_by_email(db, request.email):
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    user = create_user(
        db,
        name=request.name,
        email=request.email,
        password_hash=hash_password(request.password),
    )
    token, token_jti, expires_at = create_session_token(user.id)
    create_user_session(db, user=user, token_jti=token_jti, expires_at=expires_at)
    return AuthResponse(token=token, user=to_user_response(user))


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

    token, token_jti, expires_at = create_session_token(user.id)
    create_user_session(db, user=user, token_jti=token_jti, expires_at=expires_at)
    return AuthResponse(token=token, user=to_user_response(user))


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
    token, token_jti, expires_at = create_session_token(user.id)
    create_user_session(db, user=user, token_jti=token_jti, expires_at=expires_at)
    return AuthResponse(token=token, user=to_user_response(user))


@router.post("/auth/forgot-password", response_model=MessageResponse)
def forgot_password(
    request: ForgotPasswordRequest,
    http_request: Request,
    db: Session = Depends(get_db_session),
):
    """Begin the password-reset flow.

    Always responds with the same message so callers cannot probe which emails
    are registered. When the email exists a single-use reset token is created.

    NOTE (scaffold): delivering the reset link by email is not wired up yet.
    Set PASSWORD_RESET_LOG_LINKS=true in local development only to log the link
    and exercise the flow end to end.
    """
    _enforce_rate_limit(
        http_request,
        scope=rate_limit.AUTH_SCOPE,
        identity=_client_ip(http_request),
    )
    generic_message = (
        "If an account exists for that email, a reset link has been sent."
    )
    user = get_user_by_email(db, request.email)
    if user is None:
        return MessageResponse(message=generic_message)

    raw_token, token_hash, expires_at = generate_reset_token()
    invalidate_unused_password_reset_tokens(db, user=user)
    create_password_reset_token(
        db, user=user, token_hash=token_hash, expires_at=expires_at
    )

    if get_password_reset_link_logging_enabled():
        frontend_base_url = os.getenv("FRONTEND_BASE_URL", "http://localhost:3000")
        reset_link = f"{frontend_base_url}/reset-password?token={raw_token}"
        # TODO: replace local-only console logging with transactional email.
        print(f"[password-reset] reset link for {user.email}: {reset_link}")

    return MessageResponse(message=generic_message)


@router.post("/auth/reset-password", response_model=MessageResponse)
def reset_password(
    request: ResetPasswordRequest,
    http_request: Request,
    db: Session = Depends(get_db_session),
):
    """Set a new password and sign the user out on every device."""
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

    update_user_password(
        db,
        user=reset_token.user,
        password_hash=hash_password(request.password),
    )
    invalidate_unused_password_reset_tokens(db, user=reset_token.user)
    return MessageResponse(message="Your password has been updated. You can now log in.")
