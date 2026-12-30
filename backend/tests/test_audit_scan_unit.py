"""Tests for the scan problems found in docs/audits/2026-12-30-full-project-audit.md."""

from __future__ import annotations

from types import SimpleNamespace
from urllib.error import URLError
from uuid import uuid4
import http.server
import socket
import threading
import time

import pytest

from app import scan_worker
from app.schemas.scan import ScanIssue
from app.services import page_scanner
from app.services.axe_scanner import merge_issues
from app.services.page_scanner import ParsedPageData, ScanError, ScanOptions
from app.services.scanning import crawl_urls
from app.services.scanning.html_checks import _parse_page_html
from app.utils import url_utils


def _issue(rule_id: str, source: str, element: str = "a", dom_path: str = "main > a") -> ScanIssue:
    return ScanIssue(
        rule_id=rule_id,
        severity="high",
        element=element,
        message="m",
        recommendation="r",
        dom_path=dom_path,
        source=source,
        wcag_criteria=["1.1.1"] if source == "axe-core" else [],
    )


def _parse(html: str):
    return _parse_page_html(html)


# --- retries -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("error", "expected_attempts"),
    [
        (ScanError("Page returned HTTP 404", status_code=404), 1),
        (ValueError("URL must include a host"), 1),
        (ScanError("Too many requests", status_code=429), 2),
        (ScanError("Request timed out", status_code=504), 2),
        (ScanError("No such server", status_code=502, retryable=False), 1),
        (RuntimeError("browser crashed"), None),
    ],
)
def test_worker_retries_only_errors_that_can_go_away(monkeypatch, error, expected_attempts):
    captured = {}

    def fail(*_args, **_kwargs):
        raise error

    monkeypatch.setattr(scan_worker, "scan_page", fail)
    monkeypatch.setattr(scan_worker, "is_scan_cancel_requested", lambda *_a, **_k: False)
    monkeypatch.setattr(
        scan_worker,
        "retry_or_fail_running_scan",
        lambda *_a, **kwargs: captured.update(kwargs),
    )
    scan_run = SimpleNamespace(
        id=uuid4(), requested_url="https://example.com", scan_options={}, worker_attempts=1
    )

    scan_worker._run_claimed_scan(SimpleNamespace(rollback=lambda: None), scan_run)

    assert captured["attempt_limit"] == expected_attempts


def test_unknown_server_name_is_a_permanent_error(monkeypatch):
    def fail(*_args, **_kwargs):
        raise URLError(socket.gaierror(11001, "getaddrinfo failed"))

    monkeypatch.setattr(page_scanner, "open_scan_url", fail)

    with pytest.raises(ScanError) as error:
        page_scanner._scan_one_page(
            "https://no-such-server.example",
            ScanOptions(mode="single"),
            run_browser_analysis=False,
            capture_screenshots=False,
        )

    assert error.value.retryable is False


def test_worker_respects_a_request_delay_of_zero():
    assert scan_worker._scan_options_from_payload({"request_delay_ms": 0}).request_delay_ms == 0
    assert scan_worker._scan_options_from_payload({}).request_delay_ms == 250


# --- links and addresses -----------------------------------------------------


def test_links_cause_one_address_check_per_server(monkeypatch):
    checked: list[str] = []
    monkeypatch.setattr(crawl_urls, "validate_public_http_url", checked.append)
    links = [{"href": f"https://other-{index}.example/"} for index in range(50)]
    links += [{"href": f"/page-{index}"} for index in range(20)]

    queued, _skipped = crawl_urls._build_next_page_queue(
        page_data=ParsedPageData(links=links),
        base_url="https://example.com/",
        next_depth=1,
        root_host="example.com",
        visited_urls=set(),
        skipped_urls=set(),
        options=ScanOptions(mode="multi", stay_within_domain=True),
    )

    assert len(queued) == 20
    assert len(checked) == 1


