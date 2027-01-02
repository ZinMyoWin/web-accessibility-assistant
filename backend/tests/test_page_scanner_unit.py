from app.services.scanning import screenshots
from app.schemas.scan import ScanIssue
from app.services import page_scanner
from app.services.page_scanner import PageScanResult, ParsedPageData, ScanOptions


def test_custom_checks_detect_core_accessibility_issues():
    html = """
    <html>
      <head><title></title></head>
      <body>
        <h1>Main</h1>
        <h3>Skipped level</h3>
        <img src="/hero.png">
        <a href="/details">click here</a>
        <div id="duplicate"></div>
        <span id="duplicate"></span>
      </body>
    </html>
    """

    page_data = page_scanner._parse_page_html(html)
    issues = page_scanner._build_issues(page_data)
    rule_ids = {issue.rule_id for issue in issues}

    assert {
        "document-title",
        "html-lang",
        "image-alt",
        "link-name",
        "duplicate-id",
        "heading-order",
    }.issubset(rule_ids)


def test_discovered_url_normalization_filters_unsafe_and_static_assets():
    assert (
        page_scanner._normalize_discovered_url(
            "https://example.com/docs/",
            "../about#team",
        )
        == "https://example.com/about"
    )
    assert page_scanner._normalize_discovered_url("https://example.com", "mailto:a@b.test") is None
    assert page_scanner._normalize_discovered_url("https://example.com", "/logo.svg") is None
    assert page_scanner._normalize_discovered_url("https://example.com", "javascript:void(0)") is None


def test_queue_control_removes_excluded_urls_and_preserves_requested_order():
    queued_pages = [
        ("https://example.com/about", 1),
        ("https://example.com/contact", 1),
        ("https://example.com/pricing", 1),
    ]
    control = page_scanner.CrawlQueueControl(
        refresh=lambda: (
            ["https://example.com/pricing", "https://example.com/contact"],
            {"https://example.com/about"},
        )
    )

    updated_queue = page_scanner._apply_queue_control(queued_pages, control)

    assert updated_queue == [
        ("https://example.com/pricing", 1),
        ("https://example.com/contact", 1),
    ]


def test_multi_page_scan_tracks_skipped_previously_scanned_urls(monkeypatch):
    def fake_scan_one_page(url, options, *, run_browser_analysis, capture_screenshots, browser_session=None):
        links = [{"href": "/about"}, {"href": "/contact"}] if url == "https://example.com" else []
        return PageScanResult(
            final_url=url,
            page_data=ParsedPageData(title="Page", html_lang="en", links=links),
            issues=[],
        )

    monkeypatch.setattr(page_scanner, "_scan_one_page", fake_scan_one_page)

    result = page_scanner.scan_page(
        "https://example.com",
        ScanOptions(
            mode="multi",
            page_limit=3,
            crawl_depth=2,
            request_delay_ms=0,
            previously_scanned_urls=frozenset({"https://example.com/about"}),
            skip_previously_scanned_pages=True,
        ),
    )

    assert result.scanned_page_urls == ["https://example.com", "https://example.com/contact"]
    assert result.skipped_page_urls == ["https://example.com/about"]


def _fake_redirecting_site(monkeypatch, root_links, redirects, failing=()):
    """Fake a site whose root page links to ``root_links``.

    ``redirects`` maps a link to the address it ends on. Only /target has an
    issue, so a page that is counted twice also doubles the issue.
    """
    def fake_scan_one_page(url, options, *, run_browser_analysis, capture_screenshots, browser_session=None):
        if url in failing:
            raise page_scanner.ScanError("Failed to fetch URL")
        final_url = redirects.get(url, url)
        links = [{"href": href} for href in root_links] if url == "https://example.com" else []
        issues = [_screenshot_issue()] if final_url == "https://example.com/target" else []
        return PageScanResult(
            final_url=final_url,
            page_data=ParsedPageData(title="Page", html_lang="en", links=links),
            issues=issues,
        )

    monkeypatch.setattr(page_scanner, "_scan_one_page", fake_scan_one_page)


def _scan_fake_site(page_limit, queue_control=None, **options):
    return page_scanner.scan_page(
        "https://example.com",
        ScanOptions(
            mode="multi",
            page_limit=page_limit,
            crawl_depth=2,
            request_delay_ms=0,
            **{"respect_robots_txt": False, **options},
        ),
        queue_control,
    )


