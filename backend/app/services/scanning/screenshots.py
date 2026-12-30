"""Capture, deduplicate and store issue screenshots."""

from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor
import os

from app.schemas.scan import ScanIssue
from app.services.axe_scanner import SHADOW_PATH_SEPARATOR
from app.services.scanning.settings import (
    max_screenshots_per_page,
)
import logging


logger = logging.getLogger("app.services.page_scanner")


# A huge element, such as a page section, is cut to its first part.
_MAX_CAPTURE_WIDTH = 1200
_MAX_CAPTURE_HEIGHT = 800
_JPEG_QUALITY = 80
_MAX_PARALLEL_UPLOADS = 8


# These elements stand for the whole page, so there is no single thing to show.
_PAGE_LEVEL_PATHS = {"html", "body", "head"}


# Runs inside the scanned page. It finds one element, brings it into view and
# answers with the box to photograph, or null when a visitor cannot see it.
_LOCATE_ELEMENT_SCRIPT = r"""
([path, separator, maxWidth, maxHeight]) => {
  let root = document
  let element = null
  for (const selector of path.split(separator)) {
    element = root.querySelector(selector)
    if (!element) return null
    root = element.shadowRoot ?? element
  }
  const isVisible = (box) => box.width >= 1 && box.height >= 1
  if (element.checkVisibility &&
      !element.checkVisibility({ visibilityProperty: true, opacityProperty: true })) return null
  if (!isVisible(element.getBoundingClientRect())) return null

  const viewWidth = document.documentElement.clientWidth || window.innerWidth
  const viewHeight = window.innerHeight
  const tall = element.getBoundingClientRect().height > viewHeight
  element.scrollIntoView({
    behavior: "instant", block: tall ? "start" : "center", inline: "center",
  })

  // A paragraph is as wide as its column, even when it has two words, so crop
  // to the words. Buttons and boxes with a border keep their full shape.
  const measure = () => {
    const box = element.getBoundingClientRect()
    const style = getComputedStyle(element)
    const isControl = element.matches("a, button, input, select, textarea, summary, [role=button]")
    const hasShape = style.backgroundImage !== "none" ||
      (isControl && !/^(transparent|rgba\(.*, 0\))$/.test(style.backgroundColor)) ||
      ["Top", "Right", "Bottom", "Left"].some((side) => parseFloat(style[`border${side}Width`]) > 0)
    if (element.childElementCount === 0 && element.textContent.trim()) {
      const range = document.createRange()
      range.selectNodeContents(element)
      const words = range.getBoundingClientRect()
      if (!hasShape && isVisible(words) && words.width < box.width) {
        const pad = 4
        const left = Math.max(words.left - pad, box.left)
        return {
          left, top: box.top, width: Math.min(words.right + pad, box.right) - left,
          height: box.height,
        }
      }
    }
    return box
  }

  // Hide cookie banners and sticky headers that lie on top of the element.
  const isInside = (node) => {
    for (let current = node; current; current = current.parentNode ?? current.host) {
      if (current === element) return true
    }
    return false
  }
  for (let attempt = 0; attempt < 5; attempt += 1) {
    const box = measure()
    const x = Math.min(Math.max(box.left + box.width / 2, 0), viewWidth - 1)
    const y = Math.min(Math.max(box.top + Math.min(box.height, viewHeight) / 2, 0), viewHeight - 1)
    let cover = document.elementFromPoint(x, y)
    if (!cover || isInside(cover) || cover.contains(element)) break
    while (cover && !["fixed", "sticky"].includes(getComputedStyle(cover).position)) {
      cover = cover.parentElement
    }
    if (!cover || cover.contains(element)) break
    cover.style.setProperty("visibility", "hidden", "important")
  }

  const box = measure()
  const x = Math.max(Math.floor(box.left), 0)
  const y = Math.max(Math.floor(box.top), 0)
  const width = Math.min(Math.ceil(box.left + box.width), viewWidth, x + maxWidth) - x
  const height = Math.min(Math.ceil(box.top + box.height), viewHeight, y + maxHeight) - y
  return width >= 1 && height >= 1 ? { x, y, width, height } : null
}
"""


def _attach_issue_screenshots(page, issues: list[ScanIssue]) -> None:
    """Give each issue a picture of only the element it is about.

    Issues about the same element share one picture, and uploads run at the same
    time after all pictures are taken. At most ``SCAN_MAX_SCREENSHOTS`` pictures
    are taken per page. An issue keeps ``screenshot_data_url = None`` when its
    element is hidden, missing or the whole page: no picture is better than a
    picture of something else.
    """
    max_captures = max_screenshots_per_page()
    captures: dict[str, bytes | None] = {}
    taken = 0
    selectors = [_build_issue_selector(issue) for issue in issues]

    for selector in selectors:
        if selector is None or selector in captures or taken >= max_captures:
            continue
        captures[selector] = _capture_screenshot_bytes(page, selector)
        taken += captures[selector] is not None

    stored_urls = _store_screenshots_concurrently(captures)
    for issue, selector in zip(issues, selectors):
        issue.screenshot_data_url = stored_urls.get(selector) if selector else None


def _capture_screenshot_bytes(page, selector: str) -> bytes | None:
    try:
        clip = page.evaluate(
            _LOCATE_ELEMENT_SCRIPT,
            [selector, SHADOW_PATH_SEPARATOR, _MAX_CAPTURE_WIDTH, _MAX_CAPTURE_HEIGHT],
        )
        if not clip:
            return None
        return page.screenshot(type="jpeg", quality=_JPEG_QUALITY, clip=clip)
    except Exception:
        logger.debug("could not capture %s", selector, exc_info=True)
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

    with ThreadPoolExecutor(max_workers=min(_MAX_PARALLEL_UPLOADS, len(pending))) as executor:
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
    if issue.dom_path:
        return None if issue.dom_path in _PAGE_LEVEL_PATHS else issue.dom_path

    if issue.element.startswith("id='") and issue.element.endswith("'"):
        return f"[{issue.element}]"

    return None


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
