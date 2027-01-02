"""Scanner inputs, results, queue callbacks and exceptions."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from app.schemas.scan import ScanIssue, UnscannedPage


# These answers are temporary, although their codes start with 4.
_TEMPORARY_CLIENT_ERRORS = {408, 425, 429}


class ScanError(Exception):
    """A scan failure with a message for the user.

    ``retryable`` says whether another attempt could succeed. A missing page
    (404) will still be missing a second later; a timeout may be over.
    """

    def __init__(
        self, message: str, status_code: int = 400, *, retryable: bool | None = None
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.retryable = (
            status_code >= 500 or status_code in _TEMPORARY_CLIENT_ERRORS
            if retryable is None
            else retryable
        )


class ScanCancelled(Exception):
    """Raised when the user's cancellation request is observed between pages."""

    def __init__(self, message: str = "Scan was cancelled by the user.") -> None:
        super().__init__(message)
        self.message = message


@dataclass
class SourcePosition:
    line: int
    column: int


@dataclass
class ParsedPageData:
    html_lang: str | None = None
    html_position: SourcePosition | None = None
    html_source_hint: str | None = None
    title: str = ""
    images: list[dict[str, str]] = field(default_factory=list)
    links: list[dict[str, str]] = field(default_factory=list)
    heading_levels: list[dict[str, str]] = field(default_factory=list)
    ids: list[dict[str, str]] = field(default_factory=list)


@dataclass(frozen=True)
class ScanOptions:
    mode: str = "single"
    page_limit: int = 5
    crawl_depth: int = 3
    request_delay_ms: int = 250
    page_timeout_ms: int = 15000
    ignored_url_patterns: tuple[str, ...] = ()
    stay_within_domain: bool = True
    respect_robots_txt: bool = True
    skip_previously_scanned_pages: bool = True
    previously_scanned_urls: frozenset[str] = frozenset()
    run_browser_analysis_for_multi: bool = False
    wcag_standard: str = "wcag21aa"
    include_best_practices: bool = True


@dataclass(frozen=True)
class CrawlQueueState:
    current_page_url: str | None
    queued_page_urls: list[str]
    scanned_page_urls: list[str]
    skipped_page_urls: list[str]
    issues: tuple[ScanIssue, ...] = ()
    unscanned_pages: tuple[UnscannedPage, ...] = ()


@dataclass(frozen=True)
class CrawlQueueControl:
    publish: Callable[[CrawlQueueState], None] | None = None
    refresh: Callable[[], tuple[list[str], set[str]]] | None = None
    should_cancel: Callable[[], bool] | None = None


@dataclass
class PageScanResult:
    final_url: str
    page_data: ParsedPageData
    issues: list[ScanIssue]
