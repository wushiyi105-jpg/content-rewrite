"""Seed a local demo database for UI screenshots; no network calls."""
# ruff: noqa: E402

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from content_rewrite.domain.agent import confirm_agent_report, run_agent_report
from content_rewrite.domain.ai_settings import save_settings
from content_rewrite.domain.engine import _facts_of, load_case
from content_rewrite.domain.model import build_messages
from content_rewrite.domain.store import Store
from tests.fixture_model import build_output

SAMPLE = ROOT / "examples" / "content-rewrite-case.json"


def main() -> None:
    case = load_case(SAMPLE)
    facts = _facts_of(case)
    facts["case_id"] = case["case_id"]
    output = build_output(json.loads(build_messages(facts)[-1]["content"]))
    steps = [
        ("rewrite_overview", {}, "先看原稿总览与目标平台"),
        ("platform_detail", {"platform": "wechat"}, "核对公众号标题与正文窗口"),
        ("structure_detail", {}, "确认分节结构与标签窗口"),
    ]

    def decide(ctx: dict, trace: list) -> dict:
        if len(trace) < len(steps):
            tool, args, reason = steps[len(trace)]
            return {"action": "tool", "tool": tool, "args": args, "reason": reason}
        return {"action": "final", "output": output, "reason": "事实已核对，提交多平台终稿"}

    path = Path(os.environ.get("CONTENT_REWRITE_DB", "build/content-rewrite.sqlite3"))
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    store = Store(path)
    try:
        record = run_agent_report(case, store, decide)
        record = confirm_agent_report(store, record["report_id"])
        summary = {"report_id": record["report_id"], "status": record["status"]}
        print(json.dumps(summary, ensure_ascii=False))
    finally:
        store.close()
    save_settings("https://example.com/v1", "demo-model", "sk-demo-2026")


if __name__ == "__main__":
    main()
