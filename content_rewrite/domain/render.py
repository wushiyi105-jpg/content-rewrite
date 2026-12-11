"""Markdown rendering for the multi-platform package."""
from __future__ import annotations

from typing import Any

from content_rewrite.domain import spec
from content_rewrite.domain.gate import after_metrics


def _cell(text: Any) -> str:
    value = str(text).replace("\r", " ").replace("\n", " ").replace("|", "／").strip()
    return value or "—"


def _window(pair: list[int]) -> str:
    return f"{pair[0]}-{pair[1]}"


def _judge(row: dict[str, Any], key: str) -> str:
    profile = row["profile"]
    if profile is None:
        return "未知平台"
    low, high = profile[key]
    value = row["title_chars"] if key == "title_range" else row["body_chars"]
    return "达标" if low <= value <= high else "越界"


def render_report(
    facts: dict[str, Any],
    output: dict[str, Any],
    gates: list[dict[str, Any]],
    report_id: str,
) -> str:
    metrics = after_metrics(facts, output)
    passed = sum(1 for item in gates if item["passed"])
    total = len(gates)
    lines: list[str] = []
    lines.append(f"# 多平台成稿包 {report_id}")
    lines.append("")
    lines.append(f"- 策略版本：`{spec.POLICY_VERSION}`")
    lines.append(f"- 目标读者：{facts['audience']}")
    lines.append(f"- 目标：{facts['goal']}")
    lines.append(f"- 平台：{metrics['platform_count']} 个")
    lines.append("")
    lines.append(spec.REPORT_SECTIONS[0])
    lines.append("")
    lines.append(
        f"原稿 {facts['source_body_chars']} 字（{facts['source_paragraph_count']} 段），"
        f"拆成 {metrics['platform_count']} 个平台版本，合计正文 {metrics['body_total']} 字。"
    )
    budget = "、".join(
        f"{row['label']} {row['title_chars']}/{row['body_chars']} 字" for row in metrics["rows"]
    )
    lines.append(f"各平台字数：{budget}。")
    lines.append(f"程序门禁 {passed}/{total} 通过，改动 {len(output['change_log'])} 条。")
    lines.append("")
    lines.append(spec.REPORT_SECTIONS[1])
    lines.append("")
    lines.append("| 项目 | 实测值 |")
    lines.append("| --- | --- |")
    title_chars = facts["source_title_chars"]
    lines.append(f"| 原稿标题 | {_cell(facts['source_title'])}（{title_chars} 字） |")
    lines.append(f"| 原稿正文 | {facts['source_body_chars']} 字 |")
    lines.append(f"| 段落数 | {facts['source_paragraph_count']} |")
    numbers = "、".join(facts["number_tokens"]) or "无"
    links = "、".join(facts["link_urls"]) or "无"
    lines.append(f"| 数字 token | {numbers} |")
    lines.append(f"| 链接 | {_cell(links)} |")
    lines.append(f"| must_keep | {_cell('、'.join(facts['must_keep']))} |")
    lines.append("")
    lines.append(spec.REPORT_SECTIONS[2])
    lines.append("")
    lines.append("| 编号 | 平台 | 结构 | 标题窗口 | 正文窗口 | 标签窗口 | 判定 |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- |")
    for index, row in enumerate(metrics["rows"], start=1):
        profile = row["profile"] or {}
        lines.append(
            f"| P-{index:02d} | {row['label']}（{row['platform']}） | "
            f"{'/'.join(profile.get('structure', []))} | "
            f"{_window(profile.get('title_range', [0, 0]))} | "
            f"{_window(profile.get('body_range', [0, 0]))} | "
            f"{_window(profile.get('hashtag_range', [0, 0]))} | "
            f"{_judge(row, 'title_range')}／{_judge(row, 'body_range')} |"
        )
    lines.append("")
    lines.append(spec.REPORT_SECTIONS[3])
    lines.append("")
    for index, row in enumerate(metrics["rows"], start=1):
        lines.append(f"### P-{index:02d} {row['label']}（{row['platform']}）")
        lines.append("")
        lines.append(f"**标题**：{row['title']}（{row['title_chars']} 字）")
        lines.append("")
        for section in row["sections"]:
            lines.append(f"- **{section['label']}**（{section['chars']} 字）：{section['text']}")
        lines.append("")
        tags = " ".join(row["hashtags"]) or "无"
        lines.append(f"**标签**：{tags}")
        lines.append("")
    lines.append(spec.REPORT_SECTIONS[4])
    lines.append("")
    lines.append("| 平台 | 声明标题 | 实测标题 | 声明正文 | 实测正文 | 正文窗口 | 判定 |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- |")
    for row in metrics["rows"]:
        profile = row["profile"] or {}
        window = _window(profile.get("body_range", [0, 0]))
        lines.append(
            f"| {row['label']}（{row['platform']}） | {row['claims']['title_chars']} | "
            f"{row['title_chars']} | {row['claims']['body_chars']} | {row['body_chars']} | "
            f"{window} | {_judge(row, 'body_range')} |"
        )
    lines.append("")
    lines.append(spec.REPORT_SECTIONS[5])
    lines.append("")
    lines.append("| 平台对 | 相似度 | 上限 | 判定 |")
    lines.append("| --- | --- | --- | --- |")
    for pair in metrics["pairs"]:
        verdict = "达标" if pair["value"] <= spec.SIMILARITY_MAX else "过高"
        lines.append(
            f"| {pair['left']} × {pair['right']} | {pair['value'] * 100:.2f}% | "
            f"{spec.SIMILARITY_MAX * 100:.0f}% | {verdict} |"
        )
    if not metrics["pairs"]:
        lines.append("| 单平台 | 0.00% | 75% | 达标 |")
    lines.append("")
    lines.append(
        f"最高相似度 {metrics['max_similarity'] * 100:.2f}%；"
        f"标题{'互不重复' if metrics['unique_titles'] else '存在重复'}。"
    )
    lines.append("")
    lines.append(spec.REPORT_SECTIONS[6])
    lines.append("")
    lines.append("| 编号 | 平台 | 原稿片段 | 成稿句子 | 理由 |")
    lines.append("| --- | --- | --- | --- | --- |")
    for index, change in enumerate(output["change_log"], start=1):
        lines.append(
            f"| C-{index:02d} | {change['platform']} | {_cell(change['before'])} | "
            f"{_cell(change['after'])} | {_cell(change['reason'])} |"
        )
    lines.append("")
    lines.append(spec.REPORT_SECTIONS[7])
    lines.append("")
    lines.append("| 门禁 | 说明 | 结果 |")
    lines.append("| --- | --- | --- |")
    for item in gates:
        lines.append(
            f"| {item['gate']} | {_cell(spec.CHECK_LABELS[item['gate']])} | "
            f"{'通过' if item['passed'] else '未通过'}：{_cell(item['note'])} |"
        )
    lines.append("")
    lines.append("风险与限制：")
    lines.append("")
    for item in output["risks"]:
        lines.append(f"- {item.strip()}")
    lines.append("")
    sources = "；".join(
        f"{src['id']} {src['name']}（{src['version']}）" for src in facts["sources"]
    )
    lines.append("来源：" + sources)
    lines.append("")
    lines.append(
        "说明：字数、窗口、数字、链接、结构与相似度全部由程序测算；模型只产出成稿文本与改动说明，"
        "任一硬指标越界即整份退回。"
    )
    lines.append("")
    return "\n".join(lines)


