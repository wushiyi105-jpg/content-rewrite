"""Gate-by-gate tests for the multi-platform package."""
from __future__ import annotations

import copy
import json
from typing import Any

from content_rewrite.domain.gate import after_metrics, run_gates, similarity
from content_rewrite.domain.render import render_report
from content_rewrite.domain.spec import CHECK_LABELS


def verdicts(
    facts: dict[str, Any], output: dict[str, Any], report: str | None = None
) -> dict[str, dict[str, Any]]:
    text = report if report is not None else render_report(facts, output, [], "CRW-TEST")
    return {item["gate"]: item for item in run_gates(facts, output, text)}


def mutate(output: dict[str, Any]) -> dict[str, Any]:
    return copy.deepcopy(output)


def platform_of(output: dict[str, Any], name: str) -> dict[str, Any]:
    return next(item for item in output["platforms"] if item["platform"] == name)


def test_baseline_passes_every_gate(facts: dict[str, Any], output: dict[str, Any]) -> None:
    result = verdicts(facts, output)
    assert len(result) == len(CHECK_LABELS) == 33
    failed = [key for key, item in result.items() if not item["passed"]]
    assert failed == []


def test_g1_1_title_chars_echo(facts: dict[str, Any], output: dict[str, Any]) -> None:
    output = mutate(output)
    output["source_facts"]["title_chars"] = 15
    assert not verdicts(facts, output)["G1-1"]["passed"]


def test_g1_2_body_chars_echo(facts: dict[str, Any], output: dict[str, Any]) -> None:
    output = mutate(output)
    output["source_facts"]["body_chars"] = 160
    assert not verdicts(facts, output)["G1-2"]["passed"]


def test_g1_3_paragraph_echo(facts: dict[str, Any], output: dict[str, Any]) -> None:
    output = mutate(output)
    output["source_facts"]["paragraph_count"] = 3
    assert not verdicts(facts, output)["G1-3"]["passed"]


def test_g1_4_number_echo(facts: dict[str, Any], output: dict[str, Any]) -> None:
    output = mutate(output)
    output["source_facts"]["number_tokens"] = ["3", "200"]
    assert not verdicts(facts, output)["G1-4"]["passed"]


def test_g1_5_link_echo(facts: dict[str, Any], output: dict[str, Any]) -> None:
    output = mutate(output)
    output["source_facts"]["link_urls"] = []
    assert not verdicts(facts, output)["G1-5"]["passed"]


def test_g1_6_platform_echo(facts: dict[str, Any], output: dict[str, Any]) -> None:
    output = mutate(output)
    output["platform_ids"] = ["wechat", "weibo", "xiaohongshu"]
    assert not verdicts(facts, output)["G1-6"]["passed"]


def test_g1_7_claims_match_measured(facts: dict[str, Any], output: dict[str, Any]) -> None:
    output = mutate(output)
    platform_of(output, "weibo")["char_claims"]["body_chars"] = 200
    assert not verdicts(facts, output)["G1-7"]["passed"]


def test_g2_1_missing_platform(facts: dict[str, Any], output: dict[str, Any]) -> None:
    output = mutate(output)
    output["platforms"] = [item for item in output["platforms"] if item["platform"] != "weibo"]
    assert not verdicts(facts, output)["G2-1"]["passed"]


def test_g2_2_structure_labels_must_match(facts: dict[str, Any], output: dict[str, Any]) -> None:
    output = mutate(output)
    wechat = platform_of(output, "wechat")
    wechat["sections"][0]["label"] = "开头"
    assert not verdicts(facts, output)["G2-2"]["passed"]


def test_g2_3_duplicate_labels(facts: dict[str, Any], output: dict[str, Any]) -> None:
    output = mutate(output)
    wechat = platform_of(output, "wechat")
    wechat["sections"][1]["label"] = "引子"
    assert not verdicts(facts, output)["G2-3"]["passed"]


def test_g2_4_title_window(facts: dict[str, Any], output: dict[str, Any]) -> None:
    output = mutate(output)
    platform_of(output, "wechat")["title"] = "短标题"
    assert not verdicts(facts, output)["G2-4"]["passed"]


