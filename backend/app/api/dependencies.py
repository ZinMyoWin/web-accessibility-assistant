"""Shared HTTP authentication and rate-limit checks."""

from __future__ import annotations

import math
from fastapi import HTTPException, Request
from sqlalchemy.orm import Session

from app.models.auth import User
from app.repositories.auth_repository import get_user_for_token
from app.services import metrics, rate_limit


_RATE_LIMIT_DETAILS = {
    rate_limit.AUTH_SCOPE: (
        "Too many authentication attempts. Please retry in {seconds} seconds."
    ),
    rate_limit.SCAN_SCOPE: "Too many scan requests. Please retry in {seconds} seconds.",
}


def _client_ip(request: Request) -> str:
    """Rate-limit identity for unauthenticated endpoints.

    Uses the socket peer address. Deployments behind a reverse proxy should
    terminate rate limiting at the proxy (or forward a trusted client address)
    because every proxied request otherwise shares the proxy's address.
    """
    client = request.client
    return client.host if client and client.host else "unknown"


def _enforce_rate_limit(request: Request, *, scope: str, identity: str) -> None:
    """Consume one rate-limit token or raise HTTP 429 with ``Retry-After``.

    NOTE: the limiter is per-process. See ``app.services.rate_limit`` for the
    horizontal-scaling caveat.
    """
    allowed, retry_after_seconds = rate_limit.check_rate_limit(
        scope=scope,
        identity=identity,
    )
    if allowed:
        return

    metrics.record_rate_limited(scope)
    retry_after = max(1, math.ceil(retry_after_seconds))
    detail_template = _RATE_LIMIT_DETAILS.get(
        scope, "Too many requests. Please retry in {seconds} seconds."
    )
    raise HTTPException(
        status_code=429,
        detail=detail_template.format(seconds=retry_after),
        headers={"Retry-After": str(retry_after)},
    )


def _get_user_from_authorization_header(
    db: Session,
    authorization: str | None,
) -> User:
    token = _get_bearer_token(authorization)
    user = get_user_for_token(db, token)
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid or expired session.")
    return user


def _get_bearer_token(authorization: str | None) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required.")
    token = authorization.removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(status_code=401, detail="Authentication required.")
    return token
