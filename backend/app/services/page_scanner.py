"""Scan orchestration and crawl lifecycle; helpers live in services.scanning."""

from __future__ import annotations

from datetime import UTC, datetime
from http.client import HTTPException
import logging
import socket
from time import monotonic as _monotonic
from time import perf_counter, sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request
from urllib.robotparser import RobotFileParser

from app.schemas.scan import ScanIssue, ScanPageResponse, ScanSummary, UnscannedPage
from app.utils.url_utils import open_scan_url, validate_public_http_url
from app.services.scanning.types import (
    CrawlQueueControl,
    CrawlQueueState,
    PageScanResult,
    ParsedPageData,
    ScanCancelled,
    ScanError,
    ScanOptions,
    SourcePosition,
)
from app.services.scanning.settings import (
    DEFAULT_MAX_SCAN_SECONDS,
    DEFAULT_MAX_SCREENSHOTS,
    DEFAULT_RENDER_IDLE_TIMEOUT_MS,
    DEFAULT_RENDER_SETTLE_MS,
    DEFAULT_WCAG_STANDARD,
    _ENV_FALSE_VALUES,
    _get_env_float,
    _get_env_int,
    max_scan_seconds,
    max_screenshots_per_page,
    page_concurrency,
    render_idle_timeout_ms,
    render_settle_ms,
)
from app.services.scanning.timing import (
    PhaseTimer,
    _active_timer,
    _count_scanned_page,
    _measure_phase,
)
from app.services.scanning.html_checks import (
    AccessibilityHTMLParser,
    PATH_NOISE_TAGS,
    VAGUE_LINK_TEXT,
    VOID_ELEMENTS,
    _assign_issue_page_url,
    _build_dom_path,
    _build_image_preview,
    _build_issues,
    _build_source_hint,
    _build_tag_descriptor,
    _descriptor_tag,
    _mark_custom_issues,
    _parse_page_html,
    _shorten_value,
)
from app.services.scanning.browser import (
    BrowserSession,
    OpenedPage,
    _new_browser_context,
    _open_page,
    _prepare_html_for_screenshot,
    _run_playwright_analysis,
    _scan_rendered_page,
    _validate_final_url,
    _wait_for_rendered_content,
    _wait_for_static_content,
)
from app.services.scanning.screenshots import (
    _attach_issue_screenshots,
    _build_issue_selector,
    _capture_screenshot_bytes,
    _cloudinary_data_url_fallback_enabled,
    _store_screenshot,
    _store_screenshots_concurrently,
    _to_data_url,
    _upload_screenshot_to_cloudinary,
)
from app.services.scanning.crawl_urls import (
    SKIPPED_CRAWL_EXTENSIONS,
    _build_next_page_queue,
    _has_skipped_crawl_extension,
    _is_allowed_by_robots,
    _is_same_host,
    _matches_ignored_pattern,
    _normalize_discovered_url,
    _normalize_url,
)


logger = logging.getLogger(__name__)

MAX_PAGE_BYTES = 20 * 1024 * 1024


def scan_page(
    url: str,
    options: ScanOptions | None = None,
    queue_control: CrawlQueueControl | None = None,
    *,
    browser_session: BrowserSession | None = None,
) -> ScanPageResponse:
    """Scan a single page or crawl multiple pages.

    Pass ``browser_session`` to reuse a caller-owned Playwright browser across
    scan jobs; that session is left open so the caller controls its lifecycle.
    When omitted, a session is created and closed for this scan only.
    """
    validate_public_http_url(url)
    resolved_options = options or ScanOptions(mode="single", page_limit=1, crawl_depth=1)

    timer = PhaseTimer()
    timer_token = _active_timer.set(timer)
    session = browser_session if browser_session is not None else BrowserSession()
    owns_session = browser_session is None
    started_at = perf_counter()
    try:
        if resolved_options.mode == "multi":
            response = _scan_multiple_pages(
                url,
                resolved_options,
                queue_control,
                browser_session=session,
            )
        else:
            response = _scan_single_page(
                url,
                resolved_options,
                queue_control,
                browser_session=session,
            )
    finally:
        if owns_session:
            with _measure_phase("session_teardown"):
                session.close()
        _active_timer.reset(timer_token)

    timer.add("total", (perf_counter() - started_at) * 1000)
    _attach_timings(response, timer)
    return response