def test_g2_5_body_window(facts: dict[str, Any], output: dict[str, Any]) -> None:
    output = mutate(output)
    wechat = platform_of(output, "wechat")
    for section in wechat["sections"]:
        section["text"] = "太短的一节内容，不足以撑起公众号正文。"
    assert not verdicts(facts, output)["G2-5"]["passed"]


def test_g2_6_section_min_chars(facts: dict[str, Any], output: dict[str, Any]) -> None:
    output = mutate(output)
    weibo = platform_of(output, "weibo")
    weibo["sections"][0]["text"] = "太短。"
    assert not verdicts(facts, output)["G2-6"]["passed"]


def test_g3_1_every_platform_keeps_numbers(facts: dict[str, Any], output: dict[str, Any]) -> None:
    output = mutate(output)
    weibo = platform_of(output, "weibo")
    weibo["sections"][1]["text"] = weibo["sections"][1]["text"].replace("48 小时内", "两天内")
    assert not verdicts(facts, output)["G3-1"]["passed"]


def test_g3_2_link_policy_is_two_way(facts: dict[str, Any], output: dict[str, Any]) -> None:
    output = mutate(output)
    weibo = platform_of(output, "weibo")
    weibo["sections"][2]["text"] += " 详情见 https://example.invalid/migrate"
    assert not verdicts(facts, output)["G3-2"]["passed"]


def test_g3_2_allowed_platform_must_keep_link(
    facts: dict[str, Any], output: dict[str, Any]
) -> None:
    output = mutate(output)
    wechat = platform_of(output, "wechat")
    for section in wechat["sections"]:
        section["text"] = section["text"].replace(" https://example.invalid/migrate", "")
    assert not verdicts(facts, output)["G3-2"]["passed"]


def test_g3_3_must_keep_terms(facts: dict[str, Any], output: dict[str, Any]) -> None:
    output = mutate(output)
    weibo = platform_of(output, "weibo")
    weibo["sections"][0]["text"] = weibo["sections"][0]["text"].replace("青柚协作", "这个工具")
    assert not verdicts(facts, output)["G3-3"]["passed"]


def test_g3_4_banned_terms(facts: dict[str, Any], output: dict[str, Any]) -> None:
    output = mutate(output)
    wechat = platform_of(output, "wechat")
    wechat["sections"][2]["text"] += " 这是最强的时间线。"
    assert not verdicts(facts, output)["G3-4"]["passed"]


def test_g3_5_no_new_numbers(facts: dict[str, Any], output: dict[str, Any]) -> None:
    output = mutate(output)
    weibo = platform_of(output, "weibo")
    weibo["sections"][2]["text"] += " 已有 999 个团队在用。"
    assert not verdicts(facts, output)["G3-5"]["passed"]


def test_g4_1_hashtag_window(facts: dict[str, Any], output: dict[str, Any]) -> None:
    output = mutate(output)
    platform_of(output, "wechat")["hashtags"] = ["#内容运营"]
    assert not verdicts(facts, output)["G4-1"]["passed"]


def test_g4_2_hashtag_format(facts: dict[str, Any], output: dict[str, Any]) -> None:
    output = mutate(output)
    platform_of(output, "xiaohongshu")["hashtags"][0] = "内容运营"
    assert not verdicts(facts, output)["G4-2"]["passed"]


def test_g4_3_cross_platform_similarity(facts: dict[str, Any], output: dict[str, Any]) -> None:
    output = mutate(output)
    wechat = platform_of(output, "wechat")
    weibo = platform_of(output, "weibo")
    texts = [section["text"] for section in wechat["sections"]]
    weibo["sections"] = [
        {"label": "观点", "text": texts[0]},
        {"label": "展开", "text": texts[1]},
        {"label": "收束", "text": texts[2]},
    ]
    metrics = after_metrics(facts, output)
    assert metrics["max_similarity"] > 0.75
    assert not verdicts(facts, output)["G4-3"]["passed"]


def test_g4_4_action_word_in_last_section(facts: dict[str, Any], output: dict[str, Any]) -> None:
    output = mutate(output)
    xiaohongshu = platform_of(output, "xiaohongshu")
    xiaohongshu["sections"][-1]["text"] = "这篇笔记到这里就写完了，后面还有更多内容慢慢更新。"
    assert not verdicts(facts, output)["G4-4"]["passed"]


