"""Tests for the security problems found in docs/audits/2026-12-30-full-project-audit.md."""

from __future__ import annotations

from datetime import UTC, datetime
import importlib

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import get_db_session
from app.main import app
from app.models.auth import EmailVerificationToken, PasswordResetToken, User, UserSession
from app.models.scan import ScanIssueRecord, ScanRun
from app.repositories import auth_repository
from app.services import auth_service, rate_limit
from app.utils import encryption

PROXY_SECRET = "shared-secret-between-website-and-api"


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    for model in (User, UserSession, PasswordResetToken, EmailVerificationToken):
        model.__table__.create(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


@pytest.fixture
def client(db):
    app.dependency_overrides[get_db_session] = lambda: db
    rate_limit.reset_rate_limits()
    yield TestClient(app)
    app.dependency_overrides.clear()
    rate_limit.reset_rate_limits()


def _create_user(db) -> User:
    return auth_repository.create_user(
        db,
        name="Test User",
        email="user@example.com",
        password_hash=auth_service.hash_password("password123"),
        email_verified_at=datetime.now(UTC),
    )


def _login(client) -> dict[str, str]:
    response = client.post(
        "/auth/login", json={"email": "user@example.com", "password": "password123"}
    )
    return {"Authorization": f"Bearer {response.json()['token']}"}


def test_password_reset_ends_every_open_session(client, db):
    user = _create_user(db)
    attacker, owner = _login(client), _login(client)
    raw_token, token_hash, expires_at = auth_service.generate_reset_token()
    auth_repository.create_password_reset_token(
        db, user=user, token_hash=token_hash, expires_at=expires_at
    )
    assert client.get("/auth/me", headers=attacker).status_code == 200

    response = client.post(
        "/auth/reset-password", json={"token": raw_token, "password": "a-new-password"}
    )

    assert response.status_code == 200
    assert client.get("/auth/me", headers=attacker).status_code == 401
    assert client.get("/auth/me", headers=owner).status_code == 401


def test_password_reset_attempts_are_limited(client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_AUTH_PER_MINUTE", "2")
    payload = {"token": "guess-guess-guess", "password": "a-new-password"}

    statuses = [client.post("/auth/reset-password", json=payload).status_code for _ in range(3)]

    assert statuses == [400, 400, 429]


def test_login_checks_a_password_even_for_an_unknown_email(client, monkeypatch):
    checked: list[str] = []

    def record(_password, password_hash):
        checked.append(password_hash)
        return False

    monkeypatch.setattr("app.api.auth.verify_password", record)

    response = client.post(
        "/auth/login", json={"email": "nobody@example.com", "password": "password123"}
    )

    assert response.status_code == 401
    assert len(checked) == 1 and checked[0].startswith("pbkdf2_sha256$")


def _login_status(client, **headers) -> int:
    return client.post(
        "/auth/login",
        json={"email": "nobody@example.com", "password": "password123"},
        headers=headers,
    ).status_code


def test_login_limit_is_per_visitor_behind_the_website_server(client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_AUTH_PER_MINUTE", "1")
    monkeypatch.setenv("OAUTH_PROXY_SECRET", PROXY_SECRET)
    trusted = {"X-OAuth-Proxy-Secret": PROXY_SECRET}

    assert _login_status(client, **trusted, **{"X-Client-IP": "203.0.113.1"}) == 401
    assert _login_status(client, **trusted, **{"X-Client-IP": "203.0.113.1"}) == 429
    assert _login_status(client, **trusted, **{"X-Client-IP": "203.0.113.2"}) == 401


@pytest.mark.parametrize("secret", [None, "wrong", "sécrèt"])
def test_visitor_address_is_ignored_without_the_shared_secret(client, monkeypatch, secret):
    monkeypatch.setenv("RATE_LIMIT_AUTH_PER_MINUTE", "1")
    monkeypatch.setenv("OAUTH_PROXY_SECRET", PROXY_SECRET)
    headers = {} if secret is None else {"X-OAuth-Proxy-Secret": secret.encode("utf-8")}

    assert _login_status(client, **headers, **{"X-Client-IP": "203.0.113.1"}) == 401
    # A new made-up address must not give a new set of attempts.
    assert _login_status(client, **headers, **{"X-Client-IP": "203.0.113.2"}) == 429


@pytest.fixture
def reload_encryption(monkeypatch):
    def reload(key: str | None):
        if key is None:
            monkeypatch.delenv("ENCRYPTION_KEY", raising=False)
        else:
            monkeypatch.setenv("ENCRYPTION_KEY", key)
        return importlib.reload(encryption)

    yield reload
    monkeypatch.undo()
    importlib.reload(encryption)


@pytest.mark.parametrize("key", [None, "", "not-a-valid-key"])
def test_missing_or_invalid_encryption_key_is_reported(reload_encryption, caplog, key):
    module = reload_encryption(key)

    assert "ENCRYPTION_KEY" in caplog.text
    assert module.decrypt_api_key(module.encrypt_api_key("sk-test")) == "sk-test"


def test_keys_saved_before_a_real_encryption_key_was_set_still_work(reload_encryption, caplog):
    old_value = reload_encryption(None).encrypt_api_key("sk-old")
    caplog.clear()

    real_key = Fernet.generate_key().decode()
    module = reload_encryption(real_key)

    assert caplog.text == ""
    assert module.decrypt_api_key(old_value) == "sk-old"
    # New values can only be read with the real key.
    new_value = module.encrypt_api_key("sk-new")
    assert Fernet(real_key).decrypt(new_value.encode()) == b"sk-new"


def test_models_describe_the_indexes_of_the_real_database():
    names = {index.name for model in (ScanRun, ScanIssueRecord) for index in model.__table__.indexes}

    assert names == {
        "ix_scan_runs_user_id",
        "ix_scan_runs_started_at",
        "ix_scan_runs_user_id_started_at",
        "ix_scan_runs_status_started_at",
        "ix_scan_runs_status_heartbeat_at",
        "ix_scan_issues_scan_run_id",
        "ix_scan_issues_scan_run_id_position",
    }


@pytest.mark.parametrize(("secret", "expected"), [(None, True), ("a-real-secret", False)])
def test_missing_login_secret_is_reported_on_start(monkeypatch, caplog, secret, expected):
    if secret is None:
        monkeypatch.delenv("AUTH_JWT_SECRET", raising=False)
    else:
        monkeypatch.setenv("AUTH_JWT_SECRET", secret)

    auth_service.warn_about_missing_jwt_secret()

    assert ("AUTH_JWT_SECRET" in caplog.text) is expected
