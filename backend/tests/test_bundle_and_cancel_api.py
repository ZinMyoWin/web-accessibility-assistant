import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import get_db_session
from app.main import app
from app.models.auth import User
from app.models.repair_suggestion import RepairSuggestion
from app.models.scan import ScanIssueRecord, ScanRun
from app.repositories.repair_suggestion_repository import (
    RepairSuggestionDraft,
    build_repair_suggestion_groups,
    save_repair_suggestion,
)
from app.repositories.scan_repository import claim_next_queued_scan, mark_scan_cancelled
from app.schemas.scan import ScanIssue
from app.services.scan_jobs import _build_queue_control
from app.services.scanning.types import CrawlQueueState

AUTH_HEADERS = {"Authorization": "Bearer test-token"}


def _build_session():
    # StaticPool + check_same_thread=False keeps one in-memory database shared
    # with the FastAPI threadpool that executes sync endpoints.
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    User.__table__.create(engine)
    ScanRun.__table__.create(engine)
    ScanIssueRecord.__table__.create(engine)
    RepairSuggestion.__table__.create(engine)
    return sessionmaker(bind=engine)()


def _create_user(session, email_prefix="bundle"):
    user = User(
        name="Bundle User",
        email=f"{email_prefix}-{uuid4()}@example.com",
        password_hash="hashed:password",
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def _create_scan(session, user, *, status="complete", completed=True, **overrides):
    values = {
        "id": uuid4(),
        "user_id": user.id,
        "requested_url": "https://example.com",
        "final_url": "https://example.com",
        "status": status,
        "mode": "multi",
        "page_limit": 5,
        "pages_scanned": 2,
        "pages_skipped": 0,
        "scanned_page_urls": ["https://example.com", "https://example.com/about"],
        "skipped_page_urls": [],
        "queued_page_urls": [],
        "excluded_page_urls": [],
        "started_at": datetime(2026, 1, 2, 2, 0, 0, tzinfo=UTC),
        "completed_at": datetime(2026, 1, 2, 2, 5, 0, tzinfo=UTC) if completed else None,
        "total_issues": 0,
        "high_count": 0,
        "medium_count": 0,
        "low_count": 0,
        "score": 90,
    }
    values.update(overrides)
    scan_run = ScanRun(**values)
    session.add(scan_run)
    session.commit()
    session.refresh(scan_run)
    return scan_run


def _add_issue(session, scan_run, position, *, rule_id="image-alt", message="Image is missing an alt attribute.", page_url="https://example.com"):
    issue = ScanIssueRecord(
        scan_run_id=scan_run.id,
        position=position,
        rule_id=rule_id,
        severity="high",
        element="<img>",
        message=message,
        recommendation="Add meaningful alt text.",
        page_url=page_url,
        wcag_criteria=["WCAG 1.1.1"],
        source="custom",
    )
    session.add(issue)
    session.commit()
    return issue


def _save_suggestion(session, scan_run):
    group = build_repair_suggestion_groups(scan_run)[0]
    return save_repair_suggestion(
        session,
        scan_run=scan_run,
        group=group,
        provider="openai",
        model="gpt-4o",
        draft=RepairSuggestionDraft(
            explanation="Images need text alternatives.",
            impact="Screen reader users miss the image purpose.",
            recommended_fix="Add descriptive alt text.",
            before_code="<img src='/hero.png'>",
            after_code="<img src='/hero.png' alt='Dashboard overview'>",
            confidence="high",
        ),
    )


@pytest.fixture()
def api(monkeypatch):
    session = _build_session()
    user = _create_user(session)
    monkeypatch.setattr("app.api.dependencies.get_user_for_token", lambda _db, _token: user)
    app.dependency_overrides[get_db_session] = lambda: session
    try:
        yield TestClient(app), session, user
    finally:
        app.dependency_overrides.clear()
        session.close()


def test_repair_suggestion_bundle_returns_markdown_envelope(api):
    client, session, user = api
    scan_run = _create_scan(session, user, total_issues=2, high_count=2, score=90)
    _add_issue(session, scan_run, 1)
    _add_issue(session, scan_run, 2, rule_id="document-title", message="Document title is missing.")
    _save_suggestion(session, scan_run)
    session.refresh(scan_run)

    response = client.get(
        f"/scans/{scan_run.id}/repair-suggestion-bundle",
        headers=AUTH_HEADERS,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["scan_id"] == str(scan_run.id)
    assert body["filename"] == f"accessaudit-repair-bundle-{str(scan_run.id)[:8]}.md"
    assert body["content_type"] == "text/markdown; charset=utf-8"
    assert body["group_count"] == 2
    assert body["generated_count"] == 1
    assert body["missing_count"] == 1
    assert body["generated_at"].endswith("+00:00")
    assert "## Generated suggestions" in body["content"]
    assert "## Not yet generated" in body["content"]
    assert "Document title is missing." in body["content"]
    assert "api_key" not in body["content"].lower()


def test_repair_suggestion_bundle_supports_json_format(api):
    client, session, user = api
    scan_run = _create_scan(session, user, total_issues=1, high_count=1, score=88)
    _add_issue(session, scan_run, 1)
    session.refresh(scan_run)

    response = client.get(
        f"/scans/{scan_run.id}/repair-suggestion-bundle",
        params={"format": "json"},
        headers=AUTH_HEADERS,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["filename"].endswith(".json")
    assert body["content_type"] == "application/json; charset=utf-8"
    payload = json.loads(body["content"])
    assert payload["scan"]["id"] == str(scan_run.id)
    assert payload["groups"][0]["suggestion"] is None
    assert body["generated_count"] == 0
    assert body["missing_count"] == 1


def test_repair_suggestion_bundle_rejects_unknown_format(api):
    client, session, user = api
    scan_run = _create_scan(session, user)

    response = client.get(
        f"/scans/{scan_run.id}/repair-suggestion-bundle",
        params={"format": "pdf"},
        headers=AUTH_HEADERS,
    )

    assert response.status_code == 400
    assert "Unsupported bundle format" in response.json()["detail"]


def test_repair_suggestion_bundle_returns_404_for_another_users_scan(api):
    client, session, _user = api
    other_user = _create_user(session, email_prefix="other")
    other_scan = _create_scan(session, other_user)

    response = client.get(
        f"/scans/{other_scan.id}/repair-suggestion-bundle",
        headers=AUTH_HEADERS,
    )

    assert response.status_code == 404


def test_repair_suggestion_bundle_requires_authentication(api):
    client, session, user = api
    scan_run = _create_scan(session, user)

    response = client.get(f"/scans/{scan_run.id}/repair-suggestion-bundle")

    assert response.status_code == 401


def test_cancel_queued_scan_marks_it_cancelled(api):
    client, session, user = api
    scan_run = _create_scan(session, user, status="queued", completed=False, score=None)

    response = client.post(f"/scans/{scan_run.id}/cancel", headers=AUTH_HEADERS)

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "cancelled"
    assert body["error_message"] == "Cancelled by user"
    assert body["completed_at"] is not None
    assert body["cancel_requested_at"] is not None
    session.refresh(scan_run)
    assert scan_run.status == "cancelled"
    assert scan_run.queued_page_urls == []


def test_cancel_running_scan_sets_cancel_flag_without_finishing(api):
    client, session, user = api
    scan_run = _create_scan(
        session,
        user,
        status="running",
        completed=False,
        score=None,
        worker_attempts=1,
        heartbeat_at=datetime.now(UTC),
        current_page_url="https://example.com/about",
    )

    response = client.post(f"/scans/{scan_run.id}/cancel", headers=AUTH_HEADERS)

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "running"
    assert body["cancel_requested_at"] is not None
    assert body["completed_at"] is None
    session.refresh(scan_run)
    assert scan_run.status == "running"
    assert scan_run.cancel_requested_at is not None


def test_status_poll_recovers_an_interrupted_worker_and_finishes_exhausted_retry(api, monkeypatch):
    client, session, user = api
    monkeypatch.setenv("SCAN_WORKER_STALE_AFTER_SECONDS", "30")
    stale = datetime.now(UTC) - timedelta(seconds=31)
    scan = _create_scan(
        session, user, status="running", completed=False, worker_attempts=1,
        max_worker_attempts=2, heartbeat_at=stale, current_page_url="https://example.com/about",
        total_issues=1, high_count=1, mode="single",
    )
    _add_issue(session, scan, 1)
    scan_url = f"/scans/{scan.id}"

    waiting = client.get(scan_url, headers=AUTH_HEADERS, params={"include_issues": "false"})
    assert waiting.status_code == 200
    assert waiting.json()["status"] == "queued"
    assert waiting.json()["worker_attempts"] == 1
    assert waiting.json()["current_page_url"] is None
    assert waiting.json()["summary"]["total_issues"] == 1
    assert waiting.json()["issues"] == []

    retry = claim_next_queued_scan(session, worker_id="fixture-worker")
    assert retry is not None
    active = client.get(scan_url, headers=AUTH_HEADERS).json()
    assert active["status"] == "running"
    assert active["worker_attempts"] == 2
    assert len(active["issues"]) == 1

    retry.heartbeat_at = stale
    session.commit()
    failed = client.get(scan_url, headers=AUTH_HEADERS).json()
    assert failed["status"] == "error"
    assert "retry attempts were exhausted" in failed["error_message"]
    assert failed["pages_scanned"] == 2
    assert failed["issues"] == active["issues"]
    session.refresh(retry)
    assert retry.status == "error"
    assert retry.worker_id is None
    assert retry.heartbeat_at is None


def test_cancel_interrupted_worker_keeps_saved_findings_without_requeueing(api):
    client, session, user = api
    scan = _create_scan(
        session, user, status="running", completed=False, worker_attempts=1,
        heartbeat_at=datetime(2026, 1, 1, tzinfo=UTC), total_issues=1, high_count=1,
    )
    _add_issue(session, scan, 1)

    response = client.post(f"/scans/{scan.id}/cancel", headers=AUTH_HEADERS)

    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"
    assert len(response.json()["issues"]) == 1
    assert session.get(ScanRun, scan.id).status == "cancelled"


def test_cancelling_live_retry_keeps_new_findings_and_pages_not_revisited(api):
    client, session, user = api
    root = "https://example.com"
    about = f"{root}/about"
    scan = _create_scan(
        session, user, status="queued", completed=False, worker_attempts=1,
        total_issues=2, high_count=2,
    )
    _add_issue(session, scan, 1, rule_id="old-root-check", page_url=root)
    _add_issue(session, scan, 2, rule_id="saved-about-check", page_url=about)
    claimed = claim_next_queued_scan(session, worker_id="fixture-retry")
    assert claimed is not None and claimed.worker_attempts == 2
    scan_url = f"/scans/{scan.id}"

    def poll():
        response = client.get(scan_url, headers=AUTH_HEADERS, params={"include_issues": "false"})
        assert response.status_code == 200
        return response.json()

    before = poll()
    state = CrawlQueueState(
        current_page_url=None, queued_page_urls=[about], scanned_page_urls=[root],
        skipped_page_urls=[], issues=(ScanIssue(
            rule_id="new-root-check", severity="medium", element="button",
            message="New finding on the root page", recommendation="Add a label", page_url=root,
        ),),
    )
    control = _build_queue_control(session, scan.id, worker_attempt=2)
    control.publish(state)
    updated = poll()
    assert updated["latest_issue_id"] != before["latest_issue_id"]
    assert updated["issues"] == []
    assert updated["summary"] == {"total_issues": 2, "high": 1, "medium": 1, "low": 0}
    control.publish(state)
    assert poll()["latest_issue_id"] == updated["latest_issue_id"]

    requested = client.post(f"{scan_url}/cancel", headers=AUTH_HEADERS)
    assert requested.status_code == 200
    assert requested.json()["status"] == "running"
    assert control.should_cancel()
    mark_scan_cancelled(session, scan.id, worker_attempt=2)

    cancelled = client.get(scan_url, headers=AUTH_HEADERS).json()
    assert cancelled["status"] == "cancelled"
    assert cancelled["scanned_page_urls"] == [root, about]
    assert cancelled["latest_issue_id"] == updated["latest_issue_id"]
    assert {issue["rule_id"] for issue in cancelled["issues"]} == {
        "new-root-check", "saved-about-check",
    }


def test_scan_history_recovers_only_owned_expired_worker_jobs(api, monkeypatch):
    client, session, owner = api
    other = _create_user(session, email_prefix="other")
    monkeypatch.setenv("SCAN_EXECUTION_MODE", "worker")
    expired = datetime(2026, 1, 1, tzinfo=UTC)
    owned = _create_scan(
        session, owner, status="running", completed=False, worker_attempts=1, heartbeat_at=expired
    )
    background = _create_scan(session, owner, status="running", completed=False)
    unrelated = _create_scan(
        session, other, status="running", completed=False, worker_attempts=1, heartbeat_at=expired
    )

    response = client.get("/scans", headers=AUTH_HEADERS)

    assert response.status_code == 200
    assert {item["id"]: item["status"] for item in response.json()["items"]} == {
        str(owned.id): "queued",
        str(background.id): "running",
    }
    session.refresh(unrelated)
    assert unrelated.status == "running"


def test_cancel_terminal_scan_returns_409(api):
    client, session, user = api
    scan_run = _create_scan(session, user, status="complete")

    response = client.post(f"/scans/{scan_run.id}/cancel", headers=AUTH_HEADERS)

    assert response.status_code == 409


def test_cancel_already_cancelled_scan_returns_409(api):
    client, session, user = api
    scan_run = _create_scan(session, user, status="cancelled")

    response = client.post(f"/scans/{scan_run.id}/cancel", headers=AUTH_HEADERS)

    assert response.status_code == 409


def test_cancel_another_users_scan_returns_404(api):
    client, session, _user = api
    other_user = _create_user(session, email_prefix="other")
    other_scan = _create_scan(session, other_user, status="queued", completed=False)

    response = client.post(f"/scans/{other_scan.id}/cancel", headers=AUTH_HEADERS)

    assert response.status_code == 404


def test_cancel_requires_authentication(api):
    client, session, user = api
    scan_run = _create_scan(session, user, status="queued", completed=False)

    response = client.post(f"/scans/{scan_run.id}/cancel")

    assert response.status_code == 401


def test_scan_list_accepts_only_known_orders(api):
    client, session, user = api
    _create_scan(session, user, status="complete")

    assert client.get("/scans?sort=most", headers=AUTH_HEADERS).status_code == 200
    assert client.get("/scans?sort=password", headers=AUTH_HEADERS).status_code == 422
