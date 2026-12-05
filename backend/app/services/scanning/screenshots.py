"""Capture, deduplicate and store issue screenshots."""

from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor
import os

from app.schemas.scan import ScanIssue
from app.services.scanning.settings import (
    max_screenshots_per_page,
)
import logging


logger = logging.getLogger("app.services.page_scanner")


_VIEWPORT_CAPTURE_KEY = "__viewport__"
_MAX_CAPTURE_WIDTH = 800.0
_MAX_CAPTURE_HEIGHT = 450.0


def _attach_issue_screenshots(page, issues: list[ScanIssue]) -> None:
    """Capture one screenshot per unique element and upload them in parallel.

    Issues that point at the same selector (or that all fall back to the
    viewport shot) share a single capture, and Cloudinary uploads run
    concurrently after capture instead of blocking the browser loop. At most
    ``SCAN_MAX_SCREENSHOTS`` unique captures happen per page; issues beyond the
    cap keep ``screenshot_data_url = None``.
    """
    max_captures = max_screenshots_per_page()
    captures: dict[str, bytes | None] = {}
    issue_capture_keys: list[str | None] = []

    for issue in issues:
        selector = _build_issue_selector(issue)
        capture_key: str | None = selector or _VIEWPORT_CAPTURE_KEY
        if capture_key not in captures:
            if len(captures) >= max_captures:
                issue_capture_keys.append(None)
                continue
            captures[capture_key] = _capture_screenshot_bytes(page, selector)
        issue_capture_keys.append(capture_key)

    stored_urls = _store_screenshots_concurrently(captures)
    for issue, capture_key in zip(issues, issue_capture_keys):
        issue.screenshot_data_url = (
            stored_urls.get(capture_key) if capture_key is not None else None
        )


def _capture_screenshot_bytes(page, selector: str | None) -> bytes | None:
    if selector:
        try:
            locator = page.locator(selector).first
            if locator.count() > 0:
                locator.scroll_into_view_if_needed(timeout=2000)
                box = locator.bounding_box()
                if box:
                    return page.screenshot(
                        type="jpeg",
                        quality=65,
                        clip=_build_context_clip(page, box),
                    )
        except Exception:
            pass

    try:
        viewport = page.viewport_size or {"width": 1280, "height": 720}
        width = min(viewport["width"], _MAX_CAPTURE_WIDTH)
        height = min(viewport["height"], _MAX_CAPTURE_HEIGHT)
        return page.screenshot(
            type="jpeg",
            quality=65,
            clip={
                "x": (viewport["width"] - width) / 2,
                "y": (viewport["height"] - height) / 2,
                "width": width,
                "height": height,
            },
        )
    except Exception:
        return None


def _store_screenshots_concurrently(
    captures: dict[str, bytes | None],
) -> dict[str, str | None]:
    pending = {key: image for key, image in captures.items() if image is not None}
    stored: dict[str, str | None] = {key: None for key in captures}
    if not pending:
        return stored

    if len(pending) == 1:
        key, image_bytes = next(iter(pending.items()))
        stored[key] = _store_screenshot(image_bytes, "image/jpeg")
        return stored

    with ThreadPoolExecutor(max_workers=min(4, len(pending))) as executor:
        futures = {
            key: executor.submit(_store_screenshot, image_bytes, "image/jpeg")
            for key, image_bytes in pending.items()
        }
        for key, future in futures.items():
            try:
                stored[key] = future.result()
            except Exception:
                stored[key] = None
    return stored


def _build_issue_selector(issue: ScanIssue) -> str | None:
    if issue.dom_path == "html":
        return "html"

    if issue.dom_path:
        return issue.dom_path

    if issue.element.startswith("id='") and issue.element.endswith("'"):
        return f"[{issue.element}]"

    return None


def _build_context_clip(page, box: dict[str, float]) -> dict[str, float]:
    viewport = page.viewport_size or {"width": 1280, "height": 720}

    padding_x = 64.0
    padding_y = 48.0
    clip_width = min(
        max(box["width"] + 2 * padding_x, 480.0), _MAX_CAPTURE_WIDTH, viewport["width"]
    )
    clip_height = min(
        max(box["height"] + 2 * padding_y, 270.0), _MAX_CAPTURE_HEIGHT, viewport["height"]
    )
    center_x = (max(box["x"], 0.0) + min(box["x"] + box["width"], viewport["width"])) / 2
    center_y = (max(box["y"], 0.0) + min(box["y"] + box["height"], viewport["height"])) / 2

    return {
        "x": min(max(center_x - clip_width / 2, 0.0), viewport["width"] - clip_width),
        "y": min(max(center_y - clip_height / 2, 0.0), viewport["height"] - clip_height),
        "width": clip_width,
        "height": clip_height,
    }


def _to_data_url(image_bytes: bytes, mime_type: str) -> str:
    return f"data:{mime_type};base64," + base64.b64encode(image_bytes).decode("ascii")


def _store_screenshot(image_bytes: bytes, mime_type: str) -> str | None:
    if os.getenv("CLOUDINARY_URL", "").strip():
        uploaded_url = _upload_screenshot_to_cloudinary(image_bytes, mime_type)
        if uploaded_url:
            return uploaded_url
        if _cloudinary_data_url_fallback_enabled():
            logger.warning("Cloudinary screenshot upload failed; using inline data URL fallback.")
            return _to_data_url(image_bytes, mime_type)
        logger.warning(
            "Cloudinary screenshot upload failed and inline fallback is disabled; "
            "screenshot will be omitted."
        )
        return None
    return _to_data_url(image_bytes, mime_type)


def _cloudinary_data_url_fallback_enabled() -> bool:
    return os.getenv("CLOUDINARY_SCREENSHOT_FALLBACK", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "data_url",
    }


def _upload_screenshot_to_cloudinary(image_bytes: bytes, mime_type: str) -> str | None:
    try:
        import cloudinary.uploader

        folder = os.getenv("CLOUDINARY_SCREENSHOT_FOLDER", "accessaudit/issue-screenshots").strip()
        upload_result = cloudinary.uploader.upload(
            _to_data_url(image_bytes, mime_type),
            folder=folder or "accessaudit/issue-screenshots",
            resource_type="image",
            overwrite=False,
            unique_filename=True,
        )
    except Exception as exc:
        logger.warning("Cloudinary screenshot upload failed: %s", exc)
        return None

    secure_url = upload_result.get("secure_url")
    if isinstance(secure_url, str) and secure_url:
        return secure_url

    url = upload_result.get("url")
    if isinstance(url, str) and url:
        return url

    logger.warning("Cloudinary screenshot upload response did not include a URL.")
    return None
