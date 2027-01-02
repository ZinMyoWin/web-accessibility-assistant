from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.auth import User
import app.models.preferences  # noqa: F401
from app.models.scan import ScanIssueRecord, ScanRun
from app.repositories import scan_repository
from app.schemas.scan import ScanIssue, ScanPageResponse, ScanSummary, UnscannedPage


def _session():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    User.__table__.create(engine)
    ScanRun.__table__.create(engine)
    ScanIssueRecord.__table__.create(engine)
    return sessionmaker(bind=engine)()


def _scan_run(**overrides):
    values = {
        "id": uuid4(),
        "user_id": uuid4(),
        "requested_url": "https://example.com",
        "final_url": None,
        "status": "running",
        "mode": "multi",
        "page_limit": 5,
        "pages_scanned": 0,
        "pages_skipped": 0,
        "scanned_page_urls": [],
        "skipped_page_urls": [],
        "queued_page_urls": [
            "https://example.com/about",
            "https://example.com/contact",
        ],
        "excluded_page_urls": [],
        "current_page_url": None,
        "worker_attempts": 1,
        "max_worker_attempts": 3,
        "started_at": datetime.now(UTC),
        "total_issues": 0,
        "high_count": 0,
        "medium_count": 0,
        "low_count": 0,
    }
    values.update(overrides)
    return ScanRun(**values)


def test_calculate_scan_score_is_weighted_and_bounded():
    result = ScanPageResponse(
        url="https://example.com",
        scanned_at=datetime.now(UTC).isoformat(),
        mode="multi",
        pages_scanned=2,
        summary=ScanSummary(total_issues=4, high=1, medium=2, low=1),
        issues=[],
    )
    heavy_result = ScanPageResponse(
        url="https://example.com",
        scanned_at=datetime.now(UTC).isoformat(),
        mode="single",
        pages_scanned=1,
        summary=ScanSummary(total_issues=100, high=100, medium=0, low=0),
        issues=[],
    )

    assert scan_repository.calculate_scan_score(result) == 90
    assert scan_repository.calculate_scan_score(heavy_result) == 0


def test_sync_scans_persist_the_effective_standard_and_zero_page_score():
    now = datetime.now(UTC)
    with _session() as session:
        args = dict(user_id=uuid4(), requested_url="https://fixture.invalid/",
                    started_at=now, completed_at=now, scan_options={"wcag_standard": "wcag22aaa"})
        result = ScanPageResponse(url=args["requested_url"], scanned_at=now.isoformat(), pages_scanned=0,
                                  summary=ScanSummary(total_issues=0, high=0, medium=0, low=0), issues=[])
        complete = scan_repository.save_completed_scan(session, result=result, **args)
        failed = scan_repository.save_failed_scan(session, error_message="Fixture failure", **args)
        for saved in [complete, failed]:
            detail = scan_repository.to_saved_scan_response(saved)
            assert detail.wcag_standard == "wcag22aaa"
            assert detail.score is None
            assert detail.scanned_page_urls == []


def test_remove_queued_scan_page_excludes_url_from_running_scan():
    session = _session()
    scan_run = _scan_run()
    session.add(scan_run)
    session.commit()

    updated = scan_repository.remove_queued_scan_page(
        session,
        scan_run.id,
        scan_run.user_id,
        "https://example.com/about/",
    )

    assert updated is not None
    assert updated.queued_page_urls == ["https://example.com/contact"]
    assert updated.excluded_page_urls == ["https://example.com/about"]


def test_prioritize_queued_scan_page_moves_url_to_front():
    session = _session()
    scan_run = _scan_run(
        queued_page_urls=[
            "https://example.com/about",
            "https://example.com/contact",
            "https://example.com/pricing",
        ]
    )
    session.add(scan_run)
    session.commit()

    updated = scan_repository.prioritize_queued_scan_page(
        session,
        scan_run.id,
        scan_run.user_id,
        "https://example.com/pricing",
    )

    assert updated is not None
    assert updated.queued_page_urls == [
        "https://example.com/pricing",
        "https://example.com/about",
        "https://example.com/contact",
    ]


def test_update_scan_progress_preserves_user_priority_and_exclusions():
    session = _session()
    scan_run = _scan_run(
        queued_page_urls=["https://example.com/contact"],
        excluded_page_urls=["https://example.com/about"],
    )
    session.add(scan_run)
    session.commit()

    scan_repository.update_scan_progress(
        session,
        scan_run.id,
        current_page_url="https://example.com",
        queued_page_urls=[
            "https://example.com/about",
            "https://example.com/pricing",
            "https://example.com/contact",
        ],
        scanned_page_urls=["https://example.com"],
        skipped_page_urls=[],
    )

    session.refresh(scan_run)
    assert scan_run.current_page_url == "https://example.com"
    assert scan_run.queued_page_urls == [
        "https://example.com/contact",
        "https://example.com/pricing",
    ]
    assert scan_run.scanned_page_urls == ["https://example.com"]
    assert scan_run.pages_scanned == 1


