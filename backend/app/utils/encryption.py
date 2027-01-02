"""Encrypt the AI provider keys that users save in Preferences."""

from __future__ import annotations

import base64
import logging
import os

from cryptography.fernet import Fernet, MultiFernet

logger = logging.getLogger(__name__)

# This key is public, because it is in the source code. It only keeps local
# development working without any setup.
_DEVELOPMENT_KEY = base64.urlsafe_b64encode(b"0123456789abcdef0123456789abcdef")


def _create_cipher() -> MultiFernet:
    """Use ``ENCRYPTION_KEY`` for new values and still read older ones.

    ``MultiFernet`` encrypts with the first key and tries every key to decrypt.
    Values saved before ``ENCRYPTION_KEY`` was set therefore stay readable.
    """
    development_cipher = Fernet(_DEVELOPMENT_KEY)
    configured_key = os.getenv("ENCRYPTION_KEY", "").strip()
    if not configured_key:
        logger.warning(
            "ENCRYPTION_KEY is not set. Saved AI provider keys are encrypted with a "
            "public development key. Set ENCRYPTION_KEY on every real server."
        )
        return MultiFernet([development_cipher])
    try:
        return MultiFernet([Fernet(configured_key.encode("utf-8")), development_cipher])
    except ValueError:
        logger.error(
            "ENCRYPTION_KEY is not a valid Fernet key, so the public development key is "
            "used. Create one with: python -c \"from cryptography.fernet import Fernet; "
            "print(Fernet.generate_key().decode())\""
        )
        return MultiFernet([development_cipher])


_cipher = _create_cipher()


def encrypt_api_key(api_key: str | None) -> str | None:
    if not api_key:
        return None
    return _cipher.encrypt(api_key.encode("utf-8")).decode("utf-8")


def decrypt_api_key(encrypted_key: str | None) -> str | None:
    if not encrypted_key:
        return None
    try:
        return _cipher.decrypt(encrypted_key.encode("utf-8")).decode("utf-8")
    except Exception:
        return None
