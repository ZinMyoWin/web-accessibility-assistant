"""Scanner checks that need a real Chromium, a real page and real timing.

The other scanner tests use fakes, so they cannot notice a screenshot that shows
the wrong thing or a page that waits too long. A tiny local website is started
here and scanned for real. The tests are skipped when Chromium is not installed.
"""

from __future__ import annotations

import base64
import struct
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.services.page_scanner import (
    BrowserSession,
    CrawlQueueControl,
    ScanOptions,
    scan_page,
)

HEAD = '<!DOCTYPE html><html lang="en"><head><title>Test site</title></head>'

PAGES = {
    "/elements": HEAD
    + """<body style="margin:0"><main><h1>Shop</h1>
      <div style="height:1500px">Tall banner</div>
      <div class="md:flex w-1/2">
        <button class="hover:bg-blue-500 p-[10px]"
          style="width:90px;height:36px;padding:0;border:0;background:#06c"></button>
        <img class="md:w-1/2" src="/a.png" width="120" height="60">
      </div>
      <p style="color:#bbb;background:#fff">Pale words</p>
      <img src="/hidden.png" style="display:none">
      <a class="icon" href="/cart" style="display:inline-block;width:40px;height:40px"></a>
      <noscript><img src="/pixel.gif" width="1" height="1"></noscript>
      </main></body></html>""",
    "/covered": HEAD
    + """<body style="margin:0;background:#fff"><main><h1>Covered</h1>
      <button style="width:100px;height:40px;border:0;background:#00f"></button></main>
      <div style="position:fixed;inset:0;background:#f00">Cookie wall</div></body></html>""",
    "/shadow": HEAD
    + """<body><main><h1>Widgets</h1><button></button><div id="host"></div></main>
      <script>document.getElementById("host").attachShadow({mode: "open"}).innerHTML =
        '<button style="width:70px;height:30px;padding:0;border:0"></button>'</script></body></html>""",
    "/busy": HEAD
    + """<body><main><h1>Busy</h1><p>Never stops talking to the server.</p></main>
      <script>setInterval(() => fetch("/poll"), 200)</script></body></html>""",
    "/late": HEAD
    + """<body><main><h1>Late</h1><div id="app"></div></main>
      <script>fetch("/slow-data").then(() => {
        document.getElementById("app").innerHTML = '<img src="/late.png">' })</script></body></html>""",
}


def _crawl_page(path: str) -> str:
    links = "".join(f'<a href="/crawl/{n}">Crawl page number {n}</a> ' for n in range(1, 7))
    return (
        HEAD
        + f"<body><main><h1>{path}</h1>{links}"
        + '<button style="width:80px;height:30px;padding:0;border:0"></button></main></body></html>'
    )


class _Site(BaseHTTPRequestHandler):
    hits: list[tuple[str, float]] = []

    def log_message(self, *args) -> None:
        pass

    def do_GET(self) -> None:
        path = self.path.split("?")[0]
        self.hits.append((path, time.monotonic()))
        if path == "/slow-data":
            time.sleep(0.9)
        if path.startswith("/crawl/"):
            time.sleep(0.2)
        body = PAGES.get(path) or (_crawl_page(path) if path.startswith("/crawl/") else None)
        status = 200 if body or path in {"/poll", "/slow-data"} else 404
        payload = (body or "ok").encode()
        self.send_response(status)
        # A strict security policy must not stop the scanner from working.
        self.send_header("Content-Security-Policy", "script-src 'unsafe-inline'")
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        try:
            self.wfile.write(payload)
        except OSError:
            pass


@pytest.fixture(scope="module")
def site():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Site)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.fixture(scope="module")
def browser():
    session = BrowserSession()
    if session._ensure_browser() is None:
        pytest.skip("Chromium is not installed (python -m playwright install chromium)")
    yield session
    session.close()


def _single(site: str, path: str, browser: BrowserSession):
    return scan_page(f"{site}{path}", ScanOptions(mode="single"), browser_session=browser)


def _crawl(site: str, browser: BrowserSession, control=None, **options):
    values = {
        "mode": "multi",
        "page_limit": 4,
        "crawl_depth": 2,
        "request_delay_ms": 0,
        "respect_robots_txt": False,
        "run_browser_analysis_for_multi": True,
        **options,
    }
    return scan_page(f"{site}/crawl/1", ScanOptions(**values), control, browser_session=browser)


def _image_size(data_url: str | None) -> tuple[int, int]:
    assert data_url, "expected a screenshot"
    data = base64.b64decode(data_url.split(",", 1)[1])
    index = 2
    while index < len(data):
        marker, length = data[index + 1], struct.unpack(">H", data[index + 2 : index + 4])[0]
        if 0xC0 <= marker <= 0xC3:
            height, width = struct.unpack(">HH", data[index + 5 : index + 9])
            return width, height
        index += 2 + length
    raise AssertionError("not a JPEG")


@pytest.fixture(scope="module")
def element_issues(site, browser):
    return _single(site, "/elements", browser).issues


def _find(issues, rule_id: str, text: str = ""):
    return next(i for i in issues if i.rule_id == rule_id and text in (i.source_hint or i.element))


