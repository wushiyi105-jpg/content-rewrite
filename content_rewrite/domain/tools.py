"""Read-only evidence tools for the multi-platform rewrite package."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import Any

from content_rewrite.domain import spec
from content_rewrite.domain.facts import count_chars, links_in, numbers_in

TOOL_VERSION = "1.0"
TOOL_STEP_LIMIT = 5


class ToolError(ValueError):
    """Unknown tool, bad arguments or unavailable object."""


class ToolNotFoundError(ToolError):
    """The requested tool is not registered."""


class ToolArgumentError(ToolError):
    """Arguments do not match the tool contract."""


def _sha(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _str(args: dict[str, Any], key: str) -> str:
    value = args.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ToolArgumentError(f"argument {key} must be a non-empty string")
    return value.strip()


def _int(args: dict[str, Any], key: str) -> int:
    value = args.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ToolArgumentError(f"argument {key} must be an integer")
    return value


def _only(args: dict[str, Any], keys: tuple[str, ...]) -> None:
    extra = [key for key in args if key not in keys]
    if extra:
        raise ToolArgumentError(f"unexpected arguments: {sorted(extra)}")


class ToolRegistry:
    """Deterministic read-only view over the recomputed multi-platform facts."""

    def __init__(
        self, facts: dict[str, Any], source_refs: list[dict[str, Any]] | None = None
    ) -> None:
        self.facts = facts
        self.source_refs = source_refs or facts.get("sources", [])
        self._profiles = {row["platform"]: row for row in facts["profiles"]}
        self._tools: dict[str, tuple[str, Callable[[dict[str, Any]], dict[str, Any]]]] = {
            "rewrite_overview": (
                "总览：原稿标题/正文字数、段落数、目标平台、数字/链接/保留短语与五个锚点",
                self._overview,
            ),
            "platform_detail": (
                "按平台 id 读取结构、标题/正文/标签窗口、链接触达规则、语气与保留要求",
                self._platform,
            ),
            "paragraph_detail": (
                "按 1 起的段号读取原稿段落原文、字数、数字、链接与 must_keep 命中",
                self._paragraph,
            ),
            "fact_check": (
                "读取逐平台事实约束矩阵：数字全保留、链接按平台规则、must_keep 全保留",
                self._facts,
            ),
            "similarity_guide": (
                "读取跨平台差异化上限、标题去重要求、行动词与平台对约束",
                self._similarity,
            ),
            "structure_detail": (
                "读取全部平台的结构标签顺序、分节下限与标签数量窗口",
                self._structure,
            ),
            "rewrite_candidates": (
                "按平台给出原稿、窗口、保留项与改写方向，不生成成稿",
                self._candidates,
            ),
        }

    def describe(self) -> list[dict[str, Any]]:
        return [
            {"name": name, "description": desc} for name, (desc, _) in sorted(self._tools.items())
        ]

    def call(self, name: Any, args: Any) -> dict[str, Any]:
        if not isinstance(name, str) or name not in self._tools:
            raise ToolNotFoundError(f"unknown tool: {name!r}")
        if not isinstance(args, dict):
            raise ToolArgumentError("arguments must be an object")
        _, handler = self._tools[name]
        observation = handler(args)
        return {
            "tool": name,
            "args": args,
            "observation": observation,
            "observation_sha256": _sha(observation),
        }

    def _overview(self, args: dict[str, Any]) -> dict[str, Any]:
        _only(args, ())
        facts = self.facts
        return {
            "case_id": facts.get("case_id", ""),
            "source_title": facts["source_title"],
            "source_title_chars": facts["source_title_chars"],
            "source_body_chars": facts["source_body_chars"],
            "paragraph_count": facts["source_paragraph_count"],
            "platforms": [
                {"platform": item["platform"], "label": item["label"]}
                for item in facts["profiles"]
            ],
            "audience": facts["audience"],
            "goal": facts["goal"],
            "counts": dict(facts["counts"]),
            "number_tokens": list(facts["number_tokens"]),
            "link_urls": list(facts["link_urls"]),
            "must_keep": list(facts["must_keep"]),
            "source_ids": [item["id"] for item in facts["sources"]],
            "anchors": list(facts["anchors"]),
        }

    def _platform(self, args: dict[str, Any]) -> dict[str, Any]:
        platform = _str(args, "platform")
        _only(args, ("platform",))
        profile = self._profiles.get(platform)
        if profile is None:
            raise ToolArgumentError(f"unknown platform: {platform}")
        return {
            "platform": profile["platform"],
            "label": profile["label"],
            "structure": list(profile["structure"]),
            "title_range": list(profile["title_range"]),
            "body_range": list(profile["body_range"]),
            "hashtag_range": list(profile["hashtag_range"]),
            "allows_links": profile["allows_links"],
            "tone": profile["tone"],
            "must_keep": list(self.facts["must_keep"]),
            "number_tokens": list(self.facts["number_tokens"]),
            "link_rule": (
                "必须原样保留原稿全部链接"
                if profile["allows_links"]
                else "正文不得出现任何链接"
            ),
        }

    def _paragraph(self, args: dict[str, Any]) -> dict[str, Any]:
        index = _int(args, "paragraph_index")
        _only(args, ("paragraph_index",))
        paragraphs = self.facts["source_paragraphs"]
        if index < 1 or index > len(paragraphs):
            raise ToolArgumentError(f"paragraph_index out of range: {index}")
        text = paragraphs[index - 1]
        keep = [term for term in self.facts["must_keep"] if term in text]
        return {
            "paragraph_index": index,
            "text": text,
            "chars": count_chars(text),
            "number_tokens": numbers_in(text),
            "link_urls": links_in(text),
            "must_keep_hits": keep,
        }

    def _facts(self, args: dict[str, Any]) -> dict[str, Any]:
        _only(args, ())
        rows = []
        for profile in self.facts["profiles"]:
            rows.append(
                {
                    "platform": profile["platform"],
                    "label": profile["label"],
                    "number_tokens": list(self.facts["number_tokens"]),
                    "must_keep": list(self.facts["must_keep"]),
                    "allows_links": profile["allows_links"],
                    "link_rule": (
                        "必须原样保留原稿全部链接"
                        if profile["allows_links"]
                        else "正文不得出现任何链接"
                    ),
                    "body_range": list(profile["body_range"]),
                }
            )
        return {
            "platforms": rows,
            "number_count": len(self.facts["number_tokens"]),
            "link_count": len(self.facts["link_urls"]),
            "must_keep_count": len(self.facts["must_keep"]),
            "rule": "成稿不得新增原稿没有的数字；允许链接的平台必须保留全部链接",
        }

    def _similarity(self, args: dict[str, Any]) -> dict[str, Any]:
        _only(args, ())
        platforms = [item["platform"] for item in self.facts["profiles"]]
        pairs = [
            {"left": left, "right": right}
            for index, left in enumerate(platforms)
            for right in platforms[index + 1 :]
        ]
        return {
            "similarity_max": spec.SIMILARITY_MAX,
            "titles_must_be_unique": True,
            "action_words": list(spec.ACTION_WORDS),
            "pairs": pairs,
            "rule": "跨平台正文二元组相似度不得超过上限；标题不得重复；最后一节必须含行动词",
        }

    def _structure(self, args: dict[str, Any]) -> dict[str, Any]:
        _only(args, ())
        return {
            "platforms": [
                {
                    "platform": item["platform"],
                    "label": item["label"],
                    "structure": list(item["structure"]),
                    "section_min_chars": spec.SECTION_MIN_CHARS,
                    "hashtag_range": list(item["hashtag_range"]),
                }
                for item in self.facts["profiles"]
            ],
            "change_log_range": [spec.CHANGES_MIN, spec.CHANGES_MAX],
            "summary_range": [spec.SUMMARY_MIN, spec.SUMMARY_MAX],
        }

    def _candidates(self, args: dict[str, Any]) -> dict[str, Any]:
        _only(args, ())
        rows = []
        for profile in self.facts["profiles"]:
            platform = profile["platform"]
            rows.append(
                {
                    "platform": platform,
                    "label": profile["label"],
                    "original": {
                        "title": self.facts["source_title"],
                        "body": self.facts["source_body"],
                    },
                    "title_range": list(profile["title_range"]),
                    "body_range": list(profile["body_range"]),
                    "structure": list(profile["structure"]),
                    "allows_links": profile["allows_links"],
                    "must_keep": list(self.facts["must_keep"]),
                    "direction": self._direction(platform),
                }
            )
        return {
            "platforms": rows,
            "change_count": [spec.CHANGES_MIN, spec.CHANGES_MAX],
            "note": "候选只给方向；最终各平台标题、分节正文、标签与改动说明由模型一次给出",
        }

    @staticmethod
    def _direction(platform: str) -> str:
        return {
            "wechat": (
                "完整叙事：引子讲清变化，背景交代旧流程，要点给范围与迁移细节，行动给试用建议"
            ),
            "xiaohongshu": (
                "第一人称体验：钩子先给结论，体验写具体痛点，清单给三步做法，互动引导评论收藏"
            ),
            "weibo": "短评：一句观点，两条支撑，一句收束，控制在一百七十字内",
            "linkedin": "结论先行：给同行一条可迁移做法，论据克制，结尾邀请交流",
            "shortvideo": "口播：前三秒钩子，冲突具体，解法清楚，号召明确",
        }[platform]


__all__ = [
    "TOOL_STEP_LIMIT",
    "TOOL_VERSION",
    "ToolArgumentError",
    "ToolError",
    "ToolNotFoundError",
    "ToolRegistry",
]
