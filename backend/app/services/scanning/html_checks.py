"""Parse HTML, locate elements and run the custom accessibility checks."""

from __future__ import annotations

from collections import Counter
from html.parser import HTMLParser
import re

from app.schemas.scan import ScanIssue
from app.services.scanning.types import (
    ParsedPageData,
    SourcePosition,
)


VAGUE_LINK_TEXT = {"click here", "read more", "here", "more", "link"}


VOID_ELEMENTS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}


PATH_NOISE_TAGS = {"meta", "link", "script", "style", "br"}


# A browser with JavaScript never shows this content, so it cannot have issues.
INERT_TAGS = {"noscript", "template"}


# Nearby ancestors keep their class names so the path stays readable.
DETAILED_PATH_PARTS = 8


class AccessibilityHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.data = ParsedPageData()
        self._in_title = False
        self._title_parts: list[str] = []
        self._active_link: dict[str, str] | None = None
        self._active_heading: dict[str, str] | None = None
        self._tag_stack: list[str] = []
        self._child_counts_stack: list[Counter[str]] = [Counter()]
        self._inert_depth: int | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_map = {key: value or "" for key, value in attrs}
        line, column = self.getpos()
        position = SourcePosition(line=line, column=column + 1)
        source_hint = _build_source_hint(tag, attrs_map)
        current_counter = self._child_counts_stack[-1]
        current_counter[tag] += 1
        current_descriptor = _build_tag_descriptor(tag, attrs_map, current_counter[tag])
        dom_path = _build_dom_path(self._tag_stack, current_descriptor)

        if self._inert_depth is not None:
            self._push_open_tag(tag, current_descriptor)
            return

        if tag == "html":
            self.data.html_lang = attrs_map.get("lang", "").strip() or None
            self.data.html_position = position
            self.data.html_source_hint = source_hint

        # An SVG icon can have its own <title>; it does not name the page.
        if tag == "title" and not any(
            _descriptor_tag(parent) == "svg" for parent in self._tag_stack
        ):
            self._in_title = True

        if tag == "img":
            self.data.images.append(
                {
                    **attrs_map,
                    "__line": str(position.line),
                    "__column": str(position.column),
                    "__source_hint": source_hint or "<img>",
                    "__dom_path": dom_path,
                }
            )

        if tag == "a":
            self._active_link = {
                "href": attrs_map.get("href", ""),
                "text": "",
                "__line": str(position.line),
                "__column": str(position.column),
                "__source_hint": source_hint or "<a>",
                "__dom_path": dom_path,
            }

        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self._active_heading = {
                "tag": tag,
                "level": str(int(tag[1])),
                "text": "",
                "line": str(position.line),
                "column": str(position.column),
                "source_hint": source_hint or f"<{tag}>",
                "dom_path": dom_path,
            }

        element_id = attrs_map.get("id", "").strip()
        if element_id:
            self.data.ids.append(
                {
                    "value": element_id,
                    "line": str(position.line),
                    "column": str(position.column),
                    "source_hint": source_hint or f"<{tag}>",
                    "dom_path": dom_path,
                }
            )

        if tag in INERT_TAGS:
            self._inert_depth = len(self._tag_stack)
        self._push_open_tag(tag, current_descriptor)

    def _push_open_tag(self, tag: str, descriptor: str) -> None:
        if tag not in VOID_ELEMENTS:
            self._tag_stack.append(descriptor)
            self._child_counts_stack.append(Counter())

    def handle_endtag(self, tag: str) -> None:
        if self._inert_depth is not None:
            self._close_tag(tag)
            if len(self._tag_stack) <= self._inert_depth:
                self._inert_depth = None
            return

        if tag == "title":
            self._in_title = False

        if tag == "a" and self._active_link is not None:
            self._active_link["text"] = self._active_link["text"].strip()
            self.data.links.append(self._active_link)
            self._active_link = None

        if self._active_heading is not None and tag == self._active_heading["tag"]:
            self._active_heading["text"] = " ".join(self._active_heading["text"].split())
            self.data.heading_levels.append(self._active_heading)
            self._active_heading = None

        self._close_tag(tag)

    def _close_tag(self, tag: str) -> None:
        # Close up to the matching tag, so one forgotten </p> does not shift
        # the path of every later element.
        for index in range(len(self._tag_stack) - 1, -1, -1):
            if _descriptor_tag(self._tag_stack[index]) == tag:
                del self._tag_stack[index:]
                del self._child_counts_stack[index + 1 :]
                return

    def handle_data(self, data: str) -> None:
        if self._inert_depth is not None:
            return

        if self._in_title:
            self._title_parts.append(data)

        if self._active_link is not None:
            self._active_link["text"] += data

        if self._active_heading is not None:
            self._active_heading["text"] += data

    def finalize(self) -> ParsedPageData:
        self.data.title = "".join(self._title_parts).strip()
        return self.data