def _partial_issue(severity: str = "high") -> ScanIssue:
    return ScanIssue(
        rule_id="image-alt",
        severity=severity,
        element="<img>",
        message="Image is missing an alt attribute.",
        recommendation="Add alt text.",
        page_url="https://example.com",
    )


def test_update_scan_progress_persists_partial_issues_and_summary():
    session = _session()
    scan_run = _scan_run()
    session.add(scan_run)
    session.commit()

    scan_repository.update_scan_progress(
        session,
        scan_run.id,
        current_page_url=None,
        scanned_page_urls=["https://example.com"],
        issues=[_partial_issue("high"), _partial_issue("low")],
    )

    session.refresh(scan_run)
    assert scan_run.total_issues == 2
    assert scan_run.high_count == 1
    assert scan_run.medium_count == 0
    assert scan_run.low_count == 1
    assert session.query(ScanIssueRecord).count() == 2

    scan_repository.update_scan_progress(
        session,
        scan_run.id,
        current_page_url=None,
        issues=[_partial_issue("high"), _partial_issue("medium"), _partial_issue("low")],
    )

    session.refresh(scan_run)
    assert scan_run.total_issues == 3
    assert session.query(ScanIssueRecord).count() == 3


def test_complete_running_scan_replaces_partial_issue_records():
    session = _session()
    scan_run = _scan_run()
    session.add(scan_run)
    session.commit()

    scan_repository.update_scan_progress(
        session,
        scan_run.id,
        current_page_url=None,
        issues=[_partial_issue(), _partial_issue()],
    )

    result = ScanPageResponse(
        url="https://example.com",
        scanned_at=datetime.now(UTC).isoformat(),
        mode="multi",
        pages_scanned=2,
        scanned_page_urls=["https://example.com", "https://example.com/about"],
        summary=ScanSummary(total_issues=3, high=1, medium=1, low=1),
        issues=[_partial_issue("high"), _partial_issue("medium"), _partial_issue("low")],
    )
    scan_repository.complete_running_scan(
        session,
        scan_run.id,
        result=result,
        completed_at=datetime.now(UTC),
    )

    session.refresh(scan_run)
    assert scan_run.status == "complete"
    assert scan_run.total_issues == 3
    assert session.query(ScanIssueRecord).count() == 3


def test_recover_stale_scan_requeues_until_max_attempts_then_fails():
    session = _session()
    stale_scan = _scan_run(
        worker_attempts=1,
        max_worker_attempts=2,
        heartbeat_at=datetime(2026, 1, 1),
    )
    exhausted_scan = _scan_run(
        worker_attempts=2,
        max_worker_attempts=2,
        heartbeat_at=datetime(2026, 1, 1),
    )
    session.add_all([stale_scan, exhausted_scan])
    session.commit()

    recovered_count = scan_repository.recover_stale_running_scans(
        session,
        stale_after_seconds=30,
    )

    session.refresh(stale_scan)
    session.refresh(exhausted_scan)
    assert recovered_count == 2
    assert stale_scan.status == "queued"
    assert stale_scan.last_error == "Scan worker stopped responding; job was requeued."
    assert exhausted_scan.status == "error"
    assert exhausted_scan.error_message == (
        "Scan worker stopped responding and retry attempts were exhausted."
    )


def test_saved_scan_queries_are_scoped_to_user():
    session = _session()
    owner_id = uuid4()
    other_user_id = uuid4()
    owner_scan = _scan_run(user_id=owner_id, status="complete")
    other_scan = _scan_run(user_id=other_user_id, status="complete")
    session.add_all([owner_scan, other_scan])
    session.commit()

    response = scan_repository.list_saved_scans(
        session,
        user_id=owner_id,
        limit=20,
        offset=0,
    )

    assert response.total == 1
    assert response.items[0].id == str(owner_scan.id)
    assert scan_repository.get_saved_scan(session, owner_scan.id, owner_id) is not None
    assert scan_repository.get_saved_scan(session, other_scan.id, owner_id) is None


