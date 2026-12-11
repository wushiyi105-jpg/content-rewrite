"""End-to-end flow tests: pipeline, edits, confirm, CLI and HTTP."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from content_rewrite.domain.engine import (
    AlreadyConfirmedError,
    EditRejectedError,
    TamperError,
    apply_edits,
    confirm_report,
    run_report,
)
from content_rewrite.domain.model import ModelConfigError
from content_rewrite.domain.store import Store
from content_rewrite.iface.cli import app
from content_rewrite.iface.web import app as web_app

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_PATH = ROOT / "examples" / "content-rewrite-case.json"
runner = CliRunner()
client = TestClient(web_app)


def load_case() -> dict[str, Any]:
    return json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))


def make_package(store: Store, tmp_path: Path) -> dict[str, Any]:
    os.environ["CONTENT_REWRITE_SYNTHETIC_EVIDENCE"] = str(tmp_path / "evidence.json")
    try:
        return run_report(load_case(), store)
    finally:
        os.environ.pop("CONTENT_REWRITE_SYNTHETIC_EVIDENCE", None)


def test_run_report_stores_gated_package(
    store: Store, tmp_path: Path, model_env: str
) -> None:
    record = make_package(store, tmp_path)
    assert record["report_id"].startswith("CRW-")
    assert record["platform_count"] == 3
    assert record["body_total"] == 550
    assert record["gates_passed"] == record["gates_total"] == 33
    assert record["status"] == "draft"
    assert store.counts()["packages"] == 1


def test_run_report_writes_evidence(store: Store, tmp_path: Path, model_env: str) -> None:
    make_package(store, tmp_path)
    payload = json.loads((tmp_path / "evidence.json").read_text(encoding="utf-8"))
    assert payload["http_requests"] == 1
    assert payload["gates"] == {"passed": 33, "total": 33}
    assert payload["counts"]["platforms"] == 3
    assert [item["body_chars"] for item in payload["platforms"]] == [248, 180, 122]
    assert payload["body_total"] == 550


def test_run_report_is_deterministic(store: Store, tmp_path: Path, model_env: str) -> None:
    first = make_package(store, tmp_path)
    second = make_package(store, tmp_path)
    assert first["report_id"] == second["report_id"]
    assert first["report"] == second["report"]
    assert first["package"] == second["package"]
    assert first["proof"] == second["proof"]


def test_run_report_requires_model_config(store: Store, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "CONTENT_REWRITE_MODEL_BASE_URL",
        "CONTENT_REWRITE_MODEL_API_KEY",
        "CONTENT_REWRITE_MODEL_NAME",
    ):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(ModelConfigError):
        run_report(load_case(), store)


def test_edit_title_bumps_version(store: Store, tmp_path: Path, model_env: str) -> None:
    record = make_package(store, tmp_path)
    edited = apply_edits(
        store, record["report_id"], {"titles": {"weibo": "多平台发稿，一处改动就够"}}
    )
    assert edited["version"] == 2
    assert edited["payload"]["platforms"][2]["title"] == "多平台发稿，一处改动就够"
    assert edited["gates_passed"] == 33


def test_edit_body_requires_matching_sections(
    store: Store, tmp_path: Path, model_env: str
) -> None:
    record = make_package(store, tmp_path)
    with pytest.raises(EditRejectedError, match="sections"):
        apply_edits(store, record["report_id"], {"bodies": {"weibo": "只有一段"}})


def test_edit_body_with_correct_sections_is_accepted(
    store: Store, tmp_path: Path, model_env: str
) -> None:
    record = make_package(store, tmp_path)
    weibo = next(item for item in record["payload"]["platforms"] if item["platform"] == "weibo")
    body = "\n\n".join(section["text"] for section in weibo["sections"])
    edited = apply_edits(store, record["report_id"], {"bodies": {"weibo": body}})
    assert edited["version"] == 2
    assert edited["gates_passed"] == 33


def test_edit_that_breaks_a_gate_is_rejected(
    store: Store, tmp_path: Path, model_env: str
) -> None:
    record = make_package(store, tmp_path)
    with pytest.raises(EditRejectedError) as excinfo:
        apply_edits(store, record["report_id"], {"titles": {"wechat": "短"}})
    assert any(item["gate"] == "G2-4" for item in excinfo.value.gates)


def test_edit_unknown_platform_is_rejected(
    store: Store, tmp_path: Path, model_env: str
) -> None:
    record = make_package(store, tmp_path)
    with pytest.raises(EditRejectedError, match="unknown platform"):
        apply_edits(store, record["report_id"], {"titles": {"linkedin": "多平台发稿的效率问题"}})


def test_confirm_locks_package(store: Store, tmp_path: Path, model_env: str) -> None:
    record = make_package(store, tmp_path)
    confirmed = confirm_report(store, record["report_id"])
    assert confirmed["status"] == "confirmed"
    assert store.counts()["confirmed"] == 1
    with pytest.raises(AlreadyConfirmedError):
        apply_edits(store, record["report_id"], {"titles": {"weibo": "多平台发稿，一处改动就够"}})


def test_confirm_detects_tampering(store: Store, tmp_path: Path, model_env: str) -> None:
    record = make_package(store, tmp_path)
    record["report"] = record["report"] + "\n篡改"
    store.save(record)
    with pytest.raises(TamperError):
        confirm_report(store, record["report_id"])


def test_cli_run_and_export(store: Store, tmp_path: Path, model_env: str) -> None:
    db = store.path
    result = runner.invoke(app, ["run", "--input", str(SAMPLE_PATH), "--db", str(db)])
    assert result.exit_code == 0, result.output
    assert "门禁 33/33" in result.output
    report_id = store.history(1)[0]["report_id"]
    md = tmp_path / "package.md"
    out = runner.invoke(
        app, ["export", "--report-id", report_id, "--out", str(md), "--db", str(db)]
    )
    assert out.exit_code == 0
    assert "## P-01" in md.read_text(encoding="utf-8")


def test_cli_export_missing_report(store: Store) -> None:
    result = runner.invoke(
        app,
        ["export", "--report-id", "CRW-NOPE", "--out", str(store.path.parent / "x.md")],
    )
    assert result.exit_code == 7


def test_cli_run_without_model_config(store: Store, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "CONTENT_REWRITE_MODEL_BASE_URL",
        "CONTENT_REWRITE_MODEL_API_KEY",
        "CONTENT_REWRITE_MODEL_NAME",
    ):
        monkeypatch.delenv(name, raising=False)
    result = runner.invoke(app, ["run", "--input", str(SAMPLE_PATH), "--db", str(store.path)])
    assert result.exit_code == 3


def test_web_create_and_read_package(store: Store, tmp_path: Path, model_env: str) -> None:
    response = client.post("/reports", json=load_case())
    assert response.status_code == 200
    body = response.json()
    report_id = body["report_id"]
    assert body["gates_total"] == 33
    detail = client.get(f"/reports/{report_id}").json()
    assert detail["platform_count"] == 3
    assert client.get(f"/platforms/{report_id}").json()["body_total"] == 550
    assert client.get(f"/package/{report_id}").text.startswith("package:")
    page = client.get(f"/page?report_id={report_id}").text
    assert "平台字数对照" in page


def test_web_unknown_report_is_404() -> None:
    assert client.get("/reports/CRW-NOPE").status_code == 404


def test_web_intake_reports_422_on_bad_platform() -> None:
    case = load_case()
    case["facts"]["platforms"] = ["wechat", "myspace"]
    assert client.post("/intake", json=case).status_code == 422