def test_multi_page_scan_counts_a_redirect_target_once(monkeypatch):
    _fake_redirecting_site(
        monkeypatch,
        root_links=["/old-1", "/old-2", "/target", "/other"],
        redirects={
            "https://example.com/old-1": "https://example.com/target",
            "https://example.com/old-2": "https://example.com/target",
        },
    )

    result = _scan_fake_site(page_limit=3)

    assert result.scanned_page_urls == [
        "https://example.com",
        "https://example.com/target",
        "https://example.com/other",
    ]
    assert result.pages_scanned == 3
    assert len(result.issues) == 1


def test_multi_page_scan_drops_a_link_that_redirects_back_to_the_root(monkeypatch):
    _fake_redirecting_site(
        monkeypatch,
        root_links=["/home", "/other"],
        redirects={"https://example.com/home": "https://example.com/"},
    )

    result = _scan_fake_site(page_limit=3)

    assert result.scanned_page_urls == ["https://example.com", "https://example.com/other"]


def test_multi_page_scan_keeps_a_redirect_to_a_page_that_failed_before(monkeypatch):
    _fake_redirecting_site(
        monkeypatch,
        root_links=["/target", "/old"],
        redirects={"https://example.com/old": "https://example.com/target"},
        failing={"https://example.com/target"},
    )

    result = _scan_fake_site(page_limit=3)

    assert result.scanned_page_urls == ["https://example.com", "https://example.com/target"]


def test_multi_page_scan_never_publishes_a_repeated_page(monkeypatch):
    # The repeat is the last link, so no later page can tidy up the progress.
    _fake_redirecting_site(
        monkeypatch,
        root_links=["/target", "/old"],
        redirects={"https://example.com/old": "https://example.com/target"},
    )
    published = []

    _scan_fake_site(
        page_limit=3,
        queue_control=page_scanner.CrawlQueueControl(publish=published.append),
    )

    for state in published:
        assert len(state.scanned_page_urls) == len(set(state.scanned_page_urls))
    assert published[-1].current_page_url is None


def test_multi_page_scan_stops_after_too_many_repeated_pages(monkeypatch):
    # A repeat uses none of page_limit, so without a cap all 200 links are loaded.
    links = [f"/private-{number}" for number in range(200)]
    _fake_redirecting_site(
        monkeypatch,
        root_links=links,
        redirects={
            f"https://example.com{link}": "https://example.com/login" for link in links
        },
    )
    fake_scan = page_scanner._scan_one_page
    loaded = []

    def counting_scan(url, options, **kwargs):
        loaded.append(url)
        return fake_scan(url, options, **kwargs)

    monkeypatch.setattr(page_scanner, "_scan_one_page", counting_scan)

    result = _scan_fake_site(page_limit=5)

    assert len(loaded) <= 2 + 10
    assert result.scanned_page_urls == ["https://example.com", "https://example.com/login"]
    assert result.pages_scanned == 2


def _site_with_a_link_to_another_website(monkeypatch):
    _fake_redirecting_site(
        monkeypatch,
        root_links=["/partner", "/other"],
        redirects={"https://example.com/partner": "https://partner.example.org/"},
    )


def test_a_link_that_redirects_to_another_website_is_not_scanned(monkeypatch):
    _site_with_a_link_to_another_website(monkeypatch)

    result = _scan_fake_site(page_limit=3)

    assert result.scanned_page_urls == ["https://example.com", "https://example.com/other"]


def test_a_redirect_to_another_website_is_followed_when_the_user_allows_it(monkeypatch):
    _site_with_a_link_to_another_website(monkeypatch)

    result = _scan_fake_site(page_limit=3, stay_within_domain=False)

    assert "https://partner.example.org/" in result.scanned_page_urls


def test_multi_page_scan_stops_after_too_many_redirects_to_other_websites(monkeypatch):
    links = [f"/go-{number}" for number in range(200)]
    _fake_redirecting_site(
        monkeypatch,
        root_links=links,
        redirects={
            f"https://example.com{link}": f"https://shop{number}.example.org/"
            for number, link in enumerate(links)
        },
    )
    fake_scan = page_scanner._scan_one_page
    loaded = []

    def counting_scan(url, options, **kwargs):
        loaded.append(url)
        return fake_scan(url, options, **kwargs)

    monkeypatch.setattr(page_scanner, "_scan_one_page", counting_scan)

    result = _scan_fake_site(page_limit=5)

    assert len(loaded) <= 1 + 10
    assert result.scanned_page_urls == ["https://example.com"]


def _unscanned(result):
    return {page.url: page.reason for page in result.unscanned_pages}


