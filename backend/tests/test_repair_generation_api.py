"""AI repair generation must not keep a database connection while the AI works.

The tests use a real SQLite file and a pool with only ONE connection. If the
route keeps that connection during the AI call, nobody else can use the
database until the AI answers. Only the AI call itself is replaced.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import QueuePool

import app.models.preferences  # noqa: F401 - register tables for create_all
import app.models.repair_suggestion  # noqa: F401 - register tables for create_all
from app.db import get_db_session
from app.main import app
from app.models.auth import User
from app.models.base import Base
from app.models.preferences import AppPreferences
from app.models.repair_suggestion import RepairSuggestion
from app.models.scan import ScanIssueRecord, ScanRun
from app.repositories.repair_suggestion_repository import (
    RepairSuggestionDraft,
    build_repair_suggestion_groups,
)
from app.services import rate_limit
from app.services.repair_suggestion_service import (
    RepairSuggestionGenerationError,
    _build_prompt,
)
from app.utils.encryption import encrypt_api_key

AI_FUNCTION = "app.api.repairs.generate_grouped_repair_suggestion"
DRAFT = RepairSuggestionDraft(
    explanation="The image has no text alternative.",
    impact="Screen reader users miss the image.",
    recommended_fix="Add an alt attribute.",
)


@pytest.fixture
def database(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite+pysqlite:///{tmp_path / 'repairs.db'}",
        connect_args={"check_same_thread": False},
        poolclass=QueuePool,
        pool_size=1,
        max_overflow=0,
        pool_timeout=1,
    )
    Base.metadata.create_all(engine)
    new_session = sessionmaker(
        bind=engine, autoflush=False, expire_on_commit=False, class_=Session
    )

    # One session per request, closed at the end, like the real get_db_session.
    def session_per_request():
        session = new_session()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db_session] = session_per_request
    # The login token is the user id, so a test can act as different users.
    monkeypatch.setattr(
        "app.api.dependencies.get_user_for_token",
        lambda db, token: db.scalar(select(User).where(User.email == token)),
    )
    rate_limit.reset_rate_limits()
    yield SimpleNamespace(engine=engine, new_session=new_session)
    rate_limit.reset_rate_limits()
    app.dependency_overrides.clear()
    engine.dispose()


@pytest.fixture
def client(database):
    with TestClient(app) as test_client:
        yield test_client


def _create_scan(database, email: str) -> SimpleNamespace:
    """Create a user with an AI key and a finished scan with one issue group."""
    with database.new_session() as session:
        user = User(name="Repair User", email=email, password_hash="hashed")
        session.add(user)
        session.flush()
        session.add(
            AppPreferences(user_id=user.id, encrypted_api_key=encrypt_api_key("test-key"))
        )
        scan_run = ScanRun(
            user_id=user.id,
            requested_url="https://example.com",
            status="completed",
            mode="single",
            started_at=datetime(2026, 1, 1, tzinfo=UTC),
        )
        scan_run.issues = [
            ScanIssueRecord(
                position=0,
                rule_id="image-alt",
                severity="high",
                element="<img src='logo.png'>",
                message="Image is missing an alt attribute.",
                recommendation="Add meaningful alt text.",
                page_url="https://example.com",
                wcag_criteria=["1.1.1"],
            )
        ]
        session.add(scan_run)
        session.commit()
        group_key = build_repair_suggestion_groups(scan_run)[0].group_key
        return SimpleNamespace(
            scan_id=scan_run.id,
            url=f"/scans/{scan_run.id}/repair-suggestion-groups/{group_key}/generate",
            headers={"Authorization": f"Bearer {email}"},
        )


def _saved_suggestions(database) -> list[RepairSuggestion]:
    with database.new_session() as session:
        return list(session.scalars(select(RepairSuggestion)).all())


def _generate(client, scan, *, force: bool = False):
    return client.post(scan.url, json={"force": force}, headers=scan.headers)


def test_no_database_connection_is_held_during_the_ai_call(database, client, monkeypatch):
    scan = _create_scan(database, "owner@example.com")
    seen = {}

    def fake_ai(**_kwargs):
        seen["checked_out"] = database.engine.pool.checkedout()
        # Another user's request. With one pool slot it needs a free connection.
        with database.engine.connect() as connection:
            seen["other_query"] = connection.execute(text("SELECT 1")).scalar()
        return DRAFT

    monkeypatch.setattr(AI_FUNCTION, fake_ai)

    response = _generate(client, scan)

    assert seen == {"checked_out": 0, "other_query": 1}
    assert response.status_code == 200
    assert [item.explanation for item in _saved_suggestions(database)] == [
        DRAFT.explanation
    ]


def test_group_data_for_the_prompt_is_readable_during_the_ai_call(
    database, client, monkeypatch
):
    scan = _create_scan(database, "owner@example.com")
    prompts = []

    def fake_ai(*, group, **_kwargs):
        prompts.append(_build_prompt(group))
        return DRAFT

    monkeypatch.setattr(AI_FUNCTION, fake_ai)

    assert _generate(client, scan).status_code == 200
    assert "<img src='logo.png'>" in prompts[0]


def test_scan_deleted_during_the_ai_call_returns_404(database, client, monkeypatch):
    scan = _create_scan(database, "owner@example.com")

    def fake_ai(**_kwargs):
        with database.new_session() as session:
            session.execute(delete(ScanRun).where(ScanRun.id == scan.scan_id))
            session.commit()
        return DRAFT

    monkeypatch.setattr(AI_FUNCTION, fake_ai)

    response = _generate(client, scan)

    assert response.status_code == 404
    assert response.json() == {"detail": "Scan not found"}
    assert _saved_suggestions(database) == []


def test_repair_limit_counts_only_real_ai_calls_per_user(database, client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_REPAIR_PER_MINUTE", "1")
    monkeypatch.setattr(AI_FUNCTION, lambda **_kwargs: DRAFT)
    first = _create_scan(database, "first@example.com")
    second = _create_scan(database, "second@example.com")

    assert _generate(client, first).status_code == 200
    limited = _generate(client, first, force=True)

    assert limited.status_code == 429
    assert int(limited.headers["Retry-After"]) >= 1
    assert limited.json()["detail"] == (
        "Too many AI repair requests. Please retry in "
        f"{limited.headers['Retry-After']} seconds."
    )
    # The saved answer needs no AI call, and another user has their own limit.
    assert _generate(client, first).status_code == 200
    assert _generate(client, second).status_code == 200


def test_missing_api_key_does_not_use_the_repair_limit(database, client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_REPAIR_PER_MINUTE", "1")
    monkeypatch.setattr(AI_FUNCTION, lambda **_kwargs: DRAFT)
    scan = _create_scan(database, "owner@example.com")

    def set_api_key(value):
        with database.new_session() as session:
            session.scalar(select(AppPreferences)).encrypted_api_key = value
            session.commit()

    set_api_key(None)
    assert _generate(client, scan).status_code == 400

    set_api_key(encrypt_api_key("test-key"))
    assert _generate(client, scan).status_code == 200


def test_ai_failure_still_returns_502(database, client, monkeypatch):
    scan = _create_scan(database, "owner@example.com")

    def fake_ai(**_kwargs):
        raise RepairSuggestionGenerationError("Could not reach the AI provider.")

    monkeypatch.setattr(AI_FUNCTION, fake_ai)

    response = _generate(client, scan)

    assert response.status_code == 502
    assert response.json() == {"detail": "Could not reach the AI provider."}
    assert _saved_suggestions(database) == []
