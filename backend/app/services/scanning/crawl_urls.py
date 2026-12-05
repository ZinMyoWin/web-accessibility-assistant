"""Link discovery, URL filtering and robots policy."""

from __future__ import annotations

from fnmatch import fnmatch
from urllib.parse import urldefrag, urljoin, urlparse
from urllib.request import urlopen
from urllib.robotparser import RobotFileParser

from app.utils.url_utils import validate_public_http_url
from app.services.scanning.types import (
    ParsedPageData,
    ScanOptions,
)


SKIPPED_CRAWL_EXTENSIONS = {
    ".7z",
    ".avi",
    ".css",
    ".csv",
    ".doc",
    ".docx",
    ".gif",
    ".gz",
    ".ico",
    ".jpeg",
    ".jpg",
    ".js",
    ".json",
    ".mov",
    ".mp3",
    ".mp4",
    ".pdf",
    ".png",
    ".svg",
    ".webp",
    ".xls",
    ".xlsx",
    ".zip",
}


def _build_next_page_queue(
    *,
    page_data: ParsedPageData,
    base_url: str,
    next_depth: int,
    root_host: str | None,
    visited_urls: set[str],
    skipped_urls: set[str],
    options: ScanOptions,
) -> tuple[list[tuple[str, int]], int]:
    queued: list[tuple[str, int]] = []
    skipped_before = len(skipped_urls)

    for link in page_data.links:
        normalized = _normalize_discovered_url(base_url, link.get("href", ""))
        if not normalized:
            continue
        if normalized in visited_urls:
            continue
        if _matches_ignored_pattern(normalized, options.ignored_url_patterns):
            continue
        if options.stay_within_domain and root_host and not _is_same_host(normalized, root_host):
            continue
        if (
            options.skip_previously_scanned_pages
            and root_host
            and _is_same_host(normalized, root_host)
            and normalized in options.previously_scanned_urls
        ):
            skipped_urls.add(normalized)
            continue
        queued.append((normalized, next_depth))

    return queued, len(skipped_urls) - skipped_before


def _normalize_discovered_url(base_url: str, href: str) -> str | None:
    trimmed_href = href.strip()
    if not trimmed_href:
        return None
    if trimmed_href.startswith(("mailto:", "tel:", "javascript:")):
        return None

    absolute_url = urljoin(base_url, trimmed_href)
    absolute_url, _ = urldefrag(absolute_url)
    if not absolute_url.startswith(("http://", "https://")):
        return None

    if _has_skipped_crawl_extension(absolute_url):
        return None

    try:
        validate_public_http_url(absolute_url)
    except ValueError:
        return None

    return _normalize_url(absolute_url)


def _normalize_url(url: str) -> str:
    normalized, _ = urldefrag(url.strip())
    parsed = urlparse(normalized)
    path = parsed.path.rstrip("/")
    if not path:
        path = "/"
    rebuilt = parsed._replace(
        scheme=parsed.scheme.lower(),
        netloc=parsed.netloc.lower(),
        path=path,
        fragment="",
    )
    normalized_url = rebuilt.geturl()
    return normalized_url.rstrip("/") or normalized_url


def _matches_ignored_pattern(url: str, patterns: tuple[str, ...]) -> bool:
    parsed = urlparse(url)
    candidates = [url, parsed.path or "/"]

    for raw_pattern in patterns:
        pattern = raw_pattern.strip()
        if not pattern:
            continue

        if any(token in pattern for token in "*?[]"):
            if any(fnmatch(candidate, pattern) for candidate in candidates):
                return True
            continue

        if any(pattern in candidate for candidate in candidates):
            return True

    return False


def _is_same_host(url: str, host: str) -> bool:
    return (urlparse(url).hostname or "").lower() == host.lower()


def _has_skipped_crawl_extension(url: str) -> bool:
    path = urlparse(url).path.lower()
    return any(path.endswith(extension) for extension in SKIPPED_CRAWL_EXTENSIONS)


def _is_allowed_by_robots(
    url: str, robots_cache: dict[str, RobotFileParser | None]
) -> bool:
    parsed = urlparse(url)
    origin = f"{parsed.scheme}://{parsed.netloc}"

    if origin not in robots_cache:
        robots_url = f"{origin}/robots.txt"
        parser = RobotFileParser()
        parser.set_url(robots_url)
        try:
            with urlopen(robots_url, timeout=3) as response:
                lines = response.read().decode("utf-8", errors="replace").splitlines()
            parser.parse(lines)
            robots_cache[origin] = parser
        except Exception:
            robots_cache[origin] = None

    parser = robots_cache[origin]
    return True if parser is None else parser.can_fetch("*", url)