def _parse_page_html(html: str) -> ParsedPageData:
    parser = AccessibilityHTMLParser()
    parser.feed(html)
    return parser.finalize()


def _build_issues(page: ParsedPageData) -> list[ScanIssue]:
    issues: list[ScanIssue] = []

    if not page.title:
        issues.append(
            ScanIssue(
                rule_id="document-title",
                severity="high",
                element="<title>",
                message="Document title is missing or empty.",
                recommendation="Add a clear and descriptive <title> for the page.",
                source_hint="<title> is missing from the fetched HTML.",
            )
        )

    if not page.html_lang:
        issues.append(
            ScanIssue(
                rule_id="html-lang",
                severity="high",
                element="<html>",
                message="The <html> element is missing a lang attribute.",
                recommendation="Set the primary language, for example <html lang='en'>.",
                line=page.html_position.line if page.html_position else None,
                column=page.html_position.column if page.html_position else None,
                source_hint=page.html_source_hint,
                dom_path="html",
            )
        )

    for index, image_attrs in enumerate(page.images, start=1):
        if "alt" not in image_attrs:
            issues.append(
                ScanIssue(
                    rule_id="image-alt",
                    severity="medium",
                    element=f"<img> #{index}",
                    message="Image is missing an alt attribute.",
                    recommendation=(
                        "Add meaningful alt text, or use alt='' for decorative images."
                    ),
                    line=int(image_attrs["__line"]),
                    column=int(image_attrs["__column"]),
                    source_hint=image_attrs["__source_hint"],
                    dom_path=image_attrs["__dom_path"],
                    text_preview=_build_image_preview(image_attrs),
                )
            )

    for link in page.links:
        text = " ".join(link.get("text", "").lower().split())
        if text and text in VAGUE_LINK_TEXT:
            issues.append(
                ScanIssue(
                    rule_id="link-name",
                    severity="low",
                    element=f"<a href='{link.get('href', '')}'>",
                    message=f"Link text '{text}' is too vague.",
                    recommendation=(
                        "Use descriptive link text that communicates destination or action."
                    ),
                    line=int(link["__line"]),
                    column=int(link["__column"]),
                    source_hint=link["__source_hint"],
                    dom_path=link["__dom_path"],
                    text_preview=link.get("text", "").strip() or None,
                )
            )

    id_counts = Counter(item["value"] for item in page.ids)
    duplicate_ids = {value: count for value, count in id_counts.items() if count > 1}
    for duplicate_id, count in duplicate_ids.items():
        occurrences = [item for item in page.ids if item["value"] == duplicate_id]
        first_occurrence = occurrences[0]
        lines = ", ".join(item["line"] for item in occurrences)
        issues.append(
            ScanIssue(
                rule_id="duplicate-id",
                severity="medium",
                element=f"id='{duplicate_id}'",
                message=f"Duplicate id found {count} times.",
                recommendation="Use unique id values for each element on the page.",
                line=int(first_occurrence["line"]),
                column=int(first_occurrence["column"]),
                source_hint=f"Found at lines {lines}. First occurrence: {first_occurrence['source_hint']}",
                dom_path=first_occurrence["dom_path"],
                text_preview=f"Search for {duplicate_id}",
            )
        )

    previous_level: int | None = None
    for heading in page.heading_levels:
        level = int(heading["level"])
        if previous_level is not None and level > previous_level + 1:
            issues.append(
                ScanIssue(
                    rule_id="heading-order",
                    severity="medium",
                    element=f"<h{level}>",
                    message="Heading levels skip hierarchy.",
                    recommendation="Use headings in order without skipping levels.",
                    line=int(heading["line"]),
                    column=int(heading["column"]),
                    source_hint=heading["source_hint"],
                    dom_path=heading["dom_path"],
                    text_preview=heading["text"] or None,
                )
            )
        previous_level = level

    return issues