def test_pages_that_could_not_be_scanned_are_reported_with_a_reason(monkeypatch):
    _fake_redirecting_site(
        monkeypatch,
        root_links=["/missing", "/private", "/partner", "/good"],
        redirects={"https://example.com/partner": "https://partner.example.org/"},
    )
    fake_scan = page_scanner._scan_one_page

    def scan_with_a_missing_page(url, options, **kwargs):
        if url.endswith("/missing"):
            raise page_scanner.ScanError("Failed to fetch URL. HTTP 404", status_code=404)
        return fake_scan(url, options, **kwargs)

    monkeypatch.setattr(page_scanner, "_scan_one_page", scan_with_a_missing_page)
    monkeypatch.setattr(
        page_scanner, "_is_allowed_by_robots", lambda url, _cache: not url.endswith("/private")
    )
    published = []

    result = _scan_fake_site(
        page_limit=5,
        queue_control=page_scanner.CrawlQueueControl(publish=published.append),
        respect_robots_txt=True,
    )

    assert result.scanned_page_urls == ["https://example.com", "https://example.com/good"]
    assert _unscanned(result) == {
        "https://example.com/missing": "Page not found (404)",
        "https://example.com/private": "Blocked by the website's robots.txt file",
        "https://example.com/partner": "The link leads to another website",
    }
    # A scan that is cancelled later keeps only what was published.
    assert _unscanned(published[-1]) == _unscanned(result)


def test_a_page_that_is_scanned_later_is_not_reported_as_unscanned(monkeypatch):
    _fake_redirecting_site(
        monkeypatch,
        root_links=["/target", "/old"],
        redirects={"https://example.com/old": "https://example.com/target"},
        failing={"https://example.com/target"},
    )

    result = _scan_fake_site(page_limit=3)

    assert "https://example.com/target" in result.scanned_page_urls
    assert result.unscanned_pages == []


def test_issue_page_url_and_source_are_assigned():
    issues = [
        ScanIssue(
            rule_id="image-alt",
            severity="medium",
            element="<img>",
            message="Image is missing an alt attribute.",
            recommendation="Add alt text.",
        )
    ]

    page_scanner._assign_issue_page_url(issues, "https://example.com/about")

    assert issues[0].page_url == "https://example.com/about"
    assert issues[0].source == "custom"


class _FakeResponse:
    def __init__(self, status: int = 200) -> None:
        self.status = status


class _FakePage:
    def __init__(self, html_by_url: dict[str, str]) -> None:
        self._html_by_url = html_by_url
        self.url = ""

    def set_default_timeout(self, timeout) -> None:
        pass

    def on(self, event, handler) -> None:
        pass

    def evaluate(self, script, arg=None):
        return True

    def goto(self, url, wait_until=None, timeout=None):
        self.url = url
        return _FakeResponse(200)

    def wait_for_load_state(self, state=None, timeout=None) -> None:
        pass

    def wait_for_timeout(self, timeout) -> None:
        pass

    def content(self) -> str:
        return self._html_by_url[self.url]


class _FakeContext:
    def close(self) -> None:
        pass


class _FakeBrowserSession:
    instances = 0
    pages_opened = 0
    closes = 0
    html_by_url: dict[str, str] = {}

    def __init__(self) -> None:
        type(self).instances += 1

    def new_page(self):
        type(self).pages_opened += 1
        return _FakeContext(), _FakePage(type(self).html_by_url)

    def close(self) -> None:
        type(self).closes += 1


def test_multi_page_scan_reuses_one_browser_session_across_pages(monkeypatch):
    from app.services import axe_scanner

    _FakeBrowserSession.instances = 0
    _FakeBrowserSession.pages_opened = 0
    _FakeBrowserSession.closes = 0
    _FakeBrowserSession.html_by_url = {
        "https://example.com": (
            '<html lang="en"><head><title>Root</title></head><body>'
            '<a href="/about">About page</a><a href="/contact">Contact page</a>'
            "</body></html>"
        ),
        "https://example.com/about": (
            '<html lang="en"><head><title>About</title></head><body>About</body></html>'
        ),
        "https://example.com/contact": (
            '<html lang="en"><head><title>Contact</title></head><body>Contact</body></html>'
        ),
    }
    monkeypatch.setattr(page_scanner, "BrowserSession", _FakeBrowserSession)
    monkeypatch.setattr(axe_scanner, "run_axe_core", lambda page, **_options: [])
    monkeypatch.setattr(page_scanner, "page_concurrency", lambda: 2)

    result = page_scanner.scan_page(
        "https://example.com",
        ScanOptions(
            mode="multi",
            page_limit=3,
            crawl_depth=2,
            request_delay_ms=0,
            respect_robots_txt=False,
            run_browser_analysis_for_multi=True,
        ),
    )

    assert result.pages_scanned == 3
    assert _FakeBrowserSession.instances == 1
    assert _FakeBrowserSession.pages_opened == 3
    assert _FakeBrowserSession.closes == 1


