"""Runtime model call for content_rewrite (OpenAI compatible, single request)."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

from content_rewrite.domain import spec

ENV_BASE_URL = "CONTENT_REWRITE_MODEL_BASE_URL"
ENV_API_KEY = "CONTENT_REWRITE_MODEL_API_KEY"
ENV_MODEL = "CONTENT_REWRITE_MODEL_NAME"
ENV_TIMEOUT = "CONTENT_REWRITE_MODEL_TIMEOUT"

SOURCE_FACT_FIELDS = ("title_chars", "body_chars", "paragraph_count", "number_tokens", "link_urls")
PLATFORM_FIELDS = ("platform", "title", "sections", "hashtags", "char_claims")
SECTION_FIELDS = ("label", "text")
CLAIM_FIELDS = ("title_chars", "body_chars")
CHANGE_FIELDS = ("platform", "before", "after", "reason")


class ModelConfigError(RuntimeError):
    """Raised when the model endpoint or credentials are not configured."""


class ModelTimeoutError(RuntimeError):
    """Raised when the model call exceeds the configured timeout."""


class ModelHTTPError(RuntimeError):
    """Raised when the model endpoint returns a non-200 response."""


class ModelOutputError(ValueError):
    """Raised when the model payload is not a valid package envelope."""


SYSTEM_PROMPT = """你是中文多平台内容编辑。用户给你一份原稿、目标读者与目标，以及若干平台的
结构要求与字数窗口，还有程序已经算好的原稿硬事实。你要为每个平台写一版可直接发布的成稿，
严格按以下规则输出 JSON，不要输出任何解释文字：
1. 顶层只输出 platform_ids、source_facts、platforms、change_log、strategy_summary、
   checks、risks、source_ids，不要新增其他字段。
2. platform_ids 按输入顺序照抄请求的平台；platforms 数组每个平台一项，platform 值照抄输入。
3. source_facts 必须逐项照抄输入硬事实：原稿标题字数、正文字数、段落数、数字 token 列表、
   链接列表。不得自行重算或改动任一数值。
4. 每个平台都必须严格按该平台的结构标签顺序分节；sections 的 label 照抄结构标签，
   text 是该节正文，每节不少于 20 字；正文由各节用空行连接，不要另外输出整段正文。
5. 每个平台标题字数、正文字数必须落在该平台窗口内；char_claims 写你成稿的标题字数与正文字数，
   必须与实测一致（程序会逐字重算）。
6. 原稿正文里的每个数字必须原样出现在每个平台的正文里；不得新增原稿没有的数字。
7. 链接只能出现在允许链接的平台（见输入 allows_links）；允许链接的平台必须原样保留原稿链接，
   不允许链接的平台正文不得出现任何链接。
8. 每个平台的正文都必须包含输入 must_keep 里的全部短语。
9. 各平台话题标签数量落在平台窗口内；标签以 # 开头、不含空格、不重复；不需要标签的平台给空数组。
10. 三个平台以上的成稿不得是同义改写：跨平台正文二元组相似度不得超过 0.75，标题不得重复；
    每个平台最后一节必须出现至少一个行动指令词（评论、收藏、转发、私信、预约、留言、关注、试试、报名）。
11. change_log 写 3 到 8 条，platform 必须是请求的平台之一；before 必须逐字摘自原稿；
    after 写成稿里的对应句子；reason 8 到 80 字；改动必须覆盖全部目标平台。
12. strategy_summary 120 到 400 字，必须原样包含输入的五个锚点句子，并说明平台差异取舍。
13. 标题、策略说明与自检不得出现极限词（最、第一、顶级、极致、绝对、永久、100%）与
    承诺话术（保证爆款、包上热门、稳赚不赔、零风险、刷量、必上榜）。