def _attach_timings(response: ScanPageResponse, timer: PhaseTimer) -> bool:
    """Attach phase timings when the response schema exposes the optional field.

    The field is owned by another layer and may not exist in every checkout, so
    this stays defensive instead of assuming the schema version.
    """
    model_fields = getattr(type(response), "model_fields", {})
    if "timings" not in model_fields:
        return False
    try:
        response.timings = timer.snapshot()
    except (AttributeError, TypeError, ValueError):
        return False
    return True


def _cancel_requested(queue_control: CrawlQueueControl | None) -> bool:
    if queue_control is None or queue_control.should_cancel is None:
        return False
    return bool(queue_control.should_cancel())


def _raise_if_cancelled(queue_control: CrawlQueueControl | None) -> None:
    if _cancel_requested(queue_control):
        raise ScanCancelled()


def _scan_single_page(
    url: str,
    options: ScanOptions,
    queue_control: CrawlQueueControl | None = None,
    *,
    browser_session: BrowserSession | None = None,
) -> ScanPageResponse:
    _raise_if_cancelled(queue_control)
    page_result = _scan_one_page(
        url,
        options,
        run_browser_analysis=True,
        capture_screenshots=True,
        browser_session=browser_session,
    )
    summary = _build_summary(page_result.issues)

    return ScanPageResponse(
        url=page_result.final_url,
        scanned_at=datetime.now(UTC).isoformat(),
        mode="single",
        pages_scanned=1,
        pages_skipped=0,
        scanned_page_urls=[page_result.final_url],
        skipped_page_urls=[],
        summary=summary,
        issues=page_result.issues,
    )


class _RequestPacer:
    """Keep the user's pause between two page requests.

    The time is counted from the previous request, so the scanner can check a
    page during the pause and does not have to sleep first.
    """

    def __init__(self, delay_ms: int) -> None:
        self._delay_seconds = max(delay_ms, 0) / 1000
        self._last_request_at: float | None = None

    def request_starts(self) -> None:
        if self._last_request_at is not None:
            remaining = self._last_request_at + self._delay_seconds - perf_counter()
            if remaining > 0:
                sleep(remaining)
        self.request_sent()

    def request_sent(self) -> None:
        """Count the next pause from now, when the request has certainly left."""
        self._last_request_at = perf_counter()


class _PagePreloader:
    """Open the next pages of a crawl while the current page is checked."""

    def __init__(
        self,
        options: ScanOptions,
        browser_session: BrowserSession | None,
        pacer: _RequestPacer,
    ) -> None:
        self._enabled = (
            options.run_browser_analysis_for_multi and browser_session is not None
        )
        self._extra_tabs = page_concurrency() - 1 if self._enabled else 0
        self._options = options
        self._session = browser_session
        self._pacer = pacer
        self._opened: dict[str, OpenedPage] = {}

    @property
    def extra_tabs(self) -> int:
        return self._extra_tabs

    def take(self, url: str) -> OpenedPage | None:
        """Return the tab for this page, opening it now if that did not happen yet.

        Returns None when there is no browser; the page is then downloaded by
        the normal single-page code.
        """
        if self._enabled and url not in self._opened:
            self._open(url)
        opened = self._opened.pop(url, None)
        if opened is None:
            self._pacer.request_starts()
        return opened

    def preload(self, urls: list[str]) -> None:
        """Open these pages and close early tabs that are no longer next."""
        for url in [url for url in self._opened if url not in urls]:
            self._opened.pop(url).close()
        for url in urls:
            if url not in self._opened:
                self._open(url)

    def _open(self, url: str) -> None:
        try:
            # Opening a tab can be slow or fast. Pause after it, so that this
            # difference does not shorten the time between two requests.
            opened = _open_page(
                url,
                self._options,
                self._session,
                before_request=self._pacer.request_starts,
            )
        except Exception as exc:
            # The page is handled, with this error, when it is its turn.
            opened = OpenedPage(url=url, context=None, page=None, error=exc)
        if opened is not None:
            self._pacer.request_sent()
            self._opened[url] = opened

    def close(self) -> None:
        self.preload([])


def _scan_multiple_pages(
    url: str,
    options: ScanOptions,
    queue_control: CrawlQueueControl | None = None,
    *,
    browser_session: BrowserSession | None = None,
) -> ScanPageResponse:
    pacer = _RequestPacer(options.request_delay_ms)
    preloader = _PagePreloader(options, browser_session, pacer)
    try:
        return _crawl_pages(
            url, options, queue_control, browser_session, preloader
        )
    finally:
        preloader.close()


