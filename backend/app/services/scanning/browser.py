"""Browser lifecycle, rendered analysis and raw-HTML fallback."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from html import escape
import ipaddress
import re
from time import monotonic
from typing import TYPE_CHECKING, Any

from app.schemas.scan import ScanIssue
from app.utils.url_utils import private_targets_allowed, validate_public_http_url
from app.services.scanning.types import (
    PageScanResult,
    ScanError,
    ScanOptions,
)
from app.services.scanning.settings import (
    DEFAULT_WCAG_STANDARD,
    render_idle_timeout_ms,
    render_quiet_ms,
    render_settle_ms,
)
from app.services.scanning.timing import (
    _measure_phase,
)
from app.services.scanning.html_checks import (
    _assign_issue_page_url,
    _build_issues,
    _mark_custom_issues,
    _parse_page_html,
)
from app.services.scanning.screenshots import (
    _attach_issue_screenshots,
)
import logging

if TYPE_CHECKING:
    from playwright.sync_api import Route


logger = logging.getLogger("app.services.page_scanner")


# Background ad bidding and analytics can inflate Chromium memory before axe runs.
_BACKGROUND_RESOURCE_DOMAINS = (
    "2mdn.net",
    "adnxs.com",
    "amazon-adsystem.com",
    "chartbeat.com",
    "chartbeat.net",
    "cxense.com",
    "doubleclick.net",
    "doubleverify.com",
    "googlesyndication.com",
    "id5-sync.com",
    "id5-tech.io",
    "imasdk.googleapis.com",
    "permutive.app",
    "prmutv.co",
    "scorecardresearch.com",
    "speedcurve.com",
    "the-ozone-project.com",
)
_BACKGROUND_RESOURCE_URL = re.compile(
    r"^https?://(?:[a-z0-9-]+\.)*(?:"
    + "|".join(map(re.escape, _BACKGROUND_RESOURCE_DOMAINS))
    + r")\.?(?=[:/?#]|$)",
    re.IGNORECASE,
)


# The scan may stop waiting when these kinds of requests are done. Pictures,
# fonts and open live connections do not add elements to the page.
_CONTENT_REQUEST_TYPES = frozenset({"document", "script", "stylesheet", "fetch", "xhr"})

# After an answer arrives, the page needs a moment to draw it.
_REQUEST_QUIET_SECONDS = 0.1

_LOAD_WAIT_MS = 1000
_QUIET_POLL_MS = 50


# Runs in the scanned page before its own scripts and notes the time of the
# last change. A page that loaded in a background tab is then already "quiet".
_TRACK_CHANGES_SCRIPT = """
(() => {
  if (window.top !== window) return
  const state = { changedAt: performance.now() }
  const note = () => { state.changedAt = performance.now() }
  Object.defineProperty(window, "__accessAuditChanges", { value: state, configurable: true })
  new MutationObserver(note).observe(document, {
    childList: true, subtree: true, characterData: true,
  })
  window.addEventListener("load", note, { once: true })
})()
"""

_PAGE_IS_QUIET_SCRIPT = """
([quietMs, needsLoad]) => {
  if (needsLoad && document.readyState !== "complete") return false
  const changedAt = window.__accessAuditChanges?.changedAt ?? 0
  return performance.now() - changedAt >= quietMs
}
"""


@dataclass
class OpenedPage:
    """A browser tab whose address was requested and that may still be loading."""

    url: str
    context: Any
    page: Any
    response: Any = None
    pending_requests: set = field(default_factory=set)
    last_request_ended_at: float = 0.0
    error: Exception | None = None

    def track_requests(self) -> None:
        self.page.on("request", self._request_started)
        self.page.on("requestfinished", self._request_ended)
        self.page.on("requestfailed", self._request_ended)

    def _request_started(self, request) -> None:
        if request.resource_type in _CONTENT_REQUEST_TYPES:
            self.pending_requests.add(request)

    def _request_ended(self, request) -> None:
        if request in self.pending_requests:
            self.pending_requests.discard(request)
            self.last_request_ended_at = monotonic()

    def requests_are_quiet(self) -> bool:
        return (
            not self.pending_requests
            and monotonic() - self.last_request_ended_at >= _REQUEST_QUIET_SECONDS
        )

    def close(self) -> None:
        if self.context is None:
            return
        try:
            self.context.close()
        except Exception:
            pass


class BrowserSession:
    """One Playwright Chromium browser shared by every page in a scan job.

    Launching Chromium costs one to three seconds, so per-page launches
    dominate multi-page crawl time. The browser starts lazily on first use,
    which also keeps scans that never reach browser analysis launch-free.
    """

    def __init__(self) -> None:
        self._playwright = None
        self._browser = None
        self._unavailable = False

    def warm_up(self) -> None:
        """Start the browser now, so that the first page does not wait for it."""
        self._ensure_browser()

    def new_page(self):
        """Return a fresh (context, page) pair, or None when Playwright is unavailable."""
        browser = self._ensure_browser()
        if browser is None:
            return None
        try:
            context = _new_browser_context(browser)
            page = context.new_page()
        except Exception:
            # The browser likely crashed; drop it so the next page relaunches.
            self.close()
            raise
        return context, page

    def _ensure_browser(self):
        if self._unavailable:
            return None
        if self._browser is None:
            try:
                from playwright.sync_api import sync_playwright
            except ImportError:
                self._unavailable = True
                return None
            try:
                self._playwright = sync_playwright().start()
                self._browser = self._playwright.chromium.launch(
                    headless=True,
                    args=[
                        "--disable-blink-features=AutomationControlled",
                        "--disable-dev-shm-usage",
                    ],
                )
            except Exception:
                self.close()
                self._unavailable = True
                return None
        return self._browser

    def close(self) -> None:
        try:
            if self._browser is not None:
                self._browser.close()
        except Exception:
            pass
        try:
            if self._playwright is not None:
                self._playwright.stop()
        except Exception:
            pass
        self._browser = None
        self._playwright = None

    def is_connected(self) -> bool:
        """Return Playwright's connection state (False when no browser is up)."""
        if self._browser is None:
            return False
        try:
            return bool(self._browser.is_connected())
        except Exception:
            return False

    def is_usable(self) -> bool:
        """Return True when this session can serve another page without relaunching.

        A session that has not launched its browser yet is usable (it launches
        lazily on first use); an unavailable or disconnected browser is not.
        """
        if self._unavailable:
            return False
        if self._browser is None:
            return True
        return self.is_connected()