14. checks 写 2 到 4 条自检，每条 12 到 80 字；risks 写 2 到 3 条风险，每条 14 到 100 字。
15. source_ids 列 1 到 3 个输入 sources 里的 id，只能引用给定来源。
"""

SCHEMA_BLOCK = {
    "platform_ids": ["wechat"],
    "source_facts": {
        "title_chars": "int（照抄）",
        "body_chars": "int（照抄）",
        "paragraph_count": "int（照抄）",
        "number_tokens": ["string（照抄）"],
        "link_urls": ["string（照抄）"],
    },
    "platforms": [
        {
            "platform": "wechat",
            "title": "string",
            "sections": [{"label": "引子", "text": "string"}],
            "hashtags": ["#标签"],
            "char_claims": {"title_chars": "int", "body_chars": "int"},
        }
    ],
    "change_log": [
        {
            "platform": "wechat",
            "before": "string（原稿子串）",
            "after": "string",
            "reason": "string",
        }
    ],
    "strategy_summary": "string",
    "checks": ["string"],
    "risks": ["string"],
    "source_ids": ["SRC-01"],
}


def build_messages(facts: dict[str, Any]) -> list[dict[str, str]]:
    payload = {
        "source": {"title": facts["source_title"], "body": facts["source_body"]},
        "measured": {
            "title_chars": facts["source_title_chars"],
            "body_chars": facts["source_body_chars"],
            "paragraph_count": facts["source_paragraph_count"],
            "number_tokens": facts["number_tokens"],
            "link_urls": facts["link_urls"],
        },
        "audience": facts["audience"],
        "goal": facts["goal"],
        "platforms": facts["profiles"],
        "must_keep": facts["must_keep"],
        "anchors": facts["anchors"],
        "limits": {
            "section_min_chars": spec.SECTION_MIN_CHARS,
            "similarity_max": spec.SIMILARITY_MAX,
            "change_log": [spec.CHANGES_MIN, spec.CHANGES_MAX],
            "strategy_summary": [spec.SUMMARY_MIN, spec.SUMMARY_MAX],
        },
        "sources": facts["sources"],
        "output_schema": SCHEMA_BLOCK,
    }
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False, indent=2)},
    ]


def _need(value: Any, field: str, kind: type) -> Any:
    if not isinstance(value, kind):
        raise ModelOutputError(f"{field} must be {kind.__name__}")
    return value


def _int(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ModelOutputError(f"{field} must be an integer")
    return value


def _str_list(value: Any, field: str) -> list[str]:
    items = _need(value, field, list)
    if not all(isinstance(item, str) for item in items):
        raise ModelOutputError(f"{field} must be an array of strings")
    return items


def parse_output(content: str) -> dict[str, Any]:
    try:
        data = json.loads(content)
    except json.JSONDecodeError as exc:
        raise ModelOutputError(f"model output is not JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ModelOutputError("model output must be an object")
    for field in (
        "platform_ids",
        "source_facts",
        "platforms",
        "change_log",
        "strategy_summary",
        "checks",
        "risks",
        "source_ids",
    ):
        if field not in data:
            raise ModelOutputError(f"missing field: {field}")
    _str_list(data["platform_ids"], "platform_ids")
    _need(data["strategy_summary"], "strategy_summary", str)
    source_facts = _need(data["source_facts"], "source_facts", dict)
    for field in SOURCE_FACT_FIELDS:
        if field not in source_facts:
            raise ModelOutputError(f"source_facts missing {field}")
    for field in ("title_chars", "body_chars", "paragraph_count"):
        _int(source_facts[field], f"source_facts.{field}")
    for field in ("number_tokens", "link_urls"):
        _str_list(source_facts[field], f"source_facts.{field}")
    platforms = _need(data["platforms"], "platforms", list)
    if not platforms:
        raise ModelOutputError("platforms must not be empty")
    for index, item in enumerate(platforms):
        if not isinstance(item, dict):
            raise ModelOutputError(f"platforms[{index}] must be an object")
        for field in PLATFORM_FIELDS:
            if field not in item:
                raise ModelOutputError(f"platforms[{index}] missing {field}")
        _need(item["platform"], f"platforms[{index}].platform", str)
        _need(item["title"], f"platforms[{index}].title", str)
        sections = _need(item["sections"], f"platforms[{index}].sections", list)
        if not sections:
            raise ModelOutputError(f"platforms[{index}].sections must not be empty")
        for section_index, section in enumerate(sections):
            if not isinstance(section, dict):
                raise ModelOutputError(f"platforms[{index}].sections[{section_index}] not object")
            for field in SECTION_FIELDS:
                if field not in section:
                    raise ModelOutputError(
                        f"platforms[{index}].sections[{section_index}] missing {field}"
                    )
                _need(section[field], f"platforms[{index}].sections[{section_index}].{field}", str)
        _str_list(item["hashtags"], f"platforms[{index}].hashtags")
        claims = _need(item["char_claims"], f"platforms[{index}].char_claims", dict)
        for field in CLAIM_FIELDS:
            if field not in claims:
                raise ModelOutputError(f"platforms[{index}].char_claims missing {field}")
            _int(claims[field], f"platforms[{index}].char_claims.{field}")
    changes = _need(data["change_log"], "change_log", list)
    if not changes:
        raise ModelOutputError("change_log must not be empty")
    for index, item in enumerate(changes):
        if not isinstance(item, dict):
            raise ModelOutputError(f"change_log[{index}] must be an object")
        for field in CHANGE_FIELDS:
            if field not in item:
                raise ModelOutputError(f"change_log[{index}] missing {field}")
            _need(item[field], f"change_log[{index}].{field}", str)
    for field in ("checks", "risks", "source_ids"):
        _str_list(data[field], field)
    return data


class HttpTransport:
    """Single POST /chat/completions call; no retries, explicit failures."""

    def __init__(self, timeout: float | None = None) -> None:
        self.base_url = os.environ.get(ENV_BASE_URL, "").rstrip("/")
        self.api_key = os.environ.get(ENV_API_KEY, "")
        self.model = os.environ.get(ENV_MODEL, "")
        raw_timeout = os.environ.get(ENV_TIMEOUT, "30")
        try:
            self.timeout = float(timeout if timeout is not None else raw_timeout)
        except ValueError as exc:
            raise ModelConfigError(f"{ENV_TIMEOUT} must be numeric") from exc
        self.requests_made = 0

    def ensure_ready(self) -> None:
        missing = [
            name
            for name, value in (
                (ENV_BASE_URL, self.base_url),
                (ENV_API_KEY, self.api_key),
                (ENV_MODEL, self.model),
            )
            if not value
        ]
        if missing:
            raise ModelConfigError("model not configured: " + ", ".join(missing))

    def complete(self, messages: list[dict[str, str]]) -> str:
        self.ensure_ready()
        body = json.dumps(
            {"model": self.model, "messages": messages, "temperature": 0.4},
            ensure_ascii=False,
        ).encode("utf-8")
        request = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        try:
            self.requests_made += 1
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:200]
            raise ModelHTTPError(f"model http {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", exc)
            if isinstance(reason, TimeoutError) or "timed out" in str(reason):
                raise ModelTimeoutError(f"model timeout after {self.timeout}s") from exc
            raise ModelHTTPError(f"model transport error: {reason}") from exc
        except TimeoutError as exc:
            raise ModelTimeoutError(f"model timeout after {self.timeout}s") from exc
        try:
            return payload["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ModelOutputError("model response misses choices[0].message.content") from exc


def probe_model(timeout: float | None = None) -> dict[str, Any]:
    """Make one minimal call and return transport evidence without parsing output."""
    transport = HttpTransport(timeout)
    transport.complete([{"role": "user", "content": "只回复 OK"}])
    return {
        "status": "ok",
        "requests": transport.requests_made,
        "detail": f"model response received from {transport.base_url}",
    }


__all__ = [
    "ENV_API_KEY",
    "ENV_BASE_URL",
    "ENV_MODEL",
    "ENV_TIMEOUT",
    "HttpTransport",
    "ModelConfigError",
    "ModelHTTPError",
    "ModelOutputError",
    "ModelTimeoutError",
    "build_messages",
    "parse_output",
    "probe_model",
]


__all__ = [
    "HttpTransport",
    "ModelConfigError",
    "ModelHTTPError",
    "ModelOutputError",
    "ModelTimeoutError",
    "build_messages",
    "parse_output",
]
