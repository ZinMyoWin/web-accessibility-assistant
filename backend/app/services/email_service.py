"""Send the account emails: "confirm your address" and "reset your password".

``EMAIL_DELIVERY`` chooses what happens with an email:

* ``brevo``: a real email is sent through the Brevo web API.
* ``log``: for your own computer. The email is printed, nothing is sent.
* ``off`` (default): nothing is sent or printed, and sign-up is not available.

``off`` is the default on purpose. If a setting is forgotten on a real server,
you see a clear error. The email check is never skipped without you knowing.
"""

from __future__ import annotations

import html
import logging
import os

import httpx

from app.utils.url_utils import is_hosted_environment

logger = logging.getLogger(__name__)

BREVO_API_URL = "https://api.brevo.com/v3/smtp/email"
MAX_EMAILS_PER_HOUR = 5


class EmailNotSentError(Exception):
    """The email was not sent. The reason is in the server log."""


def _setting(name: str) -> str:
    return os.getenv(name, "").strip()


def _delivery_mode() -> str:
    return _setting("EMAIL_DELIVERY").lower() or "off"


def _website_url() -> str:
    return (_setting("FRONTEND_BASE_URL") or _setting("FRONTEND_URL")).rstrip("/")


def _settings_problem() -> str | None:
    """Say in one sentence why no email can be sent, or return None."""
    mode = _delivery_mode()
    if mode == "log":
        if is_hosted_environment():
            return "EMAIL_DELIVERY=log is only for your own computer. Use EMAIL_DELIVERY=brevo here."
        return None
    if mode == "brevo":
        missing = [name for name in ("BREVO_API_KEY", "EMAIL_FROM_ADDRESS") if not _setting(name)]
        if not _website_url():
            missing.append("FRONTEND_BASE_URL")
        return f"EMAIL_DELIVERY=brevo also needs: {', '.join(missing)}." if missing else None
    if mode == "off":
        return "EMAIL_DELIVERY is not set, so no email can be sent."
    return "EMAIL_DELIVERY must be brevo, log or off."


def can_send_email() -> bool:
    return _settings_problem() is None


def warn_about_email_settings() -> None:
    """Say it on start-up, before a user is the first to notice."""
    problem = _settings_problem()
    if problem:
        logger.warning(
            "%s Sign-up, email confirmation and password reset do not work. "
            "See docs/guides/account-emails.md.",
            problem,
        )


def send_confirmation_email(to: str, raw_token: str) -> None:
    _send_link(
        to,
        path=f"/verify-email?token={raw_token}",
        subject="Confirm your email for AccessAudit",
        intro="Someone created an AccessAudit account with this email address. "
        "To confirm that it was you, open this link and enter your password:",
        outro="The link works for 24 hours. If this was not you, ignore this email. "
        "The account cannot be used without this step.",
    )


def send_password_reset_email(to: str, raw_token: str) -> None:
    _send_link(
        to,
        path=f"/reset-password?token={raw_token}",
        subject="Reset your AccessAudit password",
        intro="Someone asked to reset the password of your AccessAudit account. "
        "To choose a new password, open this link:",
        outro="The link works for 1 hour. If this was not you, ignore this email. "
        "Your password stays the same.",
    )


def _send_link(to: str, *, path: str, subject: str, intro: str, outro: str) -> None:
    problem = _settings_problem()
    if problem:
        logger.error("Email not sent. %s", problem)
        raise EmailNotSentError(problem)

    link = f"{_website_url() or 'http://localhost:3000'}{path}"
    text = f"{intro}\n\n{link}\n\n{outro}\n"
    if _delivery_mode() == "log":
        print(f"\n[email] Not sent, only printed.\nTo: {to}\nSubject: {subject}\n\n{text}", flush=True)
        return

    safe_link = html.escape(link)
    _send_with_brevo({
        "sender": {
            "name": _setting("EMAIL_FROM_NAME") or "AccessAudit",
            "email": _setting("EMAIL_FROM_ADDRESS"),
        },
        "to": [{"email": to}],
        "subject": subject,
        "textContent": text,
        "htmlContent": (
            f'<html lang="en"><body><p>{html.escape(intro)}</p>'
            f'<p><a href="{safe_link}">{safe_link}</a></p>'
            f"<p>{html.escape(outro)}</p></body></html>"
        ),
    })


def _send_with_brevo(message: dict) -> None:
    try:
        response = httpx.post(
            BREVO_API_URL,
            headers={"api-key": _setting("BREVO_API_KEY"), "accept": "application/json"},
            json=message,
            timeout=10,
        )
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        # Brevo explains the reason here, for example a wrong key.
        logger.error("Brevo refused an email (%s): %s", exc.response.status_code, exc.response.text[:300])
        raise EmailNotSentError("Brevo refused the email.") from exc
    except httpx.HTTPError as exc:
        logger.error("Brevo could not be reached: %s", type(exc).__name__)
        raise EmailNotSentError("Brevo could not be reached.") from exc