def _validate_final_url(final_url: str) -> None:
    """Re-validate the URL a navigation or redirect actually landed on."""
    try:
        validate_public_http_url(final_url)
    except ValueError as exc:
        raise ScanError(f"Scan target is not allowed: {exc}") from exc


def _validate_server_address(response) -> None:
    """Reject a page that was really served from inside the private network.

    The name was checked before the visit, but a DNS server can answer with a
    different address the second time. This looks at the address that was used.
    """
    if response is None or private_targets_allowed():
        return
    try:
        address = (response.server_addr() or {}).get("ipAddress", "")
        is_public = ipaddress.ip_address(address.strip("[]")).is_global
    except Exception:
        return  # Not reported, for example behind a proxy.
    if not is_public:
        raise ScanError("Scan target is not allowed: it is on a private network address")


def _open_page(
    url: str,
    options: ScanOptions,
    session: BrowserSession,
    *,
    before_request: Callable[[], None] | None = None,
) -> OpenedPage | None:
    """Request a page in a new tab and return as soon as the server answers.

    The browser keeps loading it in the background, so a crawl can open the
    next page early and use the loading time to check the current one.
    ``before_request`` is called when the tab is ready, just before the request.
    """
    with _measure_phase("browser_setup"):
        page_handle = session.new_page()
    if page_handle is None:
        return None
    context, page = page_handle
    opened = OpenedPage(url=url, context=context, page=page)
    try:
        page.set_default_timeout(options.page_timeout_ms)
        opened.track_requests()
        if before_request is not None:
            before_request()
        with _measure_phase("goto"):
            opened.response = page.goto(
                url, wait_until="commit", timeout=options.page_timeout_ms
            )
    except BaseException:
        opened.close()
        raise
    return opened


