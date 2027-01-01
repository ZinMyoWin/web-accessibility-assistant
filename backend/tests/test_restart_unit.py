"""What happens to a scan when the API stops in the middle of it."""

from datetime import UTC, datetime
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.main import app
from app.models.auth import User
from app.models.preferences import AppPreferences
from app.models.scan import ScanIssueRecord, ScanRun
from app.services import scan_jobs


@pytest.fixture
def session(monkeypatch):
    engine = create_engine("sqlite+pysqlite:///:memory:", poolclass=StaticPool)
    for model in (User, AppPreferences, ScanRun, ScanIssueRecord):
        model.__table__.create(engine)
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(scan_jobs, "get_session_factory", lambda: factory)
    monkeypatch.delenv("SCAN_EXECUTION_MODE", raising=False)
    with factory() as session:
        yield session


def _save_scan(session, **values) -> ScanRun:
    scan = ScanRun(
        **{
            "user_id": uuid4(),
            "requested_url": "https://example.com",
            "status": "running",
            "mode": "multi",
            "started_at": datetime.now(UTC),
            "worker_attempts": 0,
            **values,
        }
    )
    session.add(scan)
    session.commit()
    return scan


def _restart(session, scan: ScanRun) -> ScanRun:
    scan_jobs.fail_interrupted_scans()
    session.refresh(scan)
    return scan


def test_a_scan_that_was_running_is_ended_with_a_clear_message(session):
    scan = _restart(session, _save_scan(session, current_page_url="https://example.com/a"))

    assert scan.status == "error"
    assert scan.error_message == "The server restarted. Please scan again."
    assert scan.completed_at is not None
    assert scan.current_page_url is None


def test_a_scan_that_the_user_wanted_to_stop_is_cancelled(session):
    scan = _restart(session, _save_scan(session, cancel_requested_at=datetime.now(UTC)))

    assert scan.status == "cancelled"


@pytest.mark.parametrize(
    "values",
    [
        {"status": "complete"},
        {"status": "queued"},
        # A worker is a separate program. It goes on when the API restarts.
        {"status": "running", "worker_attempts": 1},
    ],
)
def test_other_scans_are_not_touched(session, values):
    scan = _restart(session, _save_scan(session, **values))

    assert scan.status == values["status"]


def test_nothing_is_changed_in_worker_mode(session, monkeypatch):
    monkeypatch.setenv("SCAN_EXECUTION_MODE", "worker")

    assert _restart(session, _save_scan(session)).status == "running"


def test_the_api_starts_without_a_database(monkeypatch):
    def no_database():
        raise OperationalError("SELECT 1", {}, Exception("connection refused"))

    monkeypatch.delenv("SCAN_EXECUTION_MODE", raising=False)
    monkeypatch.setattr(scan_jobs, "get_session_factory", lambda: no_database)

    scan_jobs.fail_interrupted_scans()


def test_the_clean_up_runs_when_the_api_starts(monkeypatch):
    calls = []
    monkeypatch.setattr("app.main.fail_interrupted_scans", lambda: calls.append("clean-up"))

    with TestClient(app):
        assert calls == ["clean-up"]