def _max_dropped_pages(page_limit: int) -> int:
    """How many pages a crawl may load and throw away before it stops.

    A dropped page is a repeat or belongs to another website. It is not counted
    in page_limit, but it costs a full page load.
    """
    return max(10, 2 * page_limit)


def _crawl_pages(
    url: str,
    options: ScanOptions,
    queue_control: CrawlQueueControl | None,
    browser_session: BrowserSession | None,
    preloader: _PagePreloader,
) -> ScanPageResponse:
    budget_started_at = _monotonic()
    time_budget_seconds = max_scan_seconds()
    _publish_queue_state(
        queue_control,
        current_page_url=url,
        queued_pages=[],
        scanned_pages=[],
        skipped_urls=set(),
    )
    _raise_if_cancelled(queue_control)
    opened_root = preloader.take(url)
    root_result = _scan_one_page(
        url,
        options,
        run_browser_analysis=options.run_browser_analysis_for_multi,
        capture_screenshots=options.run_browser_analysis_for_multi,
        browser_session=browser_session,
        **({"opened_page": opened_root} if opened_root is not None else {}),
    )
    scanned_pages = [root_result]
    queued_pages: list[tuple[str, int]] = []
    visited_urls = {
        _normalize_url(url),
        _normalize_url(root_result.final_url),
    }
    robots_cache: dict[str, RobotFileParser | None] = {}
    root_host = urlparse(root_result.final_url).hostname
    skipped_urls: set[str] = set()
    dropped_pages = 0
    # Why a page that was found is missing from the results.
    unscanned: dict[str, str] = {}

    def publish_progress(current_page_url: str | None) -> None:
        _publish_queue_state(
            queue_control,
            current_page_url=current_page_url,
            queued_pages=queued_pages,
            scanned_pages=scanned_pages,
            skipped_urls=skipped_urls,
            unscanned=unscanned,
        )

    if options.crawl_depth > 1:
        next_queue, _ = _build_next_page_queue(
            page_data=root_result.page_data,
            base_url=root_result.final_url,
            next_depth=1,
            root_host=root_host,
            visited_urls=visited_urls,
            skipped_urls=skipped_urls,
            options=options,
        )
        queued_pages.extend(next_queue)
        queued_pages = _apply_queue_control(queued_pages, queue_control)
    publish_progress(None)

    while queued_pages and len(scanned_pages) < options.page_limit:
        _raise_if_cancelled(queue_control)
        if (
            time_budget_seconds > 0
            and (_monotonic() - budget_started_at) > time_budget_seconds
        ):
            # Keep what is finished. Starting again would hit the same limit.
            logger.warning(
                "scan of %s reached the %.0f second limit; finishing with %s page(s)",
                url, time_budget_seconds, len(scanned_pages),
            )
            break
        queued_pages = _apply_queue_control(queued_pages, queue_control)
        if not queued_pages:
            break

        candidate_url, depth = queued_pages.pop(0)
        normalized_candidate = _normalize_url(candidate_url)
        if normalized_candidate in visited_urls:
            continue

        publish_progress(candidate_url)

        if options.respect_robots_txt and not _is_allowed_by_robots(candidate_url, robots_cache):
            visited_urls.add(normalized_candidate)
            unscanned[candidate_url] = "Blocked by the website's robots.txt file"
            continue

        opened_page = preloader.take(candidate_url)
        early_page = {"opened_page": opened_page} if opened_page is not None else {}

        preloader.preload(
            _pages_to_preload(
                queued_pages,
                visited_urls | {normalized_candidate},
                robots_cache,
                options,
                limit=min(
                    preloader.extra_tabs, options.page_limit - len(scanned_pages) - 1
                ),
            )
        )

        try:
            page_result = _scan_one_page(
                candidate_url,
                options,
                run_browser_analysis=options.run_browser_analysis_for_multi,
                capture_screenshots=options.run_browser_analysis_for_multi,
                browser_session=browser_session,
                **early_page,
            )
        except ScanError as exc:
            visited_urls.add(normalized_candidate)
            unscanned[candidate_url] = (
                "Page not found (404)" if exc.status_code == 404 else exc.message
            )
            publish_progress(None)
            continue

        visited_urls.add(normalized_candidate)
        normalized_final = _normalize_url(page_result.final_url)
        visited_urls.add(normalized_final)
        # A link can redirect to a page we already have. Compare with scanned
        # pages only: visited_urls also holds addresses that failed or are blocked.
        is_repeat = any(
            _normalize_url(page.final_url) == normalized_final for page in scanned_pages
        )
        # It can also redirect to another website. The check of the link itself
        # does not see that, because only loading the page shows where it ends.
        left_website = (
            options.stay_within_domain
            and root_host is not None
            and not _is_same_host(page_result.final_url, root_host)
        )
        if is_repeat or left_website:
            if left_website:
                unscanned[candidate_url] = "The link leads to another website"
            # Clear the current page, or the screen keeps showing the dropped link.
            publish_progress(None)
            dropped_pages += 1
            if dropped_pages >= _max_dropped_pages(options.page_limit):
                logger.warning(
                    "scan of %s dropped %s loaded pages; finishing with %s page(s)",
                    url, dropped_pages, len(scanned_pages),
                )
                break
            continue
        scanned_pages.append(page_result)
        publish_progress(None)

        if depth + 1 >= options.crawl_depth or len(scanned_pages) >= options.page_limit:
            continue

        next_queue, _ = _build_next_page_queue(
            page_data=page_result.page_data,
            base_url=page_result.final_url,
            next_depth=depth + 1,
            root_host=root_host,
            visited_urls=visited_urls,
            skipped_urls=skipped_urls,
            options=options,
        )
        queued_pages.extend(next_queue)
        queued_pages = _apply_queue_control(queued_pages, queue_control)
        publish_progress(None)

    all_issues = [issue for page in scanned_pages for issue in page.issues]
    summary = _build_summary(all_issues)

    return ScanPageResponse(
        url=root_result.final_url,
        scanned_at=datetime.now(UTC).isoformat(),
        mode="multi",
        pages_scanned=len(scanned_pages),
        pages_skipped=len(skipped_urls),
        scanned_page_urls=[page.final_url for page in scanned_pages],
        skipped_page_urls=sorted(skipped_urls),
        unscanned_pages=_unscanned_pages(unscanned, scanned_pages),
        queued_page_urls=[],
        current_page_url=None,
        summary=summary,
        issues=all_issues,
    )