def _scan_rendered_page(
    url: str,
    options: ScanOptions,
    *,
    capture_screenshots: bool,
    browser_session: BrowserSession | None = None,
    opened_page: OpenedPage | None = None,
) -> PageScanResult | None:
    try:
        from app.services.axe_scanner import merge_issues, run_axe_core
    except ImportError:
        merge_issues = None
        run_axe_core = None

    owned_session: BrowserSession | None = None
    session = browser_session
    if session is None:
        session = owned_session = BrowserSession()

    try:
        opened = opened_page or _open_page(url, options, session)
        if opened is None:
            return None
        if opened.error is not None:
            raise opened.error
        page, response = opened.page, opened.response
        try:
            _validate_server_address(response)
            if response and response.status >= 400:
                raise ScanError(
                    message=f"Failed to fetch URL. HTTP {response.status}",
                    status_code=response.status,
                )

            with _measure_phase("goto"):
                page.wait_for_load_state("domcontentloaded", timeout=options.page_timeout_ms)
            with _measure_phase("render_wait"):
                _wait_for_rendered_content(opened, options.page_timeout_ms)
            with _measure_phase("page_content"):
                html = page.content()
                final_url = page.url
            _validate_final_url(final_url)
            with _measure_phase("parse"):
                page_data = _parse_page_html(html)
            with _measure_phase("custom_checks"):
                custom_issues = _build_issues(page_data)

            if run_axe_core is not None and merge_issues is not None:
                try:
                    with _measure_phase("axe"):
                        axe_issues = run_axe_core(
                            page,
                            wcag_standard=options.wcag_standard,
                            include_best_practices=options.include_best_practices,
                        )
                    with _measure_phase("merge"):
                        issues = merge_issues(custom_issues, axe_issues)
                except Exception:
                    logger.warning(
                        "axe-core analysis failed; continuing with custom issues only",
                        exc_info=True,
                    )
                    issues = _mark_custom_issues(custom_issues)
            else:
                issues = _mark_custom_issues(custom_issues)

            if capture_screenshots:
                with _measure_phase("screenshots"):
                    _attach_issue_screenshots(page, issues)

            _assign_issue_page_url(issues, final_url)
            return PageScanResult(
                final_url=final_url,
                page_data=page_data,
                issues=issues,
            )
        finally:
            opened.close()
    except ScanError:
        raise
    except Exception:
        logger.warning(
            "rendered page analysis failed; falling back to raw HTML", exc_info=True
        )
        return None
    finally:
        if owned_session is not None:
            owned_session.close()


def _run_playwright_analysis(
    url: str,
    html: str,
    custom_issues: list[ScanIssue],
    *,
    page_timeout_ms: int,
    capture_screenshots: bool,
    browser_session: BrowserSession | None = None,
    wcag_standard: str = DEFAULT_WCAG_STANDARD,
    include_best_practices: bool = True,
) -> list[ScanIssue]:
    """Run axe-core analysis and capture screenshots in a single Playwright session.

    This is the raw-HTML fallback path used when real browser navigation is
    unavailable: the fetched HTML is loaded with ``set_content`` (scripts
    stripped) and axe-core still runs against it.
    """
    try:
        from app.services.axe_scanner import merge_issues, run_axe_core
    except ImportError:
        return _mark_custom_issues(custom_issues)

    owned_session: BrowserSession | None = None
    session = browser_session
    if session is None:
        session = owned_session = BrowserSession()

    try:
        with _measure_phase("browser_setup"):
            page_handle = session.new_page()
        if page_handle is None:
            return _mark_custom_issues(custom_issues)
        context, page = page_handle
        try:
            page.set_default_timeout(page_timeout_ms)
            with _measure_phase("page_content"):
                page.set_content(
                    _prepare_html_for_screenshot(html, url),
                    wait_until="domcontentloaded",
                )
                _wait_for_static_content(page)

            # Run axe-core analysis and merge with custom issues. A failure here
            # must leave the scan usable, but it is logged so real defects are
            # not silently swallowed.
            try:
                with _measure_phase("axe"):
                    axe_issues = run_axe_core(
                        page,
                        wcag_standard=wcag_standard,
                        include_best_practices=include_best_practices,
                    )
                with _measure_phase("merge"):
                    all_issues = merge_issues(custom_issues, axe_issues)
            except Exception:
                logger.warning(
                    "axe-core analysis failed on the raw-HTML fallback path; "
                    "continuing with custom issues only",
                    exc_info=True,
                )
                all_issues = _mark_custom_issues(custom_issues)

            if capture_screenshots:
                with _measure_phase("screenshots"):
                    _attach_issue_screenshots(page, all_issues)

            return all_issues
        finally:
            try:
                context.close()
            except Exception:
                pass
    except Exception:
        logger.warning(
            "raw-HTML Playwright fallback failed; continuing with custom issues only",
            exc_info=True,
        )
        return _mark_custom_issues(custom_issues)
    finally:
        if owned_session is not None:
            owned_session.close()


