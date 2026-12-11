"""Model envelope and transport tests."""
from __future__ import annotations

import json
from typing import Any

import pytest

from content_rewrite.domain.model import (
    ENV_API_KEY,
    ENV_BASE_URL,
    ENV_MODEL,
    ENV_TIMEOUT,
    HttpTransport,
    ModelConfigError,
    ModelHTTPError,
    ModelOutputError,
    ModelTimeoutError,
    build_messages,
    parse_output,
)
from tests.fixture_model import StubModel, build_output


def payload_of(facts: dict[str, Any]) -> dict[str, Any]:
    return json.loads(build_messages(facts)[-1]["content"])


def test_build_messages_sends_source_and_platforms(facts: dict[str, Any]) -> None:
    payload = payload_of(facts)
    assert payload["source"]["title"] == "把一份产品更新写成三种平台稿"
    assert payload["measured"]["body_chars"] == 159
    assert [item["platform"] for item in payload["platforms"]] == [
        "wechat",
        "xiaohongshu",
        "weibo",
    ]
    assert payload["platforms"][0]["structure"] == ["引子", "背景", "要点", "行动"]
    assert payload["anchors"] == facts["anchors"]


def test_build_messages_marks_link_policy_per_platform(facts: dict[str, Any]) -> None:
    payload = payload_of(facts)
    flags = {item["platform"]: item["allows_links"] for item in payload["platforms"]}
    assert flags == {"wechat": True, "xiaohongshu": False, "weibo": False}


def test_build_messages_uses_system_prompt_with_rules(facts: dict[str, Any]) -> None:
    messages = build_messages(facts)
    assert messages[0]["role"] == "system"
    assert "source_facts" in messages[0]["content"]
    assert "不得新增原稿没有的数字" in messages[0]["content"]


def test_parse_output_accepts_stub_payload(facts: dict[str, Any]) -> None:
    output = parse_output(json.dumps(build_output(payload_of(facts)), ensure_ascii=False))
    assert output["platform_ids"] == ["wechat", "xiaohongshu", "weibo"]
    assert len(output["platforms"]) == 3


def test_parse_output_rejects_non_json(facts: dict[str, Any]) -> None:
    with pytest.raises(ModelOutputError, match="not JSON"):
        parse_output("this is not json")


def test_parse_output_rejects_missing_top_level(facts: dict[str, Any]) -> None:
    data = build_output(payload_of(facts))
    data.pop("change_log")
    with pytest.raises(ModelOutputError, match="change_log"):
        parse_output(json.dumps(data, ensure_ascii=False))


def test_parse_output_requires_integer_claims(facts: dict[str, Any]) -> None:
    data = build_output(payload_of(facts))
    data["platforms"][0]["char_claims"]["title_chars"] = "16"
    with pytest.raises(ModelOutputError, match="title_chars"):
        parse_output(json.dumps(data, ensure_ascii=False))


def test_parse_output_requires_section_label(facts: dict[str, Any]) -> None:
    data = build_output(payload_of(facts))
    data["platforms"][0]["sections"][0].pop("label")
    with pytest.raises(ModelOutputError, match="label"):
        parse_output(json.dumps(data, ensure_ascii=False))


def test_parse_output_requires_source_fact_fields(facts: dict[str, Any]) -> None:
    data = build_output(payload_of(facts))
    data["source_facts"].pop("link_urls")
    with pytest.raises(ModelOutputError, match="link_urls"):
        parse_output(json.dumps(data, ensure_ascii=False))


def test_transport_requires_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (ENV_BASE_URL, ENV_API_KEY, ENV_MODEL):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(ModelConfigError, match="not configured"):
        HttpTransport().complete([{"role": "user", "content": "{}"}])


def test_transport_rejects_non_numeric_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENV_TIMEOUT, "abc")
    with pytest.raises(ModelConfigError, match="numeric"):
        HttpTransport()


def test_transport_posts_once_and_returns_content(
    facts: dict[str, Any], stub: StubModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(ENV_BASE_URL, stub.base_url)
    monkeypatch.setenv(ENV_API_KEY, "test-key")
    monkeypatch.setenv(ENV_MODEL, "stub-model")
    monkeypatch.setenv(ENV_TIMEOUT, "5")
    content = HttpTransport().complete(build_messages(facts))
    assert json.loads(content)["platform_ids"] == ["wechat", "xiaohongshu", "weibo"]
    assert len(stub.requests) == 1
    assert stub.requests[0]["model"] == "stub-model"


def test_transport_maps_http_error(
    facts: dict[str, Any], stub: StubModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    stub.fail_status = 500
    monkeypatch.setenv(ENV_BASE_URL, stub.base_url)
    monkeypatch.setenv(ENV_API_KEY, "test-key")
    monkeypatch.setenv(ENV_MODEL, "stub-model")
    monkeypatch.setenv(ENV_TIMEOUT, "5")
    with pytest.raises(ModelHTTPError, match="500"):
        HttpTransport().complete(build_messages(facts))


def test_transport_maps_short_timeout(
    facts: dict[str, Any], stub: StubModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    stub.delay = 0.6
    monkeypatch.setenv(ENV_BASE_URL, stub.base_url)
    monkeypatch.setenv(ENV_API_KEY, "test-key")
    monkeypatch.setenv(ENV_MODEL, "stub-model")
    monkeypatch.setenv(ENV_TIMEOUT, "0.2")
    with pytest.raises((ModelTimeoutError, ModelHTTPError)):
        HttpTransport().complete(build_messages(facts))
