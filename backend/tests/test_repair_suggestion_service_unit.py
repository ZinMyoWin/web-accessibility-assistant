import json
from types import SimpleNamespace

import httpx
import pytest

from app.repositories.repair_suggestion_repository import RepairSuggestionGroup
from app.services import repair_suggestion_service


def _group() -> RepairSuggestionGroup:
    return RepairSuggestionGroup(
        group_key="group-1",
        rule_id="image-alt",
        title="Image is missing alternative text.",
        severity="high",
        recommendation="Add meaningful alt text to informative images.",
        wcag_criteria=["1.1.1"],
        issues=[
            SimpleNamespace(
                element="<img src='/hero.png'>",
                page_url="https://example.com",
                source_hint="img",
                dom_path="html > body > img",
                text_preview="",
            )
        ],
    )


def _ai_payload() -> str:
    return json.dumps(
        {
            "explanation": "The images need text alternatives.",
            "impact": "Screen reader users miss the image purpose.",
            "recommended_fix": "Add concise alt text to each informative image.",
            "before_code": "<img src='/hero.png'>",
            "after_code": "<img src='/hero.png' alt='Dashboard overview'>",
            "confidence": "high",
            "limitations": "",
        }
    )


def test_deepseek_generation_uses_chat_completions_json_mode(monkeypatch):
    captured: dict[str, object] = {}

    def fake_post(url, *, headers, json, timeout):
        captured["url"] = url
        captured["headers"] = headers
        captured["payload"] = json
        captured["timeout"] = timeout
        request = httpx.Request("POST", url)
        return httpx.Response(
            200,
            request=request,
            json={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": _ai_payload(),
                        }
                    }
                ]
            },
        )

    monkeypatch.setattr(repair_suggestion_service.httpx, "post", fake_post)

    draft = repair_suggestion_service.generate_grouped_repair_suggestion(
        provider="deepseek",
        model="deepseek-v4-flash",
        api_key="sk-deepseek",
        group=_group(),
    )

    payload = captured["payload"]
    assert captured["url"] == "https://api.deepseek.com/chat/completions"
    assert captured["headers"]["Authorization"] == "Bearer sk-deepseek"
    assert payload["model"] == "deepseek-v4-flash"
    assert payload["response_format"] == {"type": "json_object"}
    assert payload["thinking"] == {"type": "disabled"}
    assert "JSON" in payload["messages"][0]["content"]
    assert draft.confidence == "high"
    assert draft.limitations is None


def test_repair_prompt_avoids_page_specific_context():
    prompt = repair_suggestion_service._build_prompt(_group())

    assert "https://example.com" not in prompt
    assert "Do not include any domain, URL, website, brand, or page-specific wording" in prompt


def test_deepseek_provider_uses_deepseek_default_when_saved_model_is_openai():
    model = repair_suggestion_service.resolve_repair_suggestion_model(
        "deepseek",
        "gpt-4o",
    )

    assert model == "deepseek-v4-flash"


@pytest.mark.parametrize("saved_model", ["deepseek-v4-pro", "claude-sonnet-4-6"])
def test_openai_provider_uses_openai_default_for_a_model_of_another_provider(saved_model):
    model = repair_suggestion_service.resolve_repair_suggestion_model("openai", saved_model)

    assert model == "gpt-4o"


def _generate(monkeypatch, provider, *, api_key="test-key", **answer):
    """Ask for a suggestion while the AI service gives this exact HTTP answer."""
    def fake_post(url, **_kwargs):
        return httpx.Response(**{"status_code": 200, **answer}, request=httpx.Request("POST", url))

    monkeypatch.setattr(repair_suggestion_service.httpx, "post", fake_post)
    return repair_suggestion_service.generate_grouped_repair_suggestion(
        provider=provider, model="", api_key=api_key, group=_group()
    )


def _deepseek_answer(content) -> dict:
    return {"choices": [{"message": {"content": content}}]}


@pytest.mark.parametrize(
    ("provider", "answer"),
    [
        ("deepseek", {"text": "<html>Down for maintenance</html>"}),
        ("deepseek", {"json": ["a", "list"]}),
        ("deepseek", {"json": None}),
        ("deepseek", {"json": {"choices": ["text"]}}),
        ("deepseek", {"json": {"choices": [{"message": None}]}}),
        ("deepseek", {"json": {"choices": {"0": "text"}}}),
        ("deepseek", {"json": _deepseek_answer([{"type": "text"}])}),
        ("openai", {"json": {"output": None}}),
        ("openai", {"json": {"output": ["text"]}}),
        ("openai", {"json": {"output": [{"type": "message", "content": None}]}}),
        (
            "openai",
            {"json": {"output": [{"type": "message", "content": [{"type": "output_text", "text": 5}]}]}},
        ),
    ],
)
def test_an_unusual_answer_gives_a_clear_error(monkeypatch, provider, answer):
    with pytest.raises(repair_suggestion_service.RepairSuggestionGenerationError, match="AI provider"):
        _generate(monkeypatch, provider, **answer)


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        ({"status_code": 401, "json": {"error": {"message": "Wrong key"}}}, "Wrong key"),
        ({"status_code": 400, "json": {"error": "Plain text"}}, "Plain text"),
        ({"status_code": 401, "json": ["no reason"]}, "did not accept your API key"),
        ({"status_code": 429, "text": "slow down"}, "busy"),
        ({"status_code": 503, "text": "<html>503</html>"}, "busy"),
        ({"status_code": 400, "json": {"error": None}}, "rejected"),
    ],
)
def test_a_refused_request_says_what_is_wrong(monkeypatch, answer, message):
    with pytest.raises(repair_suggestion_service.RepairSuggestionGenerationError, match=message):
        _generate(monkeypatch, "deepseek", **answer)


def test_an_api_key_with_forbidden_characters_gives_a_clear_error():
    # No fake here: the request is never sent, because the key does not fit in it.
    with pytest.raises(repair_suggestion_service.RepairSuggestionGenerationError, match="API key"):
        repair_suggestion_service.generate_grouped_repair_suggestion(
            provider="deepseek", model="", api_key="ключ", group=_group()
        )


@pytest.mark.parametrize(
    ("confidence", "saved"),
    [("High", "high"), ("low", "low"), ("quite sure, but please check it by hand", "medium"), (None, "medium"), (0.9, "medium")],
)
def test_confidence_is_always_one_of_the_three_known_words(monkeypatch, confidence, saved):
    content = json.dumps({**json.loads(_ai_payload()), "confidence": confidence})

    draft = _generate(monkeypatch, "deepseek", json=_deepseek_answer(content))

    assert draft.confidence == saved


def test_zero_characters_are_removed_because_the_database_cannot_save_them(monkeypatch):
    content = json.dumps({**json.loads(_ai_payload()), "impact": "Users\x00 miss it", "after_code": "<img\x00>"})

    draft = _generate(monkeypatch, "deepseek", json=_deepseek_answer(content))

    assert (draft.impact, draft.after_code) == ("Users miss it", "<img>")
