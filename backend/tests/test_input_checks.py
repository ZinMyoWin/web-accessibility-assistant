"""Input that the database or the URL reader cannot use gets a clear answer.

FastAPI checks the input before it looks for a login, so these requests need no
account: wrong input gives status 422, and correct input gives status 401.
"""

from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.db import get_db_session
from app.main import app
from app.schemas.preferences import AppPreferencesResponse

QUEUE = f"/scans/{uuid4()}/queue"
LONG_ADDRESS = "https://example.com/" + "a" * 300_000


@pytest.fixture
def client():
    app.dependency_overrides[get_db_session] = lambda: SimpleNamespace(
        close=lambda: None, rollback=lambda: None
    )
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.clear()


def _messages(response) -> str:
    return " ".join(error["msg"] for error in response.json()["detail"])


@pytest.mark.parametrize("action", ["remove", "prioritize"])
@pytest.mark.parametrize(
    "url",
    [
        pytest.param("http://[abc", id="broken"),
        pytest.param("no address", id="words"),
        pytest.param("ftp://example.com/file", id="ftp"),
        pytest.param("https://", id="no-host"),
        pytest.param("https://example.com/\x00", id="zero-character"),
        pytest.param(LONG_ADDRESS, id="too-long"),
    ],
)
def test_queue_rejects_an_address_that_cannot_be_a_page(client, action, url):
    response = client.post(f"{QUEUE}/{action}", json={"url": url})

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"][-1] == "url"


@pytest.mark.parametrize("url", ["https://example.com/a b?q=é#top", "HTTP://localhost:3000"])
def test_queue_accepts_a_page_address(client, url):
    assert client.post(f"{QUEUE}/remove", json={"url": url}).status_code == 401


@pytest.mark.parametrize(
    "query",
    ["q=%00", "q=a%00b", pytest.param("q=" + "a" * 3000, id="long-q"), "status=banana", "mode=banana", "status=%00"],
)
def test_history_rejects_search_input_that_the_database_cannot_use(client, query):
    assert client.get(f"/scans?{query}").status_code == 422


@pytest.mark.parametrize("query", ["", "q=100%25_a", "status=cancelled&mode=multi"])
def test_history_accepts_normal_search_input(client, query):
    assert client.get(f"/scans?{query}").status_code == 401


@pytest.mark.parametrize(
    "change",
    [
        {"default_scan_mode": "banana"},
        {"ai_provider": "a" * 300},
        {"ai_model": "a" * 300_000},
        {"active_suggestion_provider": "\x00"},
        {"wcag_standard": "a" * 300},
        {"theme": "a" * 300},
        {"density": "a" * 300},
        {"api_key": "a" * 300_000},
        {"email_address": "a\x00@example.com"},
        {"email_address": "a" * 300 + "@example.com"},
        {"ignored_url_patterns": ["/admin\x00"]},
        {"ignored_url_patterns": ["a" * 3000]},
        {"ignored_url_patterns": ["/a"] * 300},
    ],
    ids=lambda change: next(iter(change)),
)
def test_preferences_reject_values_that_cannot_be_right(client, change):
    assert client.put("/preferences", json=change).status_code == 422


def test_preferences_accept_every_value_that_the_website_sends(client):
    website_values = AppPreferencesResponse(
        default_scan_mode="single",
        wcag_standard="wcag22aaa",
        active_suggestion_provider="anthropic",
        email_address=None,
    ).model_dump()

    response = client.put("/preferences", json={**website_values, "api_key": "", "clear_api_key": True})

    assert response.status_code == 401


def test_a_scan_mode_from_an_older_version_is_shown_as_the_mode_that_is_used():
    """Older versions offered "Sitemap". Scans with it always used one page.

    The website sends all settings back when it saves, so without this such an
    account could never save anything again.
    """
    assert AppPreferencesResponse(default_scan_mode="sitemap").default_scan_mode == "single"
    assert AppPreferencesResponse(default_scan_mode="multi").default_scan_mode == "multi"


def test_scan_rejects_ignored_patterns_that_the_database_cannot_use(client):
    for patterns in (["/a\x00"], ["a" * 3000], ["/a"] * 300):
        body = {"url": "https://example.com", "ignored_url_patterns": patterns}
        assert client.post("/scan/page", json=body).status_code == 422


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/auth/signup", {"name": "A\x00da", "email": "ada@example.com", "password": "long-password"}),
        ("/auth/signup", {"name": "Ada", "email": "a\x00da@example.com", "password": "long-password"}),
        ("/auth/login", {"email": "a\x00da@example.com", "password": "long-password"}),
        ("/auth/forgot-password", {"email": "a\x00da@example.com"}),
    ],
)
def test_account_forms_reject_an_invisible_zero_character(client, path, body):
    response = client.post(path, json=body)

    assert response.status_code == 422
    assert "invisible character" in _messages(response)


def test_half_a_character_gives_a_clear_answer_and_not_a_server_error(client):
    """JSON can hold one half of an emoji. It cannot be written as normal text."""
    response = client.post(
        f"{QUEUE}/remove",
        content=b'{"url": "https://example.com/\\ud83d"}',
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 422