def _unscanned_pages(
    unscanned: dict[str, str], scanned_pages: list[PageScanResult]
) -> list[UnscannedPage]:
    """List the pages without a result.

    An address that failed can still be scanned later, through a link that
    redirects to it. Then it is not missing anymore.
    """
    scanned_urls = {_normalize_url(page.final_url) for page in scanned_pages}
    return [
        UnscannedPage(url=url, reason=reason)
        for url, reason in unscanned.items()
        if _normalize_url(url) not in scanned_urls
    ]


def _pages_to_preload(
    queued_pages: list[tuple[str, int]],
    visited_urls: set[str],
    robots_cache: dict[str, RobotFileParser | None],
    options: ScanOptions,
    *,
    limit: int,
) -> list[str]:
    urls: list[str] = []
    for url, _depth in queued_pages:
        if len(urls) >= limit:
            break
        if _normalize_url(url) in visited_urls or url in urls:
            continue
        if options.respect_robots_txt and not _is_allowed_by_robots(url, robots_cache):
            continue
        urls.append(url)
    return urls


def _publish_queue_state(
    queue_control: CrawlQueueControl | None,
    *,
    current_page_url: str | None,
    queued_pages: list[tuple[str, int]],
    scanned_pages: list[PageScanResult],
    skipped_urls: set[str],
    unscanned: dict[str, str] | None = None,
) -> None:
    if queue_control is None or queue_control.publish is None:
        return
    queue_control.publish(
        CrawlQueueState(
            current_page_url=current_page_url,
            queued_page_urls=[url for url, _depth in queued_pages],
            scanned_page_urls=[page.final_url for page in scanned_pages],
            skipped_page_urls=sorted(skipped_urls),
            issues=tuple(issue for page in scanned_pages for issue in page.issues),
            unscanned_pages=tuple(_unscanned_pages(unscanned or {}, scanned_pages)),
        )
    )