def _new_browser_context(browser):
    context = browser.new_context(
        viewport={"width": 1440, "height": 960},
        locale="en-US",
        color_scheme="light",
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/133.0.0.0 Safari/537.36"
        ),
    )
    context.route(_BACKGROUND_RESOURCE_URL, _handle_background_request)
    context.add_init_script(_TRACK_CHANGES_SCRIPT)
    return context


def _handle_background_request(route: Route) -> None:
    from playwright.sync_api import Error

    request = route.request
    try:
        frame = request.frame
    except Error:
        # Initial navigations may arrive before Playwright exposes their frame.
        if request.is_navigation_request():
            route.fallback()
        else:
            route.abort("blockedbyclient")
        return

    if (
        (request.is_navigation_request() and frame.parent_frame is None)
        or _BACKGROUND_RESOURCE_URL.match(frame.page.url)
    ):
        route.fallback()
        return
    route.abort("blockedbyclient")


def _wait_for_rendered_content(opened: OpenedPage, page_timeout_ms: int) -> None:
    """Wait until the page has finished building itself, and no longer.

    The page is ready when it has loaded, no element was added for a short time
    (``SCAN_RENDER_QUIET_MS``) and no request for content is still running. Chat
    and analytics tools never stop sending small requests. Those end quickly, so
    they do not hold up the scan. ``SCAN_RENDER_IDLE_TIMEOUT_MS`` still limits
    the wait for a page that never becomes quiet.
    """
    page = opened.page
    quiet_timeout_ms = render_idle_timeout_ms()
    if page_timeout_ms > 0:
        quiet_timeout_ms = min(quiet_timeout_ms, page_timeout_ms)
    started_at = monotonic()
    load_deadline = started_at + _LOAD_WAIT_MS / 1000
    deadline = load_deadline + quiet_timeout_ms / 1000

    while (now := monotonic()) < deadline:
        try:
            is_quiet = page.evaluate(
                _PAGE_IS_QUIET_SCRIPT, [render_quiet_ms(), now < load_deadline]
            )
        except Exception:
            is_quiet = False  # The page is moving to another address.
        if is_quiet and opened.requests_are_quiet():
            break
        page.wait_for_timeout(_QUIET_POLL_MS)

    settle_ms = render_settle_ms()
    if settle_ms > 0:
        page.wait_for_timeout(settle_ms)


def _wait_for_static_content(page) -> None:
    """Give set_content pages a short window to finish loading subresources.

    Scripts are stripped before set_content, so only images and styles are
    pending; waiting on the load state is faster and more accurate than a
    long fixed delay.
    """
    try:
        page.wait_for_load_state("load", timeout=2000)
    except Exception:
        pass
    page.wait_for_timeout(200)


def _prepare_html_for_screenshot(html: str, base_url: str) -> str:
    sanitized_html = re.sub(
        r"<script\b[^>]*>.*?</script>",
        "",
        html,
        flags=re.IGNORECASE | re.DOTALL,
    )

    base_tag = f'<base href="{escape(base_url, quote=True)}">'
    helper_style = (
        "<style>"
        "html,body{background:#fff !important;}"
        "body{margin:0 auto;max-width:1440px;}"
        "iframe{display:none !important;}"
        "</style>"
    )

    if re.search(r"<head\b[^>]*>", sanitized_html, flags=re.IGNORECASE):
        return re.sub(
            r"(<head\b[^>]*>)",
            r"\1" + base_tag + helper_style,
            sanitized_html,
            count=1,
            flags=re.IGNORECASE,
        )

    if re.search(r"<html\b[^>]*>", sanitized_html, flags=re.IGNORECASE):
        return re.sub(
            r"(<html\b[^>]*>)",
            r"\1<head>" + base_tag + helper_style + "</head>",
            sanitized_html,
            count=1,
            flags=re.IGNORECASE,
        )

    return (
        "<!DOCTYPE html><html><head>"
        + base_tag
        + helper_style
        + "</head><body>"
        + sanitized_html
        + "</body></html>"
    )