def test_g4_5_titles_must_be_unique(facts: dict[str, Any], output: dict[str, Any]) -> None:
    output = mutate(output)
    platform_of(output, "weibo")["title"] = platform_of(output, "wechat")["title"]
    assert not verdicts(facts, output)["G4-5"]["passed"]


def test_g5_1_change_count(facts: dict[str, Any], output: dict[str, Any]) -> None:
    output = mutate(output)
    output["change_log"] = output["change_log"][:1]
    assert not verdicts(facts, output)["G5-1"]["passed"]


def test_g5_2_before_must_be_source_substring(
    facts: dict[str, Any], output: dict[str, Any]
) -> None:
    output = mutate(output)
    output["change_log"][0]["before"] = "这句话原稿里没有"
    assert not verdicts(facts, output)["G5-2"]["passed"]


def test_g5_2_platform_must_be_requested(facts: dict[str, Any], output: dict[str, Any]) -> None:
    output = mutate(output)
    output["change_log"][0]["platform"] = "linkedin"
    assert not verdicts(facts, output)["G5-2"]["passed"]


def test_g5_3_reason_length(facts: dict[str, Any], output: dict[str, Any]) -> None:
    output = mutate(output)
    output["change_log"][0]["reason"] = "改"
    assert not verdicts(facts, output)["G5-3"]["passed"]


def test_g5_4_changes_cover_all_platforms(
    facts: dict[str, Any], output: dict[str, Any]
) -> None:
    output = mutate(output)
    output["change_log"] = [
        item for item in output["change_log"] if item["platform"] != "weibo"
    ]
    output["change_log"].append(
        {"platform": "wechat", "before": "迁移说明见", "after": "迁移说明在", "reason": "调整措辞"}
    )
    assert not verdicts(facts, output)["G5-4"]["passed"]


def test_g6_1_summary_needs_anchors(facts: dict[str, Any], output: dict[str, Any]) -> None:
    output = mutate(output)
    output["strategy_summary"] = output["strategy_summary"].replace("原稿链接 1 条", "原稿有链接")
    assert not verdicts(facts, output)["G6-1"]["passed"]


def test_g6_2_checks_and_risks(facts: dict[str, Any], output: dict[str, Any]) -> None:
    output = mutate(output)
    output["checks"] = output["checks"][:1]
    assert not verdicts(facts, output)["G6-2"]["passed"]


def test_g6_3_narrative_banned_terms(facts: dict[str, Any], output: dict[str, Any]) -> None:
    output = mutate(output)
    output["strategy_summary"] += " 这是绝对稳妥的做法。"
    assert not verdicts(facts, output)["G6-3"]["passed"]


def test_g6_4_source_ids(facts: dict[str, Any], output: dict[str, Any]) -> None:
    output = mutate(output)
    output["source_ids"] = ["SRC-99"]
    assert not verdicts(facts, output)["G6-4"]["passed"]


def test_g7_1_report_sections(facts: dict[str, Any], output: dict[str, Any]) -> None:
    assert not verdicts(facts, output, report="# 空报告")["G7-1"]["passed"]


def test_g7_2_platform_table_rows(facts: dict[str, Any], output: dict[str, Any]) -> None:
    report = render_report(facts, output, [], "CRW-TEST")
    rows = [line for line in report.splitlines() if line.startswith("| P-")]
    assert len(rows) == 3
    assert not verdicts(facts, output, report="")["G7-2"]["passed"]


def test_similarity_helpers_are_symmetric(output: dict[str, Any]) -> None:
    wechat = platform_of(output, "wechat")["sections"]
    weibo = platform_of(output, "weibo")["sections"]
    left = "".join(section["text"] for section in wechat)
    right = "".join(section["text"] for section in weibo)
    assert similarity(left, right) == similarity(right, left)
    assert similarity(left, left) == 1.0


def test_metrics_report_body_total(output: dict[str, Any], facts: dict[str, Any]) -> None:
    metrics = after_metrics(facts, output)
    assert metrics["body_total"] == sum(row["body_chars"] for row in metrics["rows"])
    assert json.dumps(metrics["pairs"], ensure_ascii=False)