def _mark_custom_issues(custom_issues: list[ScanIssue]) -> list[ScanIssue]:
    for issue in custom_issues:
        issue.source = issue.source or "custom"
    return custom_issues


def _assign_issue_page_url(issues: list[ScanIssue], page_url: str) -> None:
    for issue in issues:
        issue.page_url = page_url
        issue.source = issue.source or "custom"


def _escape_css_identifier(value: str) -> str:
    """Escape a class name or id for use in a selector, like ``CSS.escape``.

    ``md:w-1/2`` is a normal Tailwind class name, but ``:`` and ``/`` have their
    own meaning in a selector. ``md\\:w-1\\/2`` matches the class again.
    """
    escaped = re.sub(
        r"[^\w\-\u0080-\U0010ffff]", lambda match: "\\" + match.group(0), value
    )
    if re.match(r"-?[0-9]", escaped):
        position = 1 if escaped[0] == "-" else 0
        digit = escaped[position]
        escaped = f"{escaped[:position]}\\{ord(digit):x} {escaped[position + 1:]}"
    return "\\-" if escaped == "-" else escaped


def _build_tag_descriptor(tag: str, attrs_map: dict[str, str], occurrence: int) -> str:
    element_id = attrs_map.get("id", "").strip()
    if element_id:
        return f"{tag}#{_escape_css_identifier(element_id)}"

    class_names = [name for name in attrs_map.get("class", "").split() if name]
    if class_names:
        descriptor = f"{tag}." + ".".join(
            _escape_css_identifier(name) for name in class_names[:2]
        )
    else:
        descriptor = tag

    return f"{descriptor}:nth-of-type({occurrence})"


def _build_source_hint(tag: str, attrs_map: dict[str, str]) -> str:
    parts = [tag]

    for key in ("id", "class", "href", "src", "aria-label", "role"):
        value = attrs_map.get(key, "").strip()
        if not value:
            continue
        compact_value = value
        if key == "class":
            compact_value = " ".join(value.split()[:2])
        if key in {"href", "src"}:
            compact_value = _shorten_value(value, 80)
        else:
            compact_value = _shorten_value(compact_value, 40)
        parts.append(f"{key}='{compact_value}'")

    return "<" + " ".join(parts) + ">"


def _build_dom_path(stack: list[str], current_descriptor: str) -> str:
    parts = [
        part
        for part in [*stack, current_descriptor]
        if _descriptor_tag(part) not in PATH_NOISE_TAGS
    ]

    body_index = next(
        (index for index, part in enumerate(parts) if _descriptor_tag(part) == "body"),
        None,
    )
    if body_index is not None:
        parts = parts[body_index:]

    # Dropping the first parts would let the path match an earlier element, so
    # distant ancestors are shortened instead.
    distant = [_shorten_descriptor(part) for part in parts[:-DETAILED_PATH_PARTS]]
    return " > ".join([*distant, *parts[-DETAILED_PATH_PARTS:]])


def _shorten_descriptor(descriptor: str) -> str:
    position = re.search(r":nth-of-type\(\d+\)$", descriptor)
    return _descriptor_tag(descriptor) + position.group(0) if position else descriptor


def _descriptor_tag(descriptor: str) -> str:
    return descriptor.split(".", 1)[0].split("#", 1)[0].split(":", 1)[0]


def _shorten_value(value: str, max_length: int) -> str:
    clean_value = " ".join(value.split())
    if len(clean_value) <= max_length:
        return clean_value
    return clean_value[: max_length - 3] + "..."


def _build_image_preview(image_attrs: dict[str, str]) -> str | None:
    aria_label = image_attrs.get("aria-label", "").strip()
    if aria_label:
        return aria_label

    src = image_attrs.get("src", "").strip()
    if not src:
        return None

    return src.rstrip("/").split("/")[-1] or src