@pytest.fixture
def redirecting_server():
    """A local server that sends every visitor to the address in ``target``."""
    state = {"target": ""}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 - name is fixed by http.server
            self.send_response(302)
            self.send_header("Location", state["target"])
            self.end_headers()

        def log_message(self, *_args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    state["url"] = f"http://127.0.0.1:{server.server_address[1]}/"
    yield state
    server.shutdown()
    server.server_close()


def test_every_redirect_step_is_checked(monkeypatch, redirecting_server):
    redirecting_server["target"] = "http://169.254.169.254/latest/meta-data/"
    checked: list[str] = []

    def check(url: str) -> None:
        checked.append(url)
        if "169.254" in url:
            raise ValueError("private network address")

    monkeypatch.setattr(url_utils, "validate_public_http_url", check)

    with pytest.raises(ValueError, match="private network"):
        url_utils.open_scan_url(redirecting_server["url"], timeout=3)

    assert checked == [redirecting_server["url"], redirecting_server["target"]]


@pytest.mark.parametrize(
    ("setting", "hosted", "allowed"),
    [(None, False, True), (None, True, False), ("true", True, True), ("false", False, False)],
)
def test_private_targets_are_blocked_on_hosting_services(monkeypatch, setting, hosted, allowed):
    for name in url_utils._HOSTED_ENVIRONMENT_MARKERS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv("SCAN_ALLOW_PRIVATE_TARGETS", raising=False)
    if setting is not None:
        monkeypatch.setenv("SCAN_ALLOW_PRIVATE_TARGETS", setting)
    if hosted:
        monkeypatch.setenv("RENDER", "true")

    assert url_utils.private_targets_allowed() is allowed


# --- merging and parsing -----------------------------------------------------


def test_axe_findings_with_a_different_meaning_are_kept():
    merged = merge_issues(
        [_issue("link-name", "custom", element="click here")],
        [
            _issue("link-name", "axe-core", element='<a href="/x"></a>'),
            _issue("html-lang-valid", "axe-core", element='<html lang="xx-bad">'),
        ],
    )

    assert [(issue.rule_id, issue.source) for issue in merged] == [
        ("link-name", "custom"),
        ("link-name", "axe-core"),
        ("html-lang-valid", "axe-core"),
    ]


def test_the_same_finding_is_still_reported_once():
    merged = merge_issues(
        [_issue("image-alt", "custom", element="<img>")],
        [_issue("image-alt", "axe-core", element='<img src="a.png">')],
    )

    assert [(issue.rule_id, issue.source) for issue in merged] == [("image-alt", "both")]


def test_css_paths_escape_special_characters():
    page = _parse('<main><div class="md:w-1/2 2xl"><img src="a.png"></div></main>')

    assert page.images[0]["__dom_path"] == (
        r"main:nth-of-type(1) > div.md\:w-1\/2.\32 xl:nth-of-type(1) > img:nth-of-type(1)"
    )


def test_deep_paths_keep_every_ancestor():
    page = _parse("<div>" * 12 + '<img src="a.png">' + "</div>" * 12)

    assert page.images[0]["__dom_path"].count(" > ") == 12


def test_a_forgotten_end_tag_does_not_shift_later_paths():
    page = _parse('<main><p>One<p>Two</main><footer><img src="a.png"></footer>')

    assert page.images[0]["__dom_path"] == (
        "footer:nth-of-type(1) > img:nth-of-type(1)"
    )


def test_svg_title_is_not_the_page_title():
    assert not _parse("<body><svg><title>Menu icon</title></svg></body>").title
    assert _parse("<head><title>Shop</title></head>").title == "Shop"


def test_invisible_noscript_and_template_content_is_ignored():
    page = _parse(
        '<noscript><img src="pixel.gif"></noscript><template><img src="t.png"></template>'
        '<img src="real.png">'
    )

    assert len(page.images) == 1


class _RecordingSession:
    def __init__(self) -> None:
        self.starts = 0

    def warm_up(self) -> None:
        self.starts += 1

    def is_usable(self) -> bool:
        return True

    def close(self) -> None:
        pass


def test_worker_opens_its_browser_before_the_first_scan():
    sessions: list[_RecordingSession] = []

    def create():
        sessions.append(_RecordingSession())
        return sessions[-1]

    manager = scan_worker.WorkerBrowserManager(session_factory=create, enabled=True)
    manager.warm_up()
    manager.warm_up()

    assert [session.starts for session in sessions] == [1]
    assert manager.acquire() is sessions[0]

    # A crashed browser is replaced while the worker is waiting, too.
    manager.job_finished(browser_error=True)
    manager.warm_up()
    assert [session.starts for session in sessions] == [1, 1]


def test_worker_does_not_open_a_browser_early_when_reuse_is_off():
    manager = scan_worker.WorkerBrowserManager(
        session_factory=lambda: pytest.fail("no browser expected"), enabled=False
    )
    manager.warm_up()


@pytest.mark.parametrize("tabs", ["1", "2"])
def test_pause_is_counted_from_the_request_and_not_from_opening_the_tab(monkeypatch, tabs):
    monkeypatch.setenv("SCAN_PAGE_CONCURRENCY", tabs)
    requested_at: list[float] = []
    tab_seconds = iter([0.2, 0.0, 0.0])

    class SlowFirstTab:
        def new_page(self):
            time.sleep(next(tab_seconds))
            return SimpleNamespace(close=lambda: None), SimpleNamespace(
                set_default_timeout=lambda _ms: None,
                on=lambda *_args: None,
                goto=lambda *_args, **_kwargs: requested_at.append(time.perf_counter()),
            )

    options = ScanOptions(
        mode="multi", request_delay_ms=300, run_browser_analysis_for_multi=True
    )
    pacer = page_scanner._RequestPacer(options.request_delay_ms)
    preloader = page_scanner._PagePreloader(options, SlowFirstTab(), pacer)
    for number in range(3):
        assert preloader.take(f"https://example.com/{number}") is not None

    gaps = [later - earlier for earlier, later in zip(requested_at, requested_at[1:])]
    assert len(gaps) == 2
    assert min(gaps) >= 0.29
