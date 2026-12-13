"""Deterministic stub model for tests and synthetic evidence."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

from content_rewrite.domain.facts import count_chars

TITLES = {
    "wechat": "青柚协作把发布记录收进一条时间线",
    "xiaohongshu": "一稿多平台，终于不用重复粘贴",
    "weibo": "多平台发稿，改一处就够",
    "linkedin": "多平台发稿的效率问题，出在版本同步上",
    "shortvideo": "三个平台，一份稿子就够了",
}

SECTIONS = {
    "wechat": {
        "引子": (
            "青柚协作这次更新只做一件事：把审批、素材和发布记录收进同一条时间线，"
            "运营不用再在几个后台之间来回切换，也不用担心哪一版才是最新的，"
            "少了一次次对版本的确认。"
        ),
        "背景": (
            "过去运营要在 3 个渠道分别粘贴同一份文案，改一次就错一处，改完还要挨个核对；"
            "现在只在时间线里改一处，多个平台同步更新，历史版本留痕可查。"
        ),
        "要点": (
            "灰度范围先给 200 人以内的小团队，48 小时内完成迁移，历史记录只读保留，不会丢数据；"
            "迁移说明见 https://example.invalid/migrate，遇到权限问题可以直接在时间线里留言。"
        ),
        "行动": (
            "如果你也在同时维护多个平台账号，先从最常发的那一个平台试起，跑顺了再扩到其他渠道，"
            "也欢迎在评论区说说你们现在的发布流程。"
        ),
    },
    "xiaohongshu": {
        "钩子": (
            "一稿改三遍的痛我先说结论：青柚协作这次更新，"
            "把审批、素材和发布记录塞进了同一条时间线。"
        ),
        "体验": (
            "我们团队之前要在 3 个渠道各贴一遍，改一次错一处，改完还得挨个截图确认，"
            "特别容易漏，最后只能靠人肉记住哪一版已经发出去了。"
        ),
        "清单": (
            "现在我的做法是：一，在时间线改一处，多个平台同步；二，先给 200 人以内的小团队灰度，"
            "48 小时内迁完；三，历史记录只读保留，出问题能回溯。"
        ),
        "互动": "你们现在怎么分发多平台文案？评论区聊聊，觉得有用可以先收藏这条笔记。",
    },
    "weibo": {
        "观点": (
            "青柚协作这次更新，把审批、素材和发布记录收进同一条时间线，"
            "多平台运营终于不用重复粘贴。"
        ),
        "展开": (
            "以前 3 个渠道各改一遍，改一次错一处；现在改一处同步更新，"
            "还能先给 200 人以内的小团队灰度，48 小时内迁移完，历史记录只读保留。"
        ),
        "收束": "同在多平台发稿的朋友可以关注一下，评论区说说你们最头疼的环节。",
    },
    "linkedin": {
        "结论": "多平台发稿的低效，多半不是写作问题，而是版本同步问题。",
        "论据": (
            "我们统计过团队的重复劳动：同一份文案要在 3 个渠道各改一遍，"
            "每次改动都要重新核对，200 人以内的团队也很难负担专职校对。"
        ),
        "启发": (
            "把发布记录收进一条时间线之后，48 小时的迁移窗口足够跑完一轮验证，"
            "欢迎同行留言交流。"
        ),
    },
    "shortvideo": {
        "钩子": "三个平台，一份稿子，你信吗？",
        "冲突": "以前改一次错一处，3 个渠道来回粘贴，200 人的团队也扛不住这种重复劳动。",
        "解法": "青柚协作把审批、素材和发布记录收进一条时间线，改一处同步更新，48 小时迁完。",
        "号召": "想试试的评论区扣一，关注我看下一期迁移实录。",
    },
}

HASHTAGS = {
    "wechat": [],
    "xiaohongshu": ["#内容运营", "#多平台分发", "#协作工具"],
    "weibo": ["#内容运营"],
    "linkedin": ["#内容运营", "#协作工具"],
    "shortvideo": ["#内容运营", "#效率工具"],
}

CHANGES = (
    {
        "platform": "wechat",
        "before": "青柚协作这次更新只做一件事",
        "after": "青柚协作这次更新只做一件事：把审批、素材和发布记录收进同一条时间线。",
        "reason": "把原稿的判断句改成公众号开头的时间线卖点",
    },
    {
        "platform": "wechat",
        "before": "过去运营要在 3 个渠道分别粘贴同一份文案",
        "after": "过去运营要在 3 个渠道分别粘贴同一份文案，改一次就错一处，改完还要挨个核对。",
        "reason": "补上运营的实际核对动作",
    },
    {
        "platform": "xiaohongshu",
        "before": "灰度范围先给 200 人以内的小团队",
        "after": "先给 200 人以内的小团队灰度，48 小时内迁完。",
        "reason": "改成个人视角清单里的第二步",
    },
    {
        "platform": "weibo",
        "before": "如果你也在同时维护多个平台账号",
        "after": "同在多平台发稿的朋友可以关注一下。",
        "reason": "压缩成微博的一句收束",
    },
)

SUMMARY = (
    "原稿标题 14 字、原稿正文 159 字，目标平台 3 个，原稿数字 3 个，原稿链接 1 条。"
    "公众号保留完整叙事，把时间线、迁移窗口和链接一次讲清；小红书改成个人视角的清单，"
    "只留可执行的三步并补上互动；微博压到两百字内，先给观点再给支撑。三个版本共用同一组"
    "原稿数字与短语，链接只留在公众号，避免在不允许外链的平台触发限流。"
)

CHECKS = (
    "三个平台标题与正文字数均已按程序口径复算，落在各自窗口内。",
    "原稿三个数字与两个保留短语在每个平台成稿里都能找到。",
)

RISKS = (
    "小红书与微博不允许外链，链接只在公众号保留，跨平台引流需人工补私信话术。",
    "相似度阈值放得较宽，若后续要求更强的平台语气差异，需要按平台补充风格门禁。",
)


def build_output(payload: dict[str, Any]) -> dict[str, Any]:
    measured = payload["measured"]
    items: list[dict[str, Any]] = []
    for profile in payload["platforms"]:
        platform = profile["platform"]
        sections = [
            {"label": label, "text": SECTIONS[platform][label]} for label in profile["structure"]
        ]
        body = "\n\n".join(section["text"] for section in sections)
        items.append(
            {
                "platform": platform,
                "title": TITLES[platform],
                "sections": sections,
                "hashtags": list(HASHTAGS[platform]),
                "char_claims": {
                    "title_chars": count_chars(TITLES[platform]),
                    "body_chars": count_chars(body),
                },
            }
        )
    return {
        "platform_ids": [profile["platform"] for profile in payload["platforms"]],
        "source_facts": {
            "title_chars": measured["title_chars"],
            "body_chars": measured["body_chars"],
            "paragraph_count": measured["paragraph_count"],
            "number_tokens": list(measured["number_tokens"]),
            "link_urls": list(measured["link_urls"]),
        },
        "platforms": items,
        "change_log": [dict(item) for item in CHANGES],
        "strategy_summary": SUMMARY,
        "checks": list(CHECKS),
        "risks": list(RISKS),
        "source_ids": ["SRC-01", "SRC-02"],
    }


class StubModel:
    """Tiny OpenAI-compatible endpoint returning a fixed package for the request payload."""

    def __init__(self) -> None:
        self.fail_status: int | None = None
        self.raw_content: str | None = None
        self.contents: list[str] = []
        self.delay: float = 0.0
        self.requests: list[dict[str, Any]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                outer.requests.append(body)
                if outer.delay:
                    import time

                    time.sleep(outer.delay)
                if outer.fail_status is not None:
                    self.send_response(outer.fail_status)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(b'{"error":"stub failure"}')
                    return
                try:
                    if outer.contents:
                        content = outer.contents.pop(0)
                    else:
                        payload = json.loads(body["messages"][-1]["content"])
                        content = outer.raw_content or json.dumps(
                            build_output(payload), ensure_ascii=False
                        )
                except Exception:  # pragma: no cover - defensive
                    self.send_response(500)
                    self.end_headers()
                    self.wfile.write(b"stub error")
                    return
                data = {"choices": [{"message": {"content": content}}]}
                raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, *_args: object) -> None:
                return

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def base_url(self) -> str:
        host, port = self.server.server_address[:2]
        return f"http://{host}:{port}"

    def __enter__(self) -> StubModel:
        self.thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self.server.shutdown()
        self.server.server_close()


__all__ = ["CHANGES", "SUMMARY", "SECTIONS", "TITLES", "StubModel", "build_output"]
