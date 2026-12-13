"""Runtime model planning loop for content-rewrite stage C."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from content_rewrite.domain.ai_settings import apply_env
from content_rewrite.domain.engine import (
    AlreadyConfirmedError,
    _facts_of,
    _now,
    _report_id,
    _stored_facts,
    canonical_digest,
    load_case,
    validate_case,
)
from content_rewrite.domain.gate import GateFailure, after_metrics, run_gates
from content_rewrite.domain.model import (
    HttpTransport,
    build_messages,
)
from content_rewrite.domain.plan import (
    PlanError,
    explain_trace,
    plan_summary,
    replay_tools,
    run_agent_plan,
    validate_output,
)
from content_rewrite.domain.render import render_package, render_report
from content_rewrite.domain.store import Store
from content_rewrite.domain.tools import TOOL_STEP_LIMIT, TOOL_VERSION

AGENT_PROTOCOL = """你是多平台改写计划器。每一步只输出一个 JSON 对象，不能附加文字或 Markdown。
两种合法动作：
1) 查只读工具：
{"action":"tool","tool":"rewrite_overview|platform_detail|paragraph_detail|fact_check|similarity_guide|structure_detail|rewrite_candidates","args":{...},"reason":"一句中文理由"}
2) 给出终稿：
{"action":"final","output":{...},"reason":"一句中文理由"}
终稿 output 必须严格包含 8 个字段：platform_ids、source_facts、platforms、change_log、
strategy_summary、checks、risks、source_ids，与基础输出 schema 完全一致。
规则：最多 5 步；final 之前必须成功调用至少两个不同工具；数字与链接只能原样保留；
不得虚构来源；门禁未过就修正后重新 final。
"""

BASE_MESSAGES_HEADER = "现有硬事实与输出 schema 如下：\n"


class AgentTamperError(ValueError):
    """Stored agent evidence no longer matches its digests."""


class AgentReplayError(ValueError):
    """Tool replay or gate recheck failed during confirmation."""


def _sha(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _compact_trace(trace: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for item in trace:
        rows.append(
            {
                "step": item.get("step"),
                "action": item.get("action"),
                "tool": item.get("tool"),
                "args": item.get("args"),
                "ok": item.get("ok"),
                "observation": item.get("observation"),
                "error": item.get("error", ""),
            }
        )
    return rows


def build_agent_messages(
    facts: dict[str, Any], tools: list[dict[str, Any]]
) -> list[dict[str, str]]:
    base = build_messages(facts)
    system = base[0]["content"] + "\n\n" + AGENT_PROTOCOL
    context = {
        "tools": tools,
        "step_limit": TOOL_STEP_LIMIT,
        "tool_version": TOOL_VERSION,
    }
    user = (
        BASE_MESSAGES_HEADER
        + json.dumps(context, ensure_ascii=False, sort_keys=True)
        + "\n"
        + base[1]["content"]
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def _parse_decision(content: str) -> dict[str, Any]:
    text = content.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        text = "\n".join(lines[1:-1]) if len(lines) >= 3 else text
    try:
        value = json.loads(text)
    except json.JSONDecodeError as exc:
        raise PlanError(f"model decision is not JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise PlanError("model decision must be one JSON object")
    return value


def decide_with_model(transport: HttpTransport) -> Callable[..., dict[str, Any]]:
    def decide(context: dict[str, Any], trace: list[dict[str, Any]]) -> dict[str, Any]:
        facts = context.get("_facts")
        tools = context["tools"]
        if not isinstance(facts, dict):
            raise PlanError("agent context misses facts")
        messages = build_agent_messages(facts, tools)
        prompt = {
            "step": context["step"],
            "step_limit": TOOL_STEP_LIMIT,
            "previous": _compact_trace(trace),
        }
        messages.append(
            {
                "role": "user",
                "content": "当前进度："
                + json.dumps(prompt, ensure_ascii=False, sort_keys=True)
                + "\n请只输出下一步 JSON。",
            }
        )
        content = transport.complete(messages)
        return _parse_decision(content)

    return decide


def _build_record(
    case: dict[str, Any],
    facts: dict[str, Any],
    output: dict[str, Any],
    trace: list[dict[str, Any]],
    store: Store,
) -> dict[str, Any]:
    report_id = _report_id(case, facts)
    input_sha = canonical_digest(case)
    report = render_report(facts, output, [], report_id)
    gates = run_gates(facts, output, report)
    failed = [item["gate"] for item in gates if not item["passed"]]
    if failed:
        raise GateFailure(gates)
    report = render_report(facts, output, gates, report_id)
    metrics = after_metrics(facts, output)
    previous = store.get(report_id)
    version = previous["version"] + 1 if previous else 1
    package = render_package(facts, output)
    plan_sha = _sha(trace)
    final_sha = _sha(output)
    proof = _sha({"plan": plan_sha, "final": final_sha, "facts": input_sha})
    return {
        "report_id": report_id,
        "case_id": case["case_id"],
        "title": facts["goal"],
        "input_sha256": input_sha,
        "version": version,
        "status": "model_validated",
        "platform_count": metrics["platform_count"],
        "body_total": metrics["body_total"],
        "max_similarity": metrics["max_similarity"],
        "gates_passed": sum(1 for item in gates if item["passed"]),
        "gates_total": len(gates),
        "payload": output,
        "facts": _stored_facts(facts),
        "gates": gates,
        "report": report,
        "package": package,
        "proof": proof,
        "edits": [],
        "updated_at": _now(),
        "agent_plan": trace,
        "plan_sha256": plan_sha,
        "final_sha256": final_sha,
    }


def run_agent_report(
    case: dict[str, Any] | str | Path,
    store: Store,
    decide: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if isinstance(case, (str, Path)):
        case = load_case(Path(case))
    if not isinstance(case, dict):
        raise TypeError("case must be an object or a JSON path")
    validate_case(case)
    apply_env()
    facts = _facts_of(case)
    facts["case_id"] = case["case_id"].strip()
    if decide is None:
        decide = decide_with_model(HttpTransport())
    holder: dict[str, Any] = {}

    def wrapped(ctx: dict[str, Any], trace: list[dict[str, Any]]) -> dict[str, Any]:
        merged = dict(ctx)
        merged["_facts"] = facts
        return decide(merged, trace)

    output, trace = run_agent_plan(facts, facts.get("sources"), wrapped)
    record = _build_record(case, facts, output, trace, store)
    record["agent_summary"] = plan_summary(trace)
    record["agent_trace_text"] = explain_trace(trace)
    store.save(record)
    _ = holder
    return record


def confirm_agent_report(store: Store, report_id: str) -> dict[str, Any]:
    record = store.get(report_id)
    if record is None:
        raise KeyError(report_id)
    if record["status"] == "confirmed":
        raise AlreadyConfirmedError(f"{report_id} 已确认，不能重复确认")
    facts = record["facts"]
    trace = record["agent_plan"]
    output = record["payload"]
    plan_sha = _sha(trace)
    final_sha = _sha(output)
    proof = _sha({"plan": plan_sha, "final": final_sha, "facts": record["input_sha256"]})
    if (
        plan_sha != record.get("plan_sha256")
        or final_sha != record.get("final_sha256")
        or proof != record["proof"]
    ):
        raise AgentTamperError("确认失败：计划或终稿摘要被篡改")
    try:
        replay_tools(facts, facts.get("sources"), trace)
    except PlanError as exc:
        raise AgentReplayError(f"确认失败：工具观察无法重放（{exc}）") from exc
    try:
        checked = validate_output(facts, output)
        if _sha(checked) != final_sha:
            raise AgentTamperError("确认失败：终稿校验后摘要变化")
    except PlanError as exc:
        raise AgentReplayError(f"确认失败：终稿门禁重算未过（{exc}）") from exc
    report = render_report(facts, output, [], report_id)
    gates = run_gates(facts, output, report)
    failed = [item["gate"] for item in gates if not item["passed"]]
    if failed:
        raise GateFailure(gates)
    updated = dict(record)
    updated.update(
        {
            "version": record["version"] + 1,
            "status": "confirmed",
            "gates": gates,
            "gates_passed": sum(1 for item in gates if item["passed"]),
            "gates_total": len(gates),
            "updated_at": _now(),
        }
    )
    store.save(updated)
    return updated


def explain_agent(record: dict[str, Any]) -> str:
    return explain_trace(record.get("agent_plan", []))


__all__ = [
    "AGENT_PROTOCOL",
    "AgentReplayError",
    "AgentTamperError",
    "build_agent_messages",
    "confirm_agent_report",
    "decide_with_model",
    "explain_agent",
    "run_agent_report",
]
