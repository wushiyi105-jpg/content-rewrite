"""Deterministic fact tests for content_rewrite."""
from __future__ import annotations

from typing import Any

import pytest

from content_rewrite.domain.facts import (
    FactsError,
    compute_facts,
    count_chars,
    draft_text,
    links_in,
    numbers_in,
    split_paragraphs,
    trace_text,
)


def test_count_chars_counts_cjk_but_not_punctuation() -> None:
    assert count_chars("团队知识库，怎么选？") == 8


def test_count_chars_counts_latin_and_number_tokens() -> None:
    assert count_chars("上线 2026 年") == 4
    assert count_chars("v2.4 版本") == 3


def test_count_chars_rejects_non_string() -> None:
    with pytest.raises(FactsError):
        count_chars(12)  # type: ignore[arg-type]


def test_numbers_in_keeps_order_and_percent() -> None:
    assert numbers_in("3 个渠道，48 小时内，12% 提升") == ["3", "48", "12%"]


def test_links_in_only_matches_urls() -> None:
    assert links_in("见 https://example.invalid/a，谢谢") == ["https://example.invalid/a"]


def test_split_paragraphs_handles_crlf() -> None:
    assert split_paragraphs("甲\r\n\r\n乙\r\n\r\n丙") == ["甲", "乙", "丙"]


def test_sample_facts_are_measured(facts: dict[str, Any]) -> None:
    assert facts["source_title_chars"] == 14
    assert facts["source_body_chars"] == 159
    assert facts["source_paragraph_count"] == 4
    assert facts["number_tokens"] == ["3", "200", "48"]
    assert facts["link_urls"] == ["https://example.invalid/migrate"]


def test_sample_anchors_are_five_sentences(facts: dict[str, Any]) -> None:
    assert facts["anchors"] == [
        "原稿标题 14 字",
        "原稿正文 159 字",
        "目标平台 3 个",
        "原稿数字 3 个",
        "原稿链接 1 条",
    ]


def test_sample_counts_block(facts: dict[str, Any]) -> None:
    assert facts["counts"] == {"platforms": 3, "numbers": 3, "links": 1, "paragraphs": 4}


def test_profiles_follow_requested_order(facts: dict[str, Any]) -> None:
    assert [item["platform"] for item in facts["profiles"]] == ["wechat", "xiaohongshu", "weibo"]
    assert facts["profiles"][2]["hashtag_range"] == [1, 3]
    assert facts["profiles"][0]["allows_links"] is True


def test_must_keep_absent_from_source_is_rejected(case: dict[str, Any]) -> None:
    case["facts"]["must_keep"] = ["青柚协作", "72 小时"]
    with pytest.raises(FactsError, match="absent"):
        compute_facts(case)


def test_duplicate_platform_is_rejected(case: dict[str, Any]) -> None:
    case["facts"]["platforms"] = ["wechat", "wechat"]
    with pytest.raises(FactsError, match="duplicate"):
        compute_facts(case)


def test_empty_platforms_is_rejected(case: dict[str, Any]) -> None:
    case["facts"]["platforms"] = []
    with pytest.raises(FactsError, match="platforms"):
        compute_facts(case)


def test_short_source_body_is_rejected(case: dict[str, Any]) -> None:
    case["facts"]["source"]["body"] = "只有一段。"
    with pytest.raises(FactsError, match="three paragraphs"):
        compute_facts(case)


def test_source_id_prefix_is_enforced(case: dict[str, Any]) -> None:
    case["sources"][0]["id"] = "SRC1"
    with pytest.raises(FactsError, match="SRC-"):
        compute_facts(case)


def test_duplicate_source_id_is_rejected(case: dict[str, Any]) -> None:
    case["sources"][1]["id"] = "SRC-01"
    with pytest.raises(FactsError, match="duplicate source"):
        compute_facts(case)


def test_target_audience_and_goal_are_required(case: dict[str, Any]) -> None:
    case["facts"]["goal"] = "  "
    with pytest.raises(FactsError, match="goal"):
        compute_facts(case)


def test_draft_text_and_trace_text_are_stable(facts: dict[str, Any]) -> None:
    assert "把一份产品更新写成三种平台稿" in draft_text(facts)
    trace = trace_text(facts)
    assert "source_body_chars=159" in trace
    assert "platforms=wechat,xiaohongshu,weibo" in trace
    assert trace_text(facts) == trace
