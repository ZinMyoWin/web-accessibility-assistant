"""Tests for reset links, email confirmation and the Google rule.

No test sends a real email. The fake below stands in for Brevo and keeps every
request, so a test can open the "inbox" and read the link.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import re

from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import auth as auth_api
from app.db import get_db_session
from app.main import app
from app.models.auth import EmailVerificationToken, PasswordResetToken, User, UserSession
from app.models.mcp import McpAccountLink
from app.models.preferences import AppPreferences
from app.repositories import auth_repository
from app.services import auth_service, email_service, rate_limit

EMAIL = "anna@example.com"
PASSWORD = "password123"
WEBSITE = "https://audit.example.com"
PROXY_SECRET = "shared-secret-between-website-and-api"


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    for model in (
        User, UserSession, PasswordResetToken, EmailVerificationToken, McpAccountLink, AppPreferences,
    ):
        model.__table__.create(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


@pytest.fixture
def client(db, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_AUTH_PER_MINUTE", "1000")
    monkeypatch.setenv("OAUTH_PROXY_SECRET", PROXY_SECRET)
    # Checking a password is slow on purpose. Tests do not need that.
    monkeypatch.setattr(auth_service, "PASSWORD_ITERATIONS", 1000)
    app.dependency_overrides[get_db_session] = lambda: db
    rate_limit.reset_rate_limits()
    yield TestClient(app)
    app.dependency_overrides.clear()
    rate_limit.reset_rate_limits()


class FakeBrevo:
    def __init__(self) -> None:
        self.requests: list[dict] = []
        self.status = 201

    def post(self, url, **kwargs):
        self.requests.append({"url": url, **kwargs})
        body = {"messageId": "1"} if self.status == 201 else {"code": "unauthorized", "message": "Key not found"}
        return httpx.Response(self.status, json=body, request=httpx.Request("POST", url))

    @property
    def inbox(self) -> list[dict]:
        return [request["json"] for request in self.requests]

    def newest_token(self) -> str:
        return re.search(r"token=([\w-]+)", self.inbox[-1]["textContent"]).group(1)


@pytest.fixture
def brevo(monkeypatch):
    fake = FakeBrevo()
    monkeypatch.setattr(email_service.httpx, "post", fake.post)
    monkeypatch.setenv("EMAIL_DELIVERY", "brevo")
    monkeypatch.setenv("BREVO_API_KEY", "test-key")
    monkeypatch.setenv("EMAIL_FROM_ADDRESS", "sender@example.com")
    monkeypatch.setenv("FRONTEND_BASE_URL", WEBSITE + "/")
    return fake


def _sign_up(client, email=EMAIL):
    return client.post("/auth/signup", json={"name": "Bob <b>", "email": email, "password": PASSWORD})


def _log_in(client, password=PASSWORD):
    return client.post("/auth/login", json={"email": EMAIL, "password": password})


def _confirm(client, token, password=PASSWORD):
    return client.post("/auth/verify-email", json={"token": token, "password": password})


def _google(client):
    return client.post(
        "/auth/google",
        json={"email": EMAIL, "name": "Anna", "google_sub": "1"},
        headers={"X-OAuth-Proxy-Secret": PROXY_SECRET},
    )


def _me(client, token):
    return client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code


def _old_account(db) -> tuple[User, str]:
    """An unconfirmed account from before this feature, with everything an
    earlier user could have left behind to get back in."""
    user = auth_repository.create_user(
        db, name="Bob", email=EMAIL, password_hash=auth_service.hash_password(PASSWORD)
    )
    token, jti, expires_at = auth_service.create_session_token(user.id)
    auth_repository.create_user_session(db, user=user, token_jti=jti, expires_at=expires_at)
    db.add(McpAccountLink(identity_key="k", oauth_issuer="i", oauth_subject="s", user_id=user.id))
    db.add(AppPreferences(user_id=user.id, encrypted_api_key="bobs-key", email_address="bob@example.com"))
    db.commit()
    return user, token


def _assert_nothing_left_of_the_earlier_user(client, db, old_token) -> None:
    assert _me(client, old_token) == 401
    assert _log_in(client).status_code == 401
    assert db.scalar(select(McpAccountLink)) is None
    preferences = db.scalar(select(AppPreferences))
    assert (preferences.encrypted_api_key, preferences.email_address) == (None, None)


# --- Sign-up and confirmation ---------------------------------------------------


def test_sign_up_emails_a_link_and_does_not_log_in(client, brevo):
    response = _sign_up(client)

    assert response.status_code == 200
    assert set(response.json()) == {"message"}
    [request] = brevo.requests
    assert request["url"] == "https://api.brevo.com/v3/smtp/email"
    assert request["headers"]["api-key"] == "test-key"
    email = request["json"]
    assert email["to"] == [{"email": EMAIL}]
    assert email["sender"] == {"name": "AccessAudit", "email": "sender@example.com"}
    assert f"{WEBSITE}/verify-email?token=" in email["textContent"]
    assert f"{WEBSITE}/verify-email?token=" in email["htmlContent"]
    # A stranger can choose the name, so it must not appear in Anna's inbox.
    assert "Bob" not in email["textContent"] + email["htmlContent"]


def test_link_and_password_together_confirm_and_log_in(client, brevo, db):
    _sign_up(client)

    response = _confirm(client, brevo.newest_token())

    assert response.status_code == 200
    assert _me(client, response.json()["token"]) == 200
    assert _log_in(client).status_code == 200
    assert db.scalar(select(EmailVerificationToken)) is None


def test_opening_the_link_without_the_password_confirms_nothing(client, brevo, db):
    """Bob signed up with Anna's address. Anna's click must not help Bob."""
    _sign_up(client)
    token = brevo.newest_token()

    assert _confirm(client, token, password="annas-guess").status_code == 401
    assert db.scalar(select(User)).email_verified_at is None
    # A typing mistake does not use the link up.
    assert _confirm(client, token).status_code == 200


def test_a_link_works_once_and_not_forever(client, brevo, db):
    _sign_up(client)
    token = brevo.newest_token()
    db.execute(update(EmailVerificationToken).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    db.commit()
    assert _confirm(client, token).status_code == 400

    _log_in(client)
    token = brevo.newest_token()
    assert _confirm(client, token).status_code == 200
    assert _confirm(client, token).status_code == 400
    assert _confirm(client, "never-existed-token").status_code == 400


def test_confirmation_attempts_are_limited(client, brevo, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_AUTH_PER_MINUTE", "2")
    assert [_confirm(client, "guess-guess-guess").status_code for _ in range(3)] == [400, 400, 429]


# --- Login of unconfirmed accounts ----------------------------------------------


def test_old_account_must_confirm_at_the_next_login(client, brevo, db):
    _old_account(db)

    response = _log_in(client)

    assert response.status_code == 403
    assert "token" not in response.json()
    assert _confirm(client, brevo.newest_token()).status_code == 200
    # The same person, so nothing is taken away.
    assert db.scalar(select(McpAccountLink)) is not None
    assert db.scalar(select(AppPreferences)).encrypted_api_key == "bobs-key"


def test_a_wrong_password_does_not_show_or_send_anything(client, brevo, db):
    _old_account(db)

    assert _log_in(client, password="wrong").status_code == 401
    assert brevo.requests == []


def test_one_address_gets_at_most_five_links_an_hour(client, brevo):
    _sign_up(client)
    first_token = brevo.newest_token()

    assert {_log_in(client).status_code for _ in range(8)} == {403}
    assert len(brevo.requests) == email_service.MAX_EMAILS_PER_HOUR == 5
    # An earlier email that arrives late still works.
    assert _confirm(client, first_token).status_code == 200


# --- Forgotten password ----------------------------------------------------------


def _forgot(client, email=EMAIL):
    return client.post("/auth/forgot-password", json={"email": email})


def _reset(client, token):
    return client.post("/auth/reset-password", json={"token": token, "password": "a-new-password"})


def test_reset_link_is_emailed_and_works(client, brevo, db):
    _sign_up(client)
    _confirm(client, brevo.newest_token())

    known, unknown = _forgot(client), _forgot(client, "ghost@example.com")

    assert (known.status_code, known.json()) == (unknown.status_code, unknown.json())
    assert len(brevo.requests) == 2
    assert f"{WEBSITE}/reset-password?token=" in brevo.inbox[-1]["textContent"]
    assert _reset(client, brevo.newest_token()).status_code == 200
    assert _log_in(client, "a-new-password").status_code == 200


def test_reset_keeps_the_links_of_a_confirmed_account(client, brevo, db):
    _old_account(db)
    _log_in(client)
    _confirm(client, brevo.newest_token())
    _forgot(client)

    assert _reset(client, brevo.newest_token()).status_code == 200
    assert db.scalar(select(McpAccountLink)) is not None
    assert db.scalar(select(AppPreferences)).encrypted_api_key == "bobs-key"


def test_reset_gives_an_unconfirmed_account_to_the_owner_of_the_inbox(client, brevo, db):
    _, bobs_token = _old_account(db)
    _forgot(client)

    assert _reset(client, brevo.newest_token()).status_code == 200

    _assert_nothing_left_of_the_earlier_user(client, db, bobs_token)
    assert _log_in(client, "a-new-password").status_code == 200


def test_reset_emails_are_limited_and_the_newest_link_keeps_working(client, brevo, db):
    _old_account(db)

    assert {_forgot(client).status_code for _ in range(8)} == {200}
    assert len(brevo.requests) == 5
    assert _reset(client, brevo.newest_token()).status_code == 200


def test_a_failed_reset_email_looks_the_same_from_outside(client, brevo, db, caplog):
    _old_account(db)
    brevo.status = 401

    known, unknown = _forgot(client), _forgot(client, "ghost@example.com")

    assert (known.status_code, known.json()) == (unknown.status_code, unknown.json())
    assert "Key not found" in caplog.text
    assert "token=" not in caplog.text and "test-key" not in caplog.text


def test_failed_reset_emails_do_not_count_and_do_not_end_a_working_link(client, brevo, db):
    _old_account(db)
    _forgot(client)
    first_token = brevo.newest_token()
    brevo.status = 500
    for _ in range(6):
        _forgot(client)

    brevo.status = 201
    emails_before = len(brevo.requests)
    _forgot(client)

    assert len(brevo.requests) == emails_before + 1
    second_token = brevo.newest_token()
    # The second email arrived, so only now is the first link over.
    assert _reset(client, first_token).status_code == 400
    assert _reset(client, second_token).status_code == 200


def test_the_older_link_works_while_newer_emails_fail(client, brevo, db):
    _old_account(db)
    _forgot(client)
    token_that_arrived = brevo.newest_token()
    brevo.status = 500
    _forgot(client)
    token_that_failed = brevo.newest_token()

    assert _reset(client, token_that_failed).status_code == 400
    assert _reset(client, token_that_arrived).status_code == 200


def test_reset_requests_that_arrive_during_sending_count_for_the_limit(client, brevo, db, monkeypatch):
    """Sending can take seconds. Each email here triggers the next request."""
    _old_account(db)

    def send_and_ask_again(url, **kwargs):
        response = brevo.post(url, **kwargs)
        if len(brevo.requests) < 8:
            _forgot(client)
        return response

    monkeypatch.setattr(email_service.httpx, "post", send_and_ask_again)
    _forgot(client)

    assert len(brevo.requests) == email_service.MAX_EMAILS_PER_HOUR
    assert _reset(client, brevo.newest_token()).status_code == 200


def test_using_a_link_ends_one_that_is_still_being_sent(client, brevo, db, monkeypatch):
    _old_account(db)
    _forgot(client)
    first_token = brevo.newest_token()

    def reset_during_sending(url, **kwargs):
        assert _reset(client, first_token).status_code == 200
        return brevo.post(url, **kwargs)

    monkeypatch.setattr(email_service.httpx, "post", reset_during_sending)
    _forgot(client)

    assert _reset(client, brevo.newest_token()).status_code == 400


# --- Limit per visitor -----------------------------------------------------------


@pytest.mark.parametrize("path, form", [
    ("signup", {"name": "Anna", "email": EMAIL, "password": PASSWORD}),
    ("forgot-password", {"email": EMAIL}),
    ("reset-password", {"token": "guess-guess-guess", "password": PASSWORD}),
])
def test_one_visitor_does_not_use_up_the_limit_of_another(client, brevo, monkeypatch, path, form):
    monkeypatch.setenv("RATE_LIMIT_AUTH_PER_MINUTE", "1")

    def send(visitor):
        headers = {"X-OAuth-Proxy-Secret": PROXY_SECRET, "X-Client-IP": visitor}
        return client.post(f"/auth/{path}", json=form, headers=headers).status_code

    assert send("203.0.113.1") != 429
    assert send("203.0.113.1") == 429
    assert send("203.0.113.2") != 429


# --- Google ----------------------------------------------------------------------


def test_google_locks_out_the_person_who_made_the_unconfirmed_account(client, brevo, db):
    user, bobs_token = _old_account(db)
    _log_in(client)
    _forgot(client)
    bobs_links = [re.search(r"token=([\w-]+)", mail["textContent"]).group(1) for mail in brevo.inbox]

    response = _google(client)

    assert response.status_code == 200
    # The same account, so its scans stay.
    assert response.json()["user"]["id"] == str(user.id)
    assert response.json()["user"]["name"] == "Anna"
    assert _me(client, response.json()["token"]) == 200
    _assert_nothing_left_of_the_earlier_user(client, db, bobs_token)
    assert _confirm(client, bobs_links[0]).status_code == 400
    assert _reset(client, bobs_links[1]).status_code == 400


def test_google_keeps_everything_of_a_confirmed_account(client, brevo, db):
    _old_account(db)
    _log_in(client)
    _confirm(client, brevo.newest_token())

    assert _google(client).status_code == 200
    assert _log_in(client).status_code == 200
    assert db.scalar(select(McpAccountLink)) is not None
    assert db.scalar(select(AppPreferences)).encrypted_api_key == "bobs-key"


def test_new_google_account_is_confirmed_without_an_email(client, brevo, db):
    first = _google(client)
    second = _google(client)

    assert first.json()["user"]["id"] == second.json()["user"]["id"]
    # The second sign-in must not end the first one.
    assert _me(client, first.json()["token"]) == 200
    assert brevo.requests == []


# --- Two requests at the same moment ---------------------------------------------


def _hide_the_account_once(monkeypatch, module) -> None:
    """Act like a second request that looked before the first one had saved."""
    real = auth_repository.get_user_by_email
    answers = iter([None])
    monkeypatch.setattr(
        module, "get_user_by_email", lambda db, email: next(answers, real(db, email))
    )


def test_a_double_sign_up_says_that_the_account_exists(client, brevo, db, monkeypatch):
    _sign_up(client)
    _hide_the_account_once(monkeypatch, auth_api)

    response = _sign_up(client)

    assert response.status_code == 409
    assert "already exists" in response.json()["detail"]
    assert len(brevo.inbox) == 1
    # The database session must still work after the refused save.
    assert len(db.scalars(select(User)).all()) == 1


def test_a_double_google_sign_in_uses_the_same_account(client, brevo, db, monkeypatch):
    first = _google(client)
    _hide_the_account_once(monkeypatch, auth_repository)

    second = _google(client)

    assert second.status_code == 200
    assert second.json()["user"]["id"] == first.json()["user"]["id"]


# --- Ways of sending -------------------------------------------------------------


def test_local_mode_prints_the_link_and_sends_nothing(client, brevo, monkeypatch, capsys):
    monkeypatch.setenv("EMAIL_DELIVERY", "log")
    monkeypatch.delenv("FRONTEND_BASE_URL")

    assert _sign_up(client).status_code == 200

    printed = capsys.readouterr().out
    token = re.search(r"http://localhost:3000/verify-email\?token=([\w-]+)", printed).group(1)
    assert brevo.requests == []
    assert _confirm(client, token).status_code == 200


@pytest.mark.parametrize("settings", [
    {"EMAIL_DELIVERY": ""},
    {"EMAIL_DELIVERY": "brvo"},
    {"BREVO_API_KEY": ""},
    {"EMAIL_FROM_ADDRESS": ""},
    # A real email must not contain a link to "localhost".
    {"FRONTEND_BASE_URL": ""},
    # On a hosting service, "log" would write working links into the server log.
    {"EMAIL_DELIVERY": "log", "RENDER": "true"},
])
def test_wrong_settings_stop_sign_up_and_are_reported(client, brevo, db, monkeypatch, caplog, capsys, settings):
    monkeypatch.delenv("FRONTEND_URL", raising=False)
    for name, value in settings.items():
        monkeypatch.setenv(name, value)

    email_service.warn_about_email_settings()

    assert "EMAIL_DELIVERY" in caplog.text or any(name in caplog.text for name in settings)
    assert _sign_up(client).status_code == 503
    assert db.scalar(select(User)) is None
    assert brevo.requests == []
    assert "token=" not in capsys.readouterr().out


def test_forgot_password_says_when_no_email_can_be_sent(client, brevo, db, monkeypatch):
    _old_account(db)
    monkeypatch.setenv("EMAIL_DELIVERY", "off")

    known, unknown = _forgot(client), _forgot(client, "ghost@example.com")

    assert known.status_code == 503
    assert "cannot send emails" in known.json()["detail"]
    # The same answer for every address, so it does not show who has an account.
    assert (known.status_code, known.json()) == (unknown.status_code, unknown.json())
    assert db.scalar(select(PasswordResetToken)) is None


def test_the_website_address_can_come_from_frontend_url(client, brevo, monkeypatch):
    monkeypatch.delenv("FRONTEND_BASE_URL")
    monkeypatch.setenv("FRONTEND_URL", WEBSITE)

    _sign_up(client)

    assert f"{WEBSITE}/verify-email?token=" in brevo.inbox[0]["textContent"]


def test_sign_up_says_when_the_email_could_not_be_sent(client, brevo):
    brevo.status = 401
    assert _sign_up(client).status_code == 503

    # The account exists. Logging in later sends a new link.
    brevo.status = 201
    assert _log_in(client).status_code == 403
    assert _confirm(client, brevo.newest_token()).status_code == 200


def test_emails_that_failed_do_not_count_for_the_limit(client, brevo):
    brevo.status = 500
    _sign_up(client)
    assert {_log_in(client).status_code for _ in range(6)} == {503}

    brevo.status = 201
    assert _log_in(client).status_code == 403
    assert _confirm(client, brevo.newest_token()).status_code == 200


def test_brevo_that_cannot_be_reached_is_handled(client, brevo, monkeypatch):
    def fail(*_args, **_kwargs):
        raise httpx.ConnectTimeout("slow")

    monkeypatch.setattr(email_service.httpx, "post", fail)
    assert _sign_up(client).status_code == 503