def render_package(facts: dict[str, Any], output: dict[str, Any]) -> str:
    metrics = after_metrics(facts, output)
    lines: list[str] = [f"package: {facts['goal']}", ""]
    for index, row in enumerate(metrics["rows"], start=1):
        lines.append(f"## P-{index:02d} {row['platform']} {row['label']}")
        lines.append(f"title: {row['title']}")
        lines.append(f"sections: {' / '.join(row['labels'])}")
        for section in row["sections"]:
            lines.append("")
            lines.append(f"[{section['label']}] {section['text']}")
        lines.append("")
        lines.append(f"hashtags: {' '.join(row['hashtags']) or '-'}")
        lines.append(
            f"chars: title={row['title_chars']} body={row['body_chars']} "
            f"window={_window((row['profile'] or {}).get('body_range', [0, 0]))}"
        )
        lines.append("")
    lines.append(
        f"counts: platforms={metrics['platform_count']} numbers={len(facts['number_tokens'])} "
        f"links={len(facts['link_urls'])} body_total={metrics['body_total']}"
    )
    return "\n".join(lines) + "\n"


def package_bytes(facts: dict[str, Any], output: dict[str, Any]) -> int:
    return len(render_package(facts, output).encode("utf-8"))


__all__ = ["package_bytes", "render_package", "render_report"]
