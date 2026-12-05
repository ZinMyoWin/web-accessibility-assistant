"""URL identity used by saved scan history and persisted queues."""

from __future__ import annotations

from urllib.parse import urldefrag, urlparse


def _normalized_host(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""


def _normalize_crawl_memory_url(url: str) -> str:
    normalized, _ = urldefrag(url.strip())
    parsed = urlparse(normalized)
    scheme = parsed.scheme.lower()
    netloc = parsed.netloc.lower()
    path = parsed.path.rstrip("/")
    if not path:
        path = "/"
    rebuilt = parsed._replace(scheme=scheme, netloc=netloc, path=path, fragment="")
    return rebuilt.geturl().rstrip("/") or rebuilt.geturl()


def _unique_urls(urls: list[str]) -> list[str]:
    seen: set[str] = set()
    unique: list[str] = []
    for url in urls:
        if not url or url in seen:
            continue
        seen.add(url)
        unique.append(url)
    return unique
