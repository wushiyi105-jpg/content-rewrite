"""CI agent evidence: drive the real plan loop over a synthetic HTTP stub."""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from content_rewrite.domain.agent import (  # noqa: E402
    AgentTamperError,
    confirm_agent_report,
    decide_with_model,
    run_agent_report,
)
from content_rewrite.domain.engine import _facts_of  # noqa: E402
from content_rewrite.domain.model import HttpTransport, build_messages  # noqa: E402
from content_rewrite.domain.plan import (  # noqa: E402
    PlanError,
    explain_trace,
    run_agent_plan,
)
from content_rewrite.domain.store import Store  # noqa: E402
from tests.fixture_model import StubModel, build_output  # noqa: E402

BUILD = ROOT / "build"
BUILD.mkdir(exist_ok=True)
CASE = json.loads((ROOT / "examples" / "content-rewrite-case.json").read_text(encoding="utf-8"))


def _actions(output: dict) -> list[dict]:
    return [
        {"action": "tool", "tool": "rewrite_overview", "args": {}, "reason": "先看原稿总览"},
        {
            "action": "tool",
            "tool": "platform_detail",
            "args": {"platform": "wechat"},
            "reason": "核对微信窗口",
        },
        {"action": "tool", "tool": "structure_detail", "args": {}, "reason": "确认分节结构"},
        {"action": "final", "output": output, "reason": "事实已核对，提交终稿"},
    ]


def _configure(stub: StubModel, db_name: str) -> None:
    os.environ["CONTENT_REWRITE_MODEL_BASE_URL"] = stub.base_url
    os.environ["CONTENT_REWRITE_MODEL_API_KEY"] = "synthetic-key"
    os.environ["CONTENT_REWRITE_MODEL_NAME"] = "synthetic-model"
    os.environ["CONTENT_REWRITE_MODEL_TIMEOUT"] = "5"
    os.environ["CONTENT_REWRITE_DB"] = str(BUILD / db_name)


def main() -> int:
    facts = _facts_of(CASE)
    facts["case_id"] = CASE["case_id"]
    output = build_output(json.loads(build_messages(facts)[-1]["content"]))
    actions = _actions(output)
    evidence_path = BUILD / "agent-evidence.json"
    with StubModel() as stub:
        _configure(stub, "agent.sqlite3")
        stub.contents = [json.dumps(item, ensure_ascii=False) for item in actions]
        store = Store(BUILD / "agent.sqlite3")
        try:
            record = run_agent_report(CASE, store, decide_with_model(HttpTransport()))
            confirmed = confirm_agent_report(store, record["report_id"])
        finally:
            store.close()
        requests = len(stub.requests)

        bad_trace = ""
        try:
            run_agent_plan(
                facts,
                facts["sources"],
                lambda _ctx, _trace: {"action": "final", "output": output, "reason": "跳过工具"},
            )
        except PlanError as exc:
            bad_trace = str(exc)
        if "before any successful tool" not in bad_trace:
            raise SystemExit(f"final-before-tool was not rejected: {bad_trace}")

        one_tool = ""
        try:
            run_agent_plan(
                facts,
                facts["sources"],
                lambda ctx, trace: (
                    {"action": "tool", "tool": "fact_check", "args": {}, "reason": "只看事实"}
                    if not trace
                    else {"action": "final", "output": output, "reason": "一工具后终稿"}
                ),
            )
        except PlanError as exc:
            one_tool = str(exc)
        if "two distinct tools" not in one_tool:
            raise SystemExit(f"one-tool final was not rejected: {one_tool}")

        tamper = ""
        tamper_store = Store(BUILD / "agent-tamper.sqlite3")
        stub.contents = [json.dumps(item, ensure_ascii=False) for item in actions]
        try:
            tamper_record = run_agent_report(CASE, tamper_store, decide_with_model(HttpTransport()))
            stored = tamper_store.get(tamper_record["report_id"])
            assert stored is not None
            stored["status"] = "model_validated"
            stored["payload"]["platforms"][0]["title"] = "被篡改的标题"
            tamper_store.save(stored)
            try:
                confirm_agent_report(tamper_store, tamper_record["report_id"])
            except AgentTamperError as exc:
                tamper = str(exc)
        finally:
            tamper_store.close()
        if "篡改" not in tamper:
            raise SystemExit(f"tamper was not rejected: {tamper}")
        requests = len(stub.requests)

    summary = record["agent_summary"]
    payload = {
        "report_id": record["report_id"],
        "status": confirmed["status"],
        "version": confirmed["version"],
        "policy": "CRW-POL-2026.1",
        "http_requests": requests,
        "plan": {
            "step_count": summary["step_count"],
            "tool_calls": summary["tool_calls"],
            "tools": summary["tools"],
            "tool_version": summary["tool_version"],
            "step_limit": summary["step_limit"],
            "trace_text": explain_trace(record["agent_plan"]),
        },
        "gates": {"passed": confirmed["gates_passed"], "total": confirmed["gates_total"]},
        "platforms": {
            "count": record["platform_count"],
            "body_total": record["body_total"],
            "max_similarity": record["max_similarity"],
        },
        "bytes": {
            "report": len(record["report"].encode("utf-8")),
            "package": len(record["package"].encode("utf-8")),
        },
        "digests": {
            "input_sha256": record["input_sha256"],
            "plan_sha256": record["plan_sha256"],
            "final_sha256": record["final_sha256"],
            "report_sha256": hashlib.sha256(record["report"].encode("utf-8")).hexdigest(),
            "package_sha256": hashlib.sha256(record["package"].encode("utf-8")).hexdigest(),
            "proof_sha256": record["proof"],
        },
        "failure_modes": {
            "final_before_tool": "PlanError",
            "one_tool_final": "PlanError",
            "tamper_confirm": "AgentTamperError",
        },
        "replay": "pass",
    }
    evidence_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