def test_saved_scan_response_preserves_issue_screenshot_data_url():
    session = _session()
    user_id = uuid4()
    data_url = "data:image/jpeg;base64,abc123"
    result = ScanPageResponse(
        url="https://example.com",
        scanned_at=datetime.now(UTC).isoformat(),
        mode="single",
        pages_scanned=1,
        scanned_page_urls=["https://example.com"],
        summary=ScanSummary(total_issues=1, high=1, medium=0, low=0),
        issues=[
            ScanIssue(
                rule_id="img-alt",
                severity="high",
                element="img",
                message="Image is missing alt text",
                recommendation="Add meaningful alt text.",
                screenshot_data_url=data_url,
                page_url="https://example.com",
            )
        ],
    )

    scan_run = scan_repository.save_completed_scan(
        session,
        user_id=user_id,
        requested_url="https://example.com",
        result=result,
        started_at=datetime.now(UTC),
        completed_at=datetime.now(UTC),
    )

    response = scan_repository.to_saved_scan_response(scan_run)

    assert response.issues[0].screenshot_data_url == data_url


def test_queue_controls_do_not_update_another_users_scan():
    session = _session()
    owner_id = uuid4()
    other_user_id = uuid4()
    other_scan = _scan_run(user_id=other_user_id)
    session.add(other_scan)
    session.commit()

    updated = scan_repository.remove_queued_scan_page(
        session,
        other_scan.id,
        owner_id,
        "https://example.com/about",
    )

    assert updated is None


def test_unscanned_pages_are_saved_during_and_after_a_scan():
    missing = UnscannedPage(url="https://example.com/missing", reason="Page not found (404)")
    blocked = UnscannedPage(url="https://example.com/private", reason="Blocked")
    with _session() as session:
        scan_run = _scan_run(worker_attempts=0)
        session.add(scan_run)
        session.commit()

        scan_repository.update_scan_progress(session, scan_run.id, unscanned_pages=[missing])
        assert scan_repository.to_saved_scan_response(scan_run).unscanned_pages == [missing]

        now = datetime.now(UTC)
        result = ScanPageResponse(
            url="https://example.com",
            scanned_at=now.isoformat(),
            mode="multi",
            unscanned_pages=[missing, blocked],
            summary=ScanSummary(total_issues=0, high=0, medium=0, low=0),
            issues=[],
        )
        scan_repository.complete_running_scan(session, scan_run.id, result=result, completed_at=now)
        assert scan_repository.to_saved_scan_response(scan_run).unscanned_pages == [missing, blocked]


def test_scans_from_before_this_field_have_no_unscanned_pages():
    with _session() as session:
        scan_run = _scan_run(unscanned_pages=None)
        session.add(scan_run)
        session.commit()

        assert scan_repository.to_saved_scan_response(scan_run).unscanned_pages == []


@pytest.mark.parametrize(
    ("sort", "first_page"),
    [
        ("newest", ["d", "c"]),
        ("oldest", ["a", "b"]),
        ("most", ["a", "d"]),
        # "b" and "c" have the same number of issues, so the newer one is first.
        ("fewest", ["c", "b"]),
    ],
)
def test_the_scan_list_is_sorted_before_it_is_cut_into_pages(sort, first_page):
    session = _session()
    user_id = uuid4()
    for day, (name, issues) in enumerate([("a", 90), ("b", 1), ("c", 1), ("d", 5)], start=1):
        session.add(
            _scan_run(
                user_id=user_id,
                requested_url=f"https://{name}",
                total_issues=issues,
                started_at=datetime(2026, 1, day, tzinfo=UTC),
            )
        )
    session.commit()

    response = scan_repository.list_saved_scans(
        session, user_id=user_id, limit=2, offset=0, sort=sort
    )

    assert [item.requested_url for item in response.items] == [f"https://{name}" for name in first_page]


@pytest.mark.parametrize(
    ("search", "found"),
    [
        ("a_a", {"https://example.com/a_a"}),
        ("%", {"https://example.com/100%"}),
        ("\\", {"https://example.com/back\\slash"}),
        ("/A", {"https://example.com/a_a", "https://example.com/aga"}),
        ("final_address", {"https://example.com/aga"}),
    ],
)
def test_the_search_reads_special_characters_as_normal_text(search, found):
    session = _session()
    user_id = uuid4()
    for path in ("a_a", "aga", "100%", "back\\slash"):
        session.add(
            _scan_run(
                user_id=user_id,
                requested_url=f"https://example.com/{path}",
                final_url="https://example.com/final_address" if path == "aga" else None,
            )
        )
    session.commit()

    response = scan_repository.list_saved_scans(
        session, user_id=user_id, limit=10, offset=0, q=search
    )

    assert {item.requested_url for item in response.items} == found
