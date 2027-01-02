from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID


logger = logging.getLogger(__name__)

# Public, because it is in the source code. Only for local development.
_DEVELOPMENT_JWT_SECRET = "accessaudit-local-development-secret"

PASSWORD_ALGORITHM = "pbkdf2_sha256"
PASSWORD_ITERATIONS = 260_000
JWT_ALGORITHM = "HS256"
JWT_TTL_DAYS = 7
PASSWORD_RESET_TTL_HOURS = 1
EMAIL_VERIFICATION_TTL_HOURS = 24


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        PASSWORD_ITERATIONS,
    )
    return (
        f"{PASSWORD_ALGORITHM}${PASSWORD_ITERATIONS}$"
        f"{_b64encode(salt)}${_b64encode(digest)}"
    )


def unusable_password_hash() -> str:
    """Return a syntactically valid hash that no password can match.

    Used for accounts created through external identity providers (e.g. Google)
    that have no local password. ``verify_password`` will always reject it
    because the stored digest is random and unrelated to any input.
    """
    salt = os.urandom(16)
    digest = os.urandom(32)
    return (
        f"{PASSWORD_ALGORITHM}${PASSWORD_ITERATIONS}$"
        f"{_b64encode(salt)}${_b64encode(digest)}"
    )


def generate_reset_token() -> tuple[str, str, datetime]:
    """Create a single-use password-reset token.

    Returns the raw token (emailed to the user), its sha256 hash (persisted),
    and the expiry timestamp.
    """
    return _generate_link_token(PASSWORD_RESET_TTL_HOURS)


def generate_email_verification_token() -> tuple[str, str, datetime]:
    """Create a token for the "confirm your email" link, in the same form."""
    return _generate_link_token(EMAIL_VERIFICATION_TTL_HOURS)


def _generate_link_token(ttl_hours: int) -> tuple[str, str, datetime]:
    raw_token = secrets.token_urlsafe(32)
    expires_at = datetime.now(UTC) + timedelta(hours=ttl_hours)
    return raw_token, hash_session_token(raw_token), expires_at


def verify_password(password: str, password_hash: str) -> bool:
    try:
        algorithm, iterations, salt, expected_digest = password_hash.split("$", maxsplit=3)
        if algorithm != PASSWORD_ALGORITHM:
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            _b64decode(salt),
            int(iterations),
        )
        return hmac.compare_digest(_b64encode(digest), expected_digest)
    except Exception:
        return False


def create_session_token(user_id: UUID) -> tuple[str, str, datetime]:
    expires_at = datetime.now(UTC) + timedelta(days=JWT_TTL_DAYS)
    jti = secrets.token_urlsafe(24)
    payload = {
        "sub": str(user_id),
        "jti": jti,
        "exp": int(expires_at.timestamp()),
        "iat": int(datetime.now(UTC).timestamp()),
        "typ": "access",
    }
    token = _encode_jwt(payload)
    return token, jti, expires_at


def decode_session_token(token: str) -> dict[str, object] | None:
    try:
        header_segment, payload_segment, signature_segment = token.split(".")
        signed_value = f"{header_segment}.{payload_segment}"
        expected_signature = _sign(signed_value)
        if not hmac.compare_digest(expected_signature, signature_segment):
            return None
        payload = json.loads(_b64url_decode(payload_segment).decode("utf-8"))
        expires_at = int(payload.get("exp", 0))
        if expires_at <= int(datetime.now(UTC).timestamp()):
            return None
        if payload.get("typ") != "access":
            return None
        if not payload.get("sub") or not payload.get("jti"):
            return None
        return payload
    except Exception:
        return None


def hash_session_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _encode_jwt(payload: dict[str, object]) -> str:
    header = {"alg": JWT_ALGORITHM, "typ": "JWT"}
    header_segment = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_segment = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signed_value = f"{header_segment}.{payload_segment}"
    return f"{signed_value}.{_sign(signed_value)}"


def _sign(value: str) -> str:
    return _b64url_encode(
        hmac.new(
            _get_jwt_secret().encode("utf-8"),
            value.encode("utf-8"),
            hashlib.sha256,
        ).digest()
    )


def _get_jwt_secret() -> str:
    return os.getenv("AUTH_JWT_SECRET", _DEVELOPMENT_JWT_SECRET)


def warn_about_missing_jwt_secret() -> None:
    """Say it on start-up: without a secret, anybody can create a login token."""
    if _get_jwt_secret() == _DEVELOPMENT_JWT_SECRET:
        logger.warning(
            "AUTH_JWT_SECRET is not set, so login tokens are signed with a public "
            "development secret. Set AUTH_JWT_SECRET on every real server."
        )


def _b64encode(value: bytes) -> str:
    return base64.b64encode(value).decode("ascii")


def _b64decode(value: str) -> bytes:
    return base64.b64decode(value.encode("ascii"))


def _b64url_encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _b64url_decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode((value + padding).encode("ascii"))