def _apply_queue_control(
    queued_pages: list[tuple[str, int]],
    queue_control: CrawlQueueControl | None,
) -> list[tuple[str, int]]:
    if queue_control is None or queue_control.refresh is None:
        return queued_pages

    requested_order, excluded_urls = queue_control.refresh()
    excluded_normalized = {_normalize_url(url) for url in excluded_urls}
    filtered_pages = [
        (url, depth)
        for url, depth in queued_pages
        if _normalize_url(url) not in excluded_normalized
    ]

    if not requested_order:
        return filtered_pages

    order_index = {_normalize_url(url): index for index, url in enumerate(requested_order)}
    return sorted(
        filtered_pages,
        key=lambda item: order_index.get(_normalize_url(item[0]), len(order_index)),
    )


def _scan_one_page(
    url: str,
    options: ScanOptions,
    *,
    run_browser_analysis: bool,
    capture_screenshots: bool,
    browser_session: BrowserSession | None = None,
    opened_page: OpenedPage | None = None,
) -> PageScanResult:
    if run_browser_analysis:
        early_page = {"opened_page": opened_page} if opened_page is not None else {}
        rendered_result = _scan_rendered_page(
            url,
            options,
            capture_screenshots=capture_screenshots,
            browser_session=browser_session,
            **early_page,
        )
        if rendered_result is not None:
            _count_scanned_page()
            return rendered_result

    try:
        with _measure_phase("fetch_html"):
            html, final_url = _fetch_page_html(
                url, timeout_seconds=_timeout_seconds(options.page_timeout_ms)
            )
    except HTTPError as exc:
        raise ScanError(
            message=f"Failed to fetch URL. HTTP {exc.code}",
            status_code=exc.code,
        ) from exc
    except URLError as exc:
        if isinstance(exc.reason, TimeoutError):
            raise ScanError(
                "Request timed out while fetching URL", status_code=504
            ) from exc
        raise ScanError(
            message=f"Failed to fetch URL: {exc.reason}",
            status_code=502,
            # A server name that does not exist will not exist a second later.
            # EAI_AGAIN means that the DNS server itself had a short problem.
            retryable=not isinstance(exc.reason, socket.gaierror)
            or exc.reason.errno == socket.EAI_AGAIN,
        ) from exc
    except TimeoutError as exc:
        raise ScanError("Request timed out while fetching URL", status_code=504) from exc
    except (OSError, HTTPException) as exc:
        raise ScanError("The website closed the connection.", status_code=502) from exc
    except ValueError as exc:
        raise ScanError(f"Scan target is not allowed: {exc}") from exc

    _validate_final_url(final_url)
    with _measure_phase("parse"):
        page_data = _parse_page_html(html)
    with _measure_phase("custom_checks"):
        custom_issues = _build_issues(page_data)
    if run_browser_analysis:
        issues = _run_playwright_analysis(
            final_url,
            html,
            custom_issues,
            page_timeout_ms=options.page_timeout_ms,
            capture_screenshots=capture_screenshots,
            browser_session=browser_session,
            wcag_standard=options.wcag_standard,
            include_best_practices=options.include_best_practices,
        )
    else:
        issues = custom_issues
    _assign_issue_page_url(issues, final_url)
    _count_scanned_page()
    return PageScanResult(final_url=final_url, page_data=page_data, issues=issues)


def _fetch_page_html(url: str, timeout_seconds: float) -> tuple[str, str]:
    request = Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (compatible; WebAccessibilityAssistant/0.1; +https://example.com)"
            )
        },
    )
    with open_scan_url(request, timeout=timeout_seconds) as response:
        payload = response.read(MAX_PAGE_BYTES)
        content_type = response.headers.get("Content-Type", "")
        charset = "utf-8"
        if "charset=" in content_type:
            charset = content_type.split("charset=", maxsplit=1)[-1].split(";")[0].strip()
        try:
            html = payload.decode(charset or "utf-8", errors="replace")
        except LookupError:  # The website named a text encoding that does not exist.
            html = payload.decode("utf-8", errors="replace")
        return html, response.geturl()


def _build_summary(issues: list[ScanIssue]) -> ScanSummary:
    high = sum(issue.severity == "high" for issue in issues)
    medium = sum(issue.severity == "medium" for issue in issues)
    low = sum(issue.severity == "low" for issue in issues)

    return ScanSummary(
        total_issues=len(issues),
        high=high,
        medium=medium,
        low=low,
    )


def _timeout_seconds(page_timeout_ms: int) -> float:
    return max(page_timeout_ms / 1000, 1.0)