def test_screenshot_shows_only_the_element_with_the_issue(element_issues):
    width, height = _image_size(_find(element_issues, "button-name").screenshot_data_url)
    assert 90 <= width <= 100 and 36 <= height <= 46

    # The class names "md:w-1/2" need escaping before they work as a CSS selector.
    width, height = _image_size(_find(element_issues, "image-alt", "/a.png").screenshot_data_url)
    assert 120 <= width <= 130 and 60 <= height <= 70


def test_text_screenshot_is_cropped_to_the_words(element_issues):
    # The paragraph box is as wide as the page, but the words are short.
    width, _ = _image_size(_find(element_issues, "color-contrast").screenshot_data_url)
    assert width < 150


def test_hidden_element_has_no_misleading_screenshot(element_issues):
    assert _find(element_issues, "image-alt", "/hidden.png").screenshot_data_url is None


def test_link_without_a_name_is_reported(element_issues):
    assert any(i.rule_id == "link-name" and "icon" in i.element for i in element_issues)


def test_noscript_content_is_not_reported(element_issues):
    assert not any("pixel.gif" in (i.source_hint or "") for i in element_issues)


def test_overlay_does_not_hide_the_element_in_its_screenshot(site, browser):
    issue = _find(_single(site, "/covered", browser).issues, "button-name")
    assert _image_size(issue.screenshot_data_url)[0] <= 110
    # A solid colour JPEG: compare it with a picture of the same blue button.
    context, page = browser.new_page()
    try:
        page.set_content(f'<img src="{issue.screenshot_data_url}">')
        page.wait_for_function("document.images[0].complete")
        red, _green, blue = page.evaluate(
            """() => { const image = document.images[0], c = document.createElement("canvas");
              c.width = image.width; c.height = image.height;
              const g = c.getContext("2d"); g.drawImage(image, 0, 0);
              return [...g.getImageData(c.width / 2, c.height / 2, 1, 1).data].slice(0, 3) }"""
        )
    finally:
        context.close()
    assert blue > 200 and red < 60


def test_shadow_dom_issue_does_not_discard_other_findings(site, browser):
    issues = _single(site, "/shadow", browser).issues
    buttons = [i for i in issues if i.rule_id == "button-name"]
    assert len(buttons) == 2
    shadow = next(i for i in buttons if "#host" in (i.dom_path or ""))
    assert _image_size(shadow.screenshot_data_url)[0] <= 80


def test_page_that_never_goes_quiet_does_not_use_the_full_wait(site, browser, monkeypatch):
    # A long limit makes the difference clear, also on a slow computer.
    monkeypatch.setenv("SCAN_RENDER_IDLE_TIMEOUT_MS", "8000")
    result = _single(site, "/busy", browser)
    assert result.timings["render_wait"] < 4000


def test_content_loaded_by_a_slow_request_is_still_checked(site, browser):
    issues = _single(site, "/late", browser).issues
    assert any(i.rule_id == "image-alt" for i in issues)


@pytest.mark.parametrize("open_pages", ["1", "2"])
def test_multi_page_scan_has_element_screenshots(site, browser, monkeypatch, open_pages):
    monkeypatch.setenv("SCAN_PAGE_CONCURRENCY", open_pages)
    result = _crawl(site, browser, page_limit=2)
    buttons = [i for i in result.issues if i.rule_id == "button-name"]
    assert len(buttons) == 2
    for issue in buttons:
        assert _image_size(issue.screenshot_data_url)[0] <= 90


def test_multi_page_scan_loads_the_next_page_early(site, browser, monkeypatch):
    monkeypatch.setenv("SCAN_PAGE_CONCURRENCY", "2")
    _Site.hits.clear()
    states = []
    control = CrawlQueueControl(publish=lambda state: states.append((state, time.monotonic())))
    result = _crawl(site, browser, control)
    assert result.scanned_page_urls == [f"{site}/crawl/{n}" for n in (1, 2, 3, 4)]
    requested = dict(reversed(_Site.hits))
    finished = next(at for state, at in states if len(state.scanned_page_urls) == 2)
    assert requested["/crawl/3"] < finished
    # Nothing beyond the page limit may be requested.
    assert "/crawl/5" not in requested


def test_page_removed_while_loading_early_is_not_scanned(site, browser, monkeypatch):
    monkeypatch.setenv("SCAN_PAGE_CONCURRENCY", "2")
    excluded: set[str] = set()

    def publish(state):
        if state.current_page_url == f"{site}/crawl/2":
            excluded.add(f"{site}/crawl/3")

    control = CrawlQueueControl(publish=publish, refresh=lambda: ([], excluded))
    result = _crawl(site, browser, control)
    assert result.scanned_page_urls == [f"{site}/crawl/{n}" for n in (1, 2, 4, 5)]


def test_requests_keep_the_configured_delay(site, browser):
    _Site.hits.clear()
    _crawl(site, browser, request_delay_ms=500, page_limit=3)
    times = [at for path, at in _Site.hits if path.startswith("/crawl/")]
    assert all(later - earlier >= 0.45 for earlier, later in zip(times, times[1:]))
