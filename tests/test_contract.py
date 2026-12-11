"""Contract tests: sample, draft shape, CLI and HTTP surface."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from typer.testing import CliRunner

from content_rewrite.domain.engine import CaseValidationError, build_draft, canonical_digest
from content_rewrite.domain.spec import ARTIFACT_KIND, MODEL_TASK
from content_rewrite.iface.cli import app
from content_rewrite.iface.web import app as web_app

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_PATH = ROOT / "examples" / "content-rewrite-case.json"
runner = CliRunner()
client = TestClient(web_app)


def sample() -> dict[str, Any]:
    return json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))


def test_sample_has_three_platforms_and_two_sources() -> None:
    case = sample()
    assert case["case_id"] == "content-rewrite-case-001"
    assert case["facts"]["platforms"] == ["wechat", "xiaohongshu", "weibo"]
    assert len(case["sources"]) == 2


def test_draft_is_model_pending_and_carries_measured_facts() -> None:
    draft = build_draft(sample())
    assert draft["status"] == "model_pending"
    assert draft["artifact_kind"] == ARTIFACT_KIND
    assert draft["model_task"] == MODEL_TASK
    assert len(draft["input_sha256"]) == 64
    assert draft["hard_fact_summary"]["source_body_chars"] == 159
    assert draft["hard_fact_summary"]["source_paragraph_count"] == 4


def test_draft_keeps_platform_profiles_in_requested_order() -> None:
    draft = build_draft(sample())
    assert [item["platform"] for item in draft["platforms"]] == ["wechat", "xiaohongshu", "weibo"]
    assert draft["platforms"][0]["structure"] == ["引子", "背景", "要点", "行动"]


def test_missing_sources_is_rejected() -> None:
    case = sample()
    case["sources"] = []
    try:
        build_draft(case)
    except CaseValidationError as exc:
        assert "sources" in str(exc)
    else:
        raise AssertionError("empty sources must be rejected")


def test_unknown_platform_is_rejected() -> None:
    case = sample()
    case["facts"]["platforms"] = ["wechat", "myspace"]
    try:
        build_draft(case)
    except CaseValidationError as exc:
        assert "unknown platform" in str(exc)
    else:
        raise AssertionError("unknown platform must be rejected")


def test_digest_is_stable() -> None:
    case = sample()
    assert canonical_digest(case) == canonical_digest(sample())


def test_cli_writes_draft(tmp_path: Path) -> None:
    out = tmp_path / "draft.json"
    result = runner.invoke(app, ["intake", "--input", str(SAMPLE_PATH), "--out", str(out)])
    assert result.exit_code == 0, result.output
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["status"] == "model_pending"


def test_cli_intake_rejects_bad_json(tmp_path: Path) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    out = tmp_path / "draft.json"
    result = runner.invoke(app, ["intake", "--input", str(bad), "--out", str(out)])
    assert result.exit_code == 2


def test_cli_doctor_reports_sample() -> None:
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 0
    assert "sample=ok" in result.output


def test_web_intake_rejects_empty_sources() -> None:
    case = sample()
    case["sources"] = []
    response = client.post("/intake", json=case)
    assert response.status_code == 422
    assert "sources" in response.json()["detail"]


def test_web_sample_and_healthz() -> None:
    assert client.get("/sample").json()["case_id"] == "content-rewrite-case-001"
    health = client.get("/healthz").json()
    assert health["status"] == "ok"
    assert health["policy"] == "CRW-POL-2026.1"


def test_web_index_renders_stage_b_heading() -> None:
    body = client.get("/").text
    assert "最近成稿包" in body
    assert "项门禁" in body
