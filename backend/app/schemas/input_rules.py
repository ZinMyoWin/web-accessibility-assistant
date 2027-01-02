"""Rules for text that comes from outside, shared by the request schemas.

Pydantic, which checks the input of the API, runs these rules before our own
code starts. A broken rule becomes status 422 with the message given here.
"""

from __future__ import annotations

from typing import Annotated
from urllib.parse import urlparse

from pydantic import AfterValidator, Field

from app.utils.url_utils import MAX_URL_LENGTH


def reject_unsavable_text(value: str) -> str:
    """Refuse the two things that PostgreSQL cannot save. Nobody types them.

    They are the invisible zero character and one half of an emoji, which JSON
    can hold but normal text (UTF-8) cannot.
    """
    try:
        value.encode("utf-8")
        can_be_saved = "\x00" not in value
    except UnicodeEncodeError:
        can_be_saved = False
    if not can_be_saved:
        raise ValueError("The text contains an invisible character that cannot be saved.")
    return value


def text_rule(label: str, *, max_length: int) -> AfterValidator:
    """Limit a text. The label tells the user which setting is too long."""

    def check(value: str) -> str:
        if len(value) > max_length:
            raise ValueError(f"{label} can have at most {max_length} characters.")
        return reject_unsavable_text(value)

    return AfterValidator(check)


def _check_page_address(value: str) -> str:
    """Check the form only, and keep the text: it must match the saved queue."""
    try:
        address = urlparse(value)
        is_page = address.scheme in {"http", "https"} and bool(address.hostname)
    except ValueError:  # for example "http://[abc"
        is_page = False
    if not is_page:
        raise ValueError("Enter a valid website address, for example https://example.com.")
    return value


StorableText = Annotated[str, AfterValidator(reject_unsavable_text)]
PageAddress = Annotated[
    str,
    text_rule("The address", max_length=MAX_URL_LENGTH),
    AfterValidator(_check_page_address),
]
IgnoredUrlPatterns = Annotated[
    list[Annotated[str, text_rule("An ignored URL pattern", max_length=MAX_URL_LENGTH)]],
    Field(max_length=200),
]
