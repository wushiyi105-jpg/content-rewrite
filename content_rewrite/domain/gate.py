"""Program gates for the multi-platform package."""
from __future__ import annotations

from typing import Any

from content_rewrite.domain import spec
from content_rewrite.domain.facts import count_chars, links_in, numbers_in


class GateFailure(ValueError):
    """Raised when one or more gates fail; carries the per-gate verdicts."""

    def __init__(self, gates: list[dict[str, Any]]) -> None:
        failed = [item["gate"] for item in gates if not item["passed"]]
        super().__init__("gates failed: " + ", ".join(failed))
        self.gates = gates


def _bigrams(text: str) -> set[str]:
    clean = "".join(ch for ch in text if not ch.isspace())
    return {clean[index : index + 2] for index in range(len(clean) - 1)}


def similarity(left: str, right: str) -> float:
    a, b = _bigrams(left), _bigrams(right)
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def platform_items(output: dict[str, Any]) -> list[dict[str, Any]]:
    items = output.get("platforms")
    if not isinstance(items, list):
        return []
    return [item for item in items if isinstance(item, dict)]


def platform_body(item: dict[str, Any]) -> str:
    sections = item.get("sections")
    if not isinstance(sections, list):
        return ""
    texts = [
        str(section.get("text", "")).strip()
        for section in sections
        if isinstance(section, dict)
    ]
    return "\n\n".join(text for text in texts if text)


def after_metrics(facts: dict[str, Any], output: dict[str, Any]) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for item in platform_items(output):
        platform = str(item.get("platform", ""))
        profile = spec.platform_profile(platform) if platform in spec.PLATFORMS else None
        sections = item.get("sections") if isinstance(item.get("sections"), list) else []
        pairs = [
            (str(section.get("label", "")), str(section.get("text", "")))
            for section in sections
            if isinstance(section, dict)
        ]
        labels = [label for label, _ in pairs]
        texts = [text for _, text in pairs]
        title = str(item.get("title", ""))
        body = platform_body(item)
        hashtags = [str(tag) for tag in item.get("hashtags", []) if isinstance(tag, str)]
        claims = item.get("char_claims") if isinstance(item.get("char_claims"), dict) else {}
        rows.append(
            {
                "platform": platform,
                "label": profile["label"] if profile else platform,
                "profile": profile,
                "title": title,
                "title_chars": count_chars(title),
                "body": body,
                "body_chars": count_chars(body),
                "sections": [
                    {"label": label, "text": text, "chars": count_chars(text)}
                    for label, text in zip(labels, texts, strict=True)
                ],
                "labels": labels,
                "hashtags": hashtags,
                "claims": {
                    "title_chars": claims.get("title_chars"),
                    "body_chars": claims.get("body_chars"),
                },
                "numbers": numbers_in(body),
                "links": links_in(body),
                "keep_missing": [term for term in facts["must_keep"] if term not in body],
            }
        )
    pairs: list[dict[str, Any]] = []
    max_similarity = 0.0
    for index, row in enumerate(rows):
        for other in rows[index + 1 :]:
            value = similarity(row["body"], other["body"])
            pairs.append({"left": row["platform"], "right": other["platform"], "value": value})
            max_similarity = max(max_similarity, value)
    titles = [row["title"].strip() for row in rows]
    return {
        "rows": rows,
        "pairs": pairs,
        "max_similarity": max_similarity,
        "unique_titles": len(set(titles)) == len(titles),
        "platform_count": len(rows),
        "body_total": sum(row["body_chars"] for row in rows),
    }


def _gate(number: str, passed: bool, note: str) -> dict[str, Any]:
    return {"gate": number, "passed": bool(passed), "note": note}


def _contains_banned(text: str) -> list[str]:
    hits = [term for term in spec.BANNED_TERMS if term in text]
    hits.extend(term for term in spec.FORBIDDEN_PHRASES if term in text)
    return hits


