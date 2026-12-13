"""Stage C agent, tool-or-final and BYOK tests."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from content_rewrite.domain.agent import (
    AgentReplayError,
    AgentTamperError,
    _sha,
    confirm_agent_report,
    decide_with_model,
    run_agent_report,
)
from content_rewrite.domain.ai_settings import clear_key, save_settings, settings_view
from content_rewrite.domain.model import HttpTransport
from content_rewrite.domain.plan import PlanError, PlanStepLimitError, run_agent_plan
from content_rewrite.domain.tools import (
    TOOL_STEP_LIMIT,
    ToolArgumentError,
    ToolNotFoundError,
    ToolRegistry,
)
from content_rewrite.iface.web import app as web_app


def _actions(output: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {"action": "tool", "tool": "rewrite_overview", "args": {}, "reason": "看总览"},
        {
            "action": "tool",
            "tool": "platform_detail",
            "args": {"platform": "wechat"},
            "reason": "看微信窗口",
        },
        {
            "action": "tool",
            "tool": "structure_detail",
            "args": {},
            "reason": "确认分节结构",
        },
        {"action": "final", "output": output, "reason": "事实已核对，提交终稿"},
    ]


def test_registry_exposes_seven_tools_and_stable_digest(facts: dict[str, Any]) -> None:
    registry = ToolRegistry(facts)
    described = registry.describe()
    assert len(described) == 7
    assert {item["name"] for item in described} == {
        "rewrite_overview",
        "platform_detail",
        "paragraph_detail",
        "fact_check",
        "similarity_guide",
        "structure_detail",
        "rewrite_candidates",
    }
    first = registry.call("rewrite_overview", {})
    second = ToolRegistry(facts).call("rewrite_overview", {})
    assert first["observation_sha256"] == second["observation_sha256"]


def test_tool_arguments_are_strict(facts: dict[str, Any]) -> None:
    registry = ToolRegistry(facts)
    with pytest.raises(ToolNotFoundError):
        registry.call("write_everything", {})
    with pytest.raises(ToolArgumentError):
        registry.call("platform_detail", {"platform": "myspace"})
    with pytest.raises(ToolArgumentError):
        registry.call("paragraph_detail", {"paragraph_index": 9})
    with pytest.raises(ToolArgumentError):
        registry.call("rewrite_overview", {"extra": True})


def test_final_before_tool_is_rejected(facts: dict[str, Any], output: dict[str, Any]) -> None:
    with pytest.raises(PlanError, match="before any successful tool"):
        run_agent_plan(
            facts,
            facts["sources"],
            lambda _ctx, _trace: {"action": "final", "output": output, "reason": "跳过工具"},
        )


def test_final_with_one_tool_is_rejected(facts: dict[str, Any], output: dict[str, Any]) -> None:
    def decide(_ctx: dict[str, Any], trace: list[dict[str, Any]]) -> dict[str, Any]:
        if not trace:
            return {"action": "tool", "tool": "fact_check", "args": {}, "reason": "先核事实"}
        return {"action": "final", "output": output, "reason": "一工具后终稿"}

    with pytest.raises(PlanError, match="two distinct tools"):
        run_agent_plan(facts, facts["sources"], decide)


def test_plan_step_limit(facts: dict[str, Any]) -> None:
    with pytest.raises(PlanStepLimitError, match=str(TOOL_STEP_LIMIT)):
        run_agent_plan(
            facts,
            facts["sources"],
            lambda _ctx, _trace: {
                "action": "tool",
                "tool": "rewrite_overview",
                "args": {},
                "reason": "反复看总览",
            },
        )


def test_agent_http_loop_confirm_and_fields(
    case: dict[str, Any],
    facts: dict[str, Any],
    output: dict[str, Any],
    stub: Any,
    model_env: str,
    store: Any,
) -> None:
    stub.contents = [json.dumps(item, ensure_ascii=False) for item in _actions(output)]
    record = run_agent_report(case, store, decide_with_model(HttpTransport()))
    assert record["status"] == "model_validated"
    assert record["agent_summary"]["tool_calls"] == 3
    assert record["agent_summary"]["step_count"] == 4
    assert record["platform_count"] == 3
    assert record["body_total"] > 0
    assert len(record["plan_sha256"]) == 64
    assert len(record["final_sha256"]) == 64
    assert len(stub.requests) == 4
    confirmed = confirm_agent_report(store, record["report_id"])
    assert confirmed["status"] == "confirmed"
    assert confirmed["version"] == 2
    stored = store.get(record["report_id"])
    assert stored is not None
    assert stored["agent_plan"][0]["tool"] == "rewrite_overview"
    assert stored["gates_passed"] == stored["gates_total"]


def test_agent_confirm_rejects_tampered_payload(
    case: dict[str, Any], facts: dict[str, Any], output: dict[str, Any], store: Any
) -> None:
    actions = _actions(output)
    record = run_agent_report(case, store, lambda _ctx, _trace: actions.pop(0))
    stored = store.get(record["report_id"])
    assert stored is not None
    stored["payload"]["platforms"][0]["title"] = "被篡改的标题"
    store.save(stored)
    with pytest.raises(AgentTamperError, match="篡改"):
        confirm_agent_report(store, record["report_id"])


def test_agent_confirm_replays_observations(
    case: dict[str, Any], facts: dict[str, Any], output: dict[str, Any], store: Any
) -> None:
    actions = _actions(output)
    record = run_agent_report(case, store, lambda _ctx, _trace: actions.pop(0))
    stored = store.get(record["report_id"])
    assert stored is not None
    stored["agent_plan"][0]["observation"]["source_body_chars"] = 9999
    stored["plan_sha256"] = _sha(stored["agent_plan"])
    stored["proof"] = _sha(
        {
            "plan": stored["plan_sha256"],
            "final": stored["final_sha256"],
            "facts": stored["input_sha256"],
        }
    )
    store.save(stored)
    with pytest.raises(AgentReplayError, match="重放"):
        confirm_agent_report(store, record["report_id"])


def test_byok_settings_encrypt_mask_and_clear(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CONTENT_REWRITE_DB", str(tmp_path / "byok.sqlite3"))
    monkeypatch.delenv("CONTENT_REWRITE_MODEL_API_KEY", raising=False)
    view = save_settings("https://api.example.com/v1", "demo-model", "sk-test-abcd")
    assert view["key_masked"] == "****abcd"
    assert view["source"] == "sqlite"
    with sqlite3.connect(tmp_path / "byok.sqlite3") as conn:
        raw = conn.execute("SELECT api_key FROM content_settings").fetchone()[0]
    assert "sk-test-abcd" not in raw
    cleared = clear_key()
    assert cleared["key_masked"] == ""
    assert settings_view()["source"] in {"none", "env"}


def test_web_stagec_surface_eight_pages_and_twenty_six_routes() -> None:
    client = TestClient(web_app)
    for path in (
        "/",
        "/workbench",
        "/reports/page",
        "/intake/page",
        "/agent/page",
        "/settings/page",
        "/about",
    ):
        response = client.get(path)
        assert response.status_code == 200, path
        assert "青柚" in response.text, path
    routes = [
        route
        for route in web_app.routes
        if getattr(route, "path", "").startswith("/")
        and route.path not in {"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}
    ]
    assert len(routes) == 26, [route.path for route in routes]
    assert "/agent/run" in {route.path for route in routes}
    assert "/settings/probe" in {route.path for route in routes}