class _FakeShotPage:
    def __init__(self) -> None:
        self.screenshot_calls = 0

    def evaluate(self, script, arg=None):
        return {"x": 10, "y": 10, "width": 100, "height": 50}

    def screenshot(self, **kwargs) -> bytes:
        self.screenshot_calls += 1
        return f"shot-{self.screenshot_calls}".encode()


def _screenshot_issue(dom_path: str | None = None) -> ScanIssue:
    return ScanIssue(
        rule_id="image-alt",
        severity="medium",
        element="<img>",
        message="Image is missing an alt attribute.",
        recommendation="Add alt text.",
        dom_path=dom_path,
    )


def test_attach_issue_screenshots_dedupes_captures_and_uploads(monkeypatch):
    stored: list[bytes] = []

    def fake_store(image_bytes, mime_type):
        stored.append(image_bytes)
        return f"stored-{len(stored)}"

    monkeypatch.setattr(screenshots, "_store_screenshot", fake_store)

    page = _FakeShotPage()
    issues = [
        _screenshot_issue("body > img:nth-of-type(1)"),
        _screenshot_issue("body > img:nth-of-type(1)"),
        _screenshot_issue("body > img:nth-of-type(2)"),
        _screenshot_issue(None),
    ]

    screenshots._attach_issue_screenshots(page, issues)

    assert page.screenshot_calls == 2
    assert len(stored) == 2
    assert issues[0].screenshot_data_url == issues[1].screenshot_data_url
    assert issues[2].screenshot_data_url == "stored-2"
    assert issues[3].screenshot_data_url is None


def test_publish_queue_state_includes_cumulative_page_issues():
    published = []
    control = page_scanner.CrawlQueueControl(publish=published.append)
    issue = _screenshot_issue()
    pages = [
        PageScanResult(
            final_url="https://example.com",
            page_data=ParsedPageData(),
            issues=[issue],
        )
    ]

    page_scanner._publish_queue_state(
        control,
        current_page_url=None,
        queued_pages=[],
        scanned_pages=pages,
        skipped_urls=set(),
    )

    assert published[0].issues == (issue,)


def test_store_screenshot_uses_data_url_without_cloudinary(monkeypatch):
    monkeypatch.delenv("CLOUDINARY_URL", raising=False)

    stored_value = screenshots._store_screenshot(b"image-bytes", "image/jpeg")

    assert stored_value == "data:image/jpeg;base64,aW1hZ2UtYnl0ZXM="


def test_store_screenshot_uploads_to_cloudinary_when_configured(monkeypatch):
    monkeypatch.setenv("CLOUDINARY_URL", "cloudinary://key:secret@example")
    monkeypatch.setattr(
        screenshots,
        "_upload_screenshot_to_cloudinary",
        lambda image_bytes, mime_type: "https://res.cloudinary.com/example/image/upload/demo.jpg",
    )

    stored_value = screenshots._store_screenshot(b"image-bytes", "image/jpeg")

    assert stored_value == "https://res.cloudinary.com/example/image/upload/demo.jpg"


def test_store_screenshot_omits_value_when_cloudinary_upload_fails(monkeypatch):
    monkeypatch.setenv("CLOUDINARY_URL", "cloudinary://key:secret@example")
    monkeypatch.delenv("CLOUDINARY_SCREENSHOT_FALLBACK", raising=False)
    monkeypatch.setattr(screenshots, "_upload_screenshot_to_cloudinary", lambda *_args: None)

    stored_value = screenshots._store_screenshot(b"image-bytes", "image/jpeg")

    assert stored_value is None


def test_store_screenshot_can_fallback_to_data_url_when_cloudinary_upload_fails(monkeypatch):
    monkeypatch.setenv("CLOUDINARY_URL", "cloudinary://key:secret@example")
    monkeypatch.setenv("CLOUDINARY_SCREENSHOT_FALLBACK", "data_url")
    monkeypatch.setattr(screenshots, "_upload_screenshot_to_cloudinary", lambda *_args: None)

    stored_value = screenshots._store_screenshot(b"image-bytes", "image/jpeg")

    assert stored_value == "data:image/jpeg;base64,aW1hZ2UtYnl0ZXM="
