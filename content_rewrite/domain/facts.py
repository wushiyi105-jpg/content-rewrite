"""Deterministic measurement of the source draft and platform targets."""
from __future__ import annotations

import hashlib
import re
import unicodedata
from typing import Any

from content_rewrite.domain import spec

NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*%?")
LINK_RE = re.compile(r"https?://[^\s，。；、）)\]】]+")
LATIN_RE = re.compile(r"[A-Za-z0-9]+(?:[._%+-][A-Za-z0-9]+)*")


class FactsError(ValueError):
    """Raised when the source draft or platform targets cannot be measured."""


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def count_chars(text: str) -> int:
    """Count CJK characters plus latin/number tokens; punctuation and spaces do not count."""
    if not isinstance(text, str):
        raise FactsError("text must be a string")
    tokens = LATIN_RE.findall(text)
    rest = LATIN_RE.sub(" ", text)
    cjk = sum(1 for ch in rest if unicodedata.category(ch)[0] not in ("P", "Z", "S", "C"))
    return cjk + len(tokens)


def numbers_in(text: str) -> list[str]:
    return NUMBER_RE.findall(text or "")


def links_in(text: str) -> list[str]:
    return LINK_RE.findall(text or "")


def split_paragraphs(body: str) -> list[str]:
    parts = [item.strip() for item in re.split(r"\n\s*\n", body or "")]
    return [item for item in parts if item]


def _need_text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise FactsError(f"{field} must be a non-empty string")
    return value.strip()


def _normalize_sources(raw: Any) -> list[dict[str, str]]:
    if not isinstance(raw, list) or not raw:
        raise FactsError("sources must be a non-empty array")
    seen: set[str] = set()
    result: list[dict[str, str]] = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise FactsError(f"sources[{index}] must be an object")
        source_id = _need_text(item.get("id", ""), f"sources[{index}].id")
        if not source_id.startswith("SRC-"):
            raise FactsError(f"sources[{index}].id must start with SRC-")
        if source_id in seen:
            raise FactsError(f"duplicate source id: {source_id}")
        seen.add(source_id)
        result.append(
            {
                "id": source_id,
                "name": _need_text(item.get("name"), f"sources[{index}].name"),
                "version": _need_text(item.get("version"), f"sources[{index}].version"),
            }
        )
    return result


def _normalize_platforms(raw: Any) -> list[str]:
    if not isinstance(raw, list) or not raw:
        raise FactsError("facts.platforms must be a non-empty array")
    if len(raw) > spec.PLATFORMS_MAX:
        raise FactsError(f"facts.platforms supports at most {spec.PLATFORMS_MAX} platforms")
    result: list[str] = []
    for index, item in enumerate(raw):
        platform = _need_text(item, f"facts.platforms[{index}]")
        if platform not in spec.PLATFORMS:
            raise FactsError(f"unknown platform: {platform}")
        if platform in result:
            raise FactsError(f"duplicate platform: {platform}")
        result.append(platform)
    return result


def compute_facts(case: dict[str, Any]) -> dict[str, Any]:
    facts = case.get("facts")
    if not isinstance(facts, dict) or not facts:
        raise FactsError("facts must be a non-empty object")
    source_raw = facts.get("source")
    if not isinstance(source_raw, dict):
        raise FactsError("facts.source must be an object")
    source_title = _need_text(source_raw.get("title"), "facts.source.title")
    source_body = _need_text(source_raw.get("body"), "facts.source.body")
    paragraphs = split_paragraphs(source_body)
    if len(paragraphs) < 3:
        raise FactsError("facts.source.body must contain at least three paragraphs")
    platforms = _normalize_platforms(facts.get("platforms"))
    sources = _normalize_sources(case.get("sources"))
    audience = _need_text(facts.get("target_audience"), "facts.target_audience")
    goal = _need_text(facts.get("goal"), "facts.goal")
    must_keep_raw = facts.get("must_keep", [])
    if not isinstance(must_keep_raw, list):
        raise FactsError("facts.must_keep must be an array")
    must_keep = [_need_text(item, "facts.must_keep[]") for item in must_keep_raw]
    missing_keep = [term for term in must_keep if term not in source_body]
    if missing_keep:
        raise FactsError("must_keep terms absent from source: " + ", ".join(missing_keep))

    number_tokens: list[str] = []
    for token in numbers_in(source_body):
        if token not in number_tokens:
            number_tokens.append(token)
    link_urls: list[str] = []
    for url in links_in(source_body):
        if url not in link_urls:
            link_urls.append(url)

    title_chars = count_chars(source_title)
    body_chars = count_chars(source_body)
    anchors = [
        f"原稿标题 {title_chars} 字",
        f"原稿正文 {body_chars} 字",
        f"目标平台 {len(platforms)} 个",
        f"原稿数字 {len(number_tokens)} 个",
        f"原稿链接 {len(link_urls)} 条",
    ]
    return {
        "source_title": source_title,
        "source_body": source_body,
        "source_paragraphs": paragraphs,
        "source_title_chars": title_chars,
        "source_body_chars": body_chars,
        "source_paragraph_count": len(paragraphs),
        "platforms": platforms,
        "profiles": [spec.platform_profile(item) for item in platforms],
        "audience": audience,
        "goal": goal,
        "must_keep": must_keep,
        "number_tokens": number_tokens,
        "link_urls": link_urls,
        "sources": sources,
        "anchors": anchors,
        "counts": {
            "platforms": len(platforms),
            "numbers": len(number_tokens),
            "links": len(link_urls),
            "paragraphs": len(paragraphs),
        },
    }


def draft_text(facts: dict[str, Any]) -> str:
    """Stable text form used for the report id seed."""
    parts = [
        facts["source_title"],
        facts["source_body"],
        ",".join(facts["platforms"]),
        facts["audience"],
        facts["goal"],
        *facts["must_keep"],
        *facts["number_tokens"],
        *facts["link_urls"],
    ]
    return "\n".join(parts)


def trace_text(facts: dict[str, Any]) -> str:
    parts = [
        f"source_title_chars={facts['source_title_chars']}",
        f"source_body_chars={facts['source_body_chars']}",
        f"source_paragraph_count={facts['source_paragraph_count']}",
        "platforms=" + ",".join(facts["platforms"]),
        "numbers=" + ",".join(facts["number_tokens"]),
        "links=" + ",".join(facts["link_urls"]),
        "anchors=" + "|".join(facts["anchors"]),
    ]
    return "\n".join(parts)


__all__ = [
    "FactsError",
    "compute_facts",
    "count_chars",
    "draft_text",
    "links_in",
    "numbers_in",
    "sha256_text",
    "split_paragraphs",
    "trace_text",
]