def run_gates(
    facts: dict[str, Any],
    output: dict[str, Any],
    report_md: str,
) -> list[dict[str, Any]]:
    metrics = after_metrics(facts, output)
    declared = [str(item) for item in output.get("platform_ids", [])]
    source_facts = output.get("source_facts") or {}
    gates: list[dict[str, Any]] = []

    # --- G1: echo of program-measured source facts ---
    gates.append(
        _gate(
            "G1-1",
            source_facts.get("title_chars") == facts["source_title_chars"],
            f"声明 {source_facts.get('title_chars')} / 实测 {facts['source_title_chars']}",
        )
    )
    gates.append(
        _gate(
            "G1-2",
            source_facts.get("body_chars") == facts["source_body_chars"],
            f"声明 {source_facts.get('body_chars')} / 实测 {facts['source_body_chars']}",
        )
    )
    gates.append(
        _gate(
            "G1-3",
            source_facts.get("paragraph_count") == facts["source_paragraph_count"],
            f"声明 {source_facts.get('paragraph_count')} / 实测 {facts['source_paragraph_count']}",
        )
    )
    gates.append(
        _gate(
            "G1-4",
            list(source_facts.get("number_tokens", [])) == facts["number_tokens"],
            "数字 " + "、".join(facts["number_tokens"]),
        )
    )
    gates.append(
        _gate(
            "G1-5",
            list(source_facts.get("link_urls", [])) == facts["link_urls"],
            "链接 " + ("、".join(facts["link_urls"]) or "无"),
        )
    )
    gates.append(
        _gate("G1-6", declared == facts["platforms"], "声明 " + "、".join(declared))
    )
    claim_bad = [
        row["platform"]
        for row in metrics["rows"]
        if row["claims"]["title_chars"] != row["title_chars"]
        or row["claims"]["body_chars"] != row["body_chars"]
    ]
    gates.append(
        _gate(
            "G1-7",
            not claim_bad,
            "全部一致" if not claim_bad else "不一致：" + "、".join(claim_bad),
        )
    )

    # --- G2: platform structure and length windows ---
    order_bad = [item for item in declared if item not in facts["platforms"]]
    missing = [item for item in facts["platforms"] if item not in declared]
    extra = [item for item in declared if item not in facts["platforms"]]
    row_platforms = [row["platform"] for row in metrics["rows"]]
    gates.append(
        _gate(
            "G2-1",
            not missing
            and not extra
            and not order_bad
            and len(declared) == len(set(declared))
            and row_platforms == declared,
            f"应覆盖 {len(facts['platforms'])} 个，实际 {len(metrics['rows'])} 个",
        )
    )
    structure_bad: list[str] = []
    for row in metrics["rows"]:
        profile = row["profile"]
        if profile is None or row["labels"] != profile["structure"]:
            structure_bad.append(row["platform"])
    gates.append(
        _gate(
            "G2-2",
            not structure_bad,
            "全部匹配" if not structure_bad else "不匹配：" + "、".join(structure_bad),
        )
    )
    section_bad = [
        row["platform"]
        for row in metrics["rows"]
        if not row["sections"]
        or any(not section["text"].strip() for section in row["sections"])
        or len({section["label"] for section in row["sections"]}) != len(row["sections"])
    ]
    gates.append(
        _gate(
            "G2-3",
            not section_bad,
            "分节非空且标签不重复" if not section_bad else "异常：" + "、".join(section_bad),
        )
    )
    title_bad: list[str] = []
    for row in metrics["rows"]:
        profile = row["profile"]
        if profile is None:
            title_bad.append(row["platform"])
            continue
        low, high = profile["title_range"]
        if not low <= row["title_chars"] <= high:
            title_bad.append(f"{row['platform']}({row['title_chars']})")
    gates.append(
        _gate(
            "G2-4",
            not title_bad,
            "全部在窗口内" if not title_bad else "越界：" + "、".join(title_bad),
        )
    )
    body_bad: list[str] = []
    for row in metrics["rows"]:
        profile = row["profile"]
        if profile is None:
            body_bad.append(row["platform"])
            continue
        low, high = profile["body_range"]
        if not low <= row["body_chars"] <= high:
            body_bad.append(f"{row['platform']}({row['body_chars']})")
    gates.append(
        _gate(
            "G2-5",
            not body_bad,
            "全部在窗口内" if not body_bad else "越界：" + "、".join(body_bad),
        )
    )
    short_sections = [
        f"{row['platform']}:{section['label']}"
        for row in metrics["rows"]
        for section in row["sections"]
        if section["chars"] < spec.SECTION_MIN_CHARS
    ]
    gates.append(
        _gate(
            "G2-6",
            not short_sections,
            "各节均达标" if not short_sections else "过短：" + "、".join(short_sections),
        )
    )

    # --- G3: fact fidelity ---
    number_bad = [
        row["platform"]
        for row in metrics["rows"]
        if any(token not in row["numbers"] for token in facts["number_tokens"])
    ]
    gates.append(
        _gate(
            "G3-1",
            not number_bad,
            "全部保留" if not number_bad else "缺失：" + "、".join(number_bad),
        )
    )
    link_bad: list[str] = []
    for row in metrics["rows"]:
        profile = row["profile"]
        if profile is None:
            link_bad.append(row["platform"])
            continue
        if profile["allows_links"]:
            if facts["link_urls"] and any(url not in row["links"] for url in facts["link_urls"]):
                link_bad.append(f"{row['platform']}(缺链接)")
        elif row["links"]:
            link_bad.append(f"{row['platform']}(不应含链接)")
    gates.append(
        _gate(
            "G3-2",
            not link_bad,
            "符合平台规则" if not link_bad else "违规：" + "、".join(link_bad),
        )
    )
    keep_bad = [
        f"{row['platform']}:{'、'.join(row['keep_missing'])}"
        for row in metrics["rows"]
        if row["keep_missing"]
    ]
    gates.append(
        _gate(
            "G3-3",
            not keep_bad,
            "全部保留" if not keep_bad else "缺失：" + "、".join(keep_bad),
        )
    )
    banned_bad = [
        f"{row['platform']}:{'、'.join(_contains_banned(row['body']))}"
        for row in metrics["rows"]
        if _contains_banned(row["body"])
    ]
    gates.append(
        _gate(
            "G3-4",
            not banned_bad,
            "无禁用词" if not banned_bad else "命中：" + "、".join(banned_bad),
        )
    )
    extra_numbers = [
        f"{row['platform']}:{'、'.join(sorted(set(row['numbers']) - set(facts['number_tokens'])))}"
        for row in metrics["rows"]
        if set(row["numbers"]) - set(facts["number_tokens"])
    ]
    gates.append(
        _gate(
            "G3-5",
            not extra_numbers,
            "无新增数字" if not extra_numbers else "新增：" + "、".join(extra_numbers),
        )
    )

    # --- G4: platform differentiation ---
    hashtag_bad: list[str] = []
    for row in metrics["rows"]:
        profile = row["profile"]
        if profile is None:
            hashtag_bad.append(row["platform"])
            continue
        low, high = profile["hashtag_range"]
        if not low <= len(row["hashtags"]) <= high:
            hashtag_bad.append(f"{row['platform']}({len(row['hashtags'])})")
    gates.append(
        _gate(
            "G4-1",
            not hashtag_bad,
            "全部在窗口内" if not hashtag_bad else "越界：" + "、".join(hashtag_bad),
        )
    )
    tag_bad: list[str] = []
    for row in metrics["rows"]:
        tags = row["hashtags"]
        if len(set(tags)) != len(tags):
            tag_bad.append(f"{row['platform']}(重复)")
        for tag in tags:
            if not tag.startswith("#") or " " in tag.strip() or len(tag.strip()) < 2:
                tag_bad.append(f"{row['platform']}(格式)")
                break
    gates.append(
        _gate(
            "G4-2",
            not tag_bad,
            "格式合法" if not tag_bad else "问题：" + "、".join(tag_bad),
        )
    )
    gates.append(
        _gate(
            "G4-3",
            metrics["max_similarity"] <= spec.SIMILARITY_MAX,
            f"最高相似度 {metrics['max_similarity'] * 100:.2f}%",
        )
    )
    ending_bad: list[str] = []
    for row in metrics["rows"]:
        if not row["sections"]:
            ending_bad.append(row["platform"])
            continue
        if not any(word in row["sections"][-1]["text"] for word in spec.ACTION_WORDS):
            ending_bad.append(row["platform"])
    gates.append(
        _gate(
            "G4-4",
            not ending_bad,
            "结尾均有行动指令" if not ending_bad else "缺失：" + "、".join(ending_bad),
        )
    )
    gates.append(
        _gate(
            "G4-5",
            metrics["unique_titles"],
            "标题互不重复" if metrics["unique_titles"] else "存在重复标题",
        )
    )

    # --- G5: change log ---
    changes = [item for item in output.get("change_log", []) if isinstance(item, dict)]
    gates.append(
        _gate(
            "G5-1",
            spec.CHANGES_MIN <= len(changes) <= spec.CHANGES_MAX,
            f"{len(changes)} 条（{spec.CHANGES_MIN}-{spec.CHANGES_MAX}）",
        )
    )
    haystack = facts["source_title"] + "\n" + facts["source_body"]
    change_bad: list[str] = []
    for index, change in enumerate(changes, start=1):
        if change.get("platform") not in facts["platforms"]:
            change_bad.append(f"C-{index:02d}(平台非法)")
        elif str(change.get("before", "")) not in haystack:
            change_bad.append(f"C-{index:02d}(片段不在原稿)")
    gates.append(
        _gate(
            "G5-2",
            not change_bad,
            "全部可追溯" if not change_bad else "问题：" + "、".join(change_bad),
        )
    )
    reason_bad = [
        f"C-{index:02d}"
        for index, change in enumerate(changes, start=1)
        if not spec.REASON_MIN <= count_chars(str(change.get("reason", ""))) <= spec.REASON_MAX
    ]
    gates.append(
        _gate(
            "G5-3",
            not reason_bad,
            "理由长度合法" if not reason_bad else "越界：" + "、".join(reason_bad),
        )
    )
    covered = {str(change.get("platform")) for change in changes}
    uncovered = [item for item in facts["platforms"] if item not in covered]
    gates.append(
        _gate(
            "G5-4",
            not uncovered,
            f"覆盖 {len(covered)}/{len(facts['platforms'])}"
            + ("" if not uncovered else "，缺：" + "、".join(uncovered)),
        )
    )

    # --- G6: narrative and self-check ---
    summary = str(output.get("strategy_summary", ""))
    summary_chars = count_chars(summary)
    missing_anchor = [anchor for anchor in facts["anchors"] if anchor not in summary]
    gates.append(
        _gate(
            "G6-1",
            spec.SUMMARY_MIN <= summary_chars <= spec.SUMMARY_MAX and not missing_anchor,
            f"{summary_chars} 字，缺锚点 {len(missing_anchor)} 条",
        )
    )
    checks = [str(item) for item in output.get("checks", []) if isinstance(item, str)]
    risks = [str(item) for item in output.get("risks", []) if isinstance(item, str)]
    check_ok = spec.CHECKS_MIN <= len(checks) <= spec.CHECKS_MAX and all(
        spec.CHECK_TEXT_MIN <= count_chars(item) <= spec.CHECK_TEXT_MAX for item in checks
    )
    risk_ok = spec.RISKS_MIN <= len(risks) <= spec.RISKS_MAX and all(
        spec.RISK_TEXT_MIN <= count_chars(item) <= spec.RISK_TEXT_MAX for item in risks
    )
    gates.append(
        _gate("G6-2", check_ok and risk_ok, f"checks {len(checks)} 条 / risks {len(risks)} 条")
    )
    narrative = " ".join([summary, *checks, *risks, *[row["title"] for row in metrics["rows"]]])
    banned = _contains_banned(narrative)
    gates.append(
        _gate("G6-3", not banned, "无禁用词" if not banned else "命中：" + "、".join(banned))
    )
    source_ids = [str(item) for item in output.get("source_ids", []) if isinstance(item, str)]
    known = {item["id"] for item in facts["sources"]}
    gates.append(
        _gate(
            "G6-4",
            1 <= len(source_ids) <= spec.SOURCE_IDS_MAX
            and set(source_ids) <= known
            and len(set(source_ids)) == len(source_ids),
            "、".join(source_ids) or "未引用来源",
        )
    )

    # --- G7: report integrity ---
    missing_sections = [item for item in spec.REPORT_SECTIONS if item not in report_md]
    gates.append(
        _gate(
            "G7-1",
            not missing_sections,
            "八节齐全" if not missing_sections else "缺：" + "、".join(missing_sections),
        )
    )
    table_rows = [line for line in report_md.splitlines() if line.startswith("| P-")]
    gates.append(
        _gate(
            "G7-2",
            len(table_rows) == metrics["platform_count"],
            f"表格 {len(table_rows)} 行 / 平台 {metrics['platform_count']} 个",
        )
    )

    assert len(gates) == len(spec.CHECK_LABELS), (len(gates), len(spec.CHECK_LABELS))
    return gates


__all__ = [
    "GateFailure",
    "after_metrics",
    "platform_body",
    "platform_items",
    "run_gates",
    "similarity",
]
