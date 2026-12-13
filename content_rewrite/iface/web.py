"""FastAPI entry point for content_rewrite stage C."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.templating import Jinja2Templates

from content_rewrite import __version__
from content_rewrite.domain import spec
from content_rewrite.domain.agent import (
    AgentReplayError,
    AgentTamperError,
    confirm_agent_report,
    run_agent_report,
)
from content_rewrite.domain.ai_settings import (
    clear_key,
    probe_saved,
    save_settings,
    settings_view,
)
from content_rewrite.domain.engine import (
    AlreadyConfirmedError,
    CaseValidationError,
    EditRejectedError,
    TamperError,
    _facts_of,
    apply_edits,
    build_draft,
    confirm_report,
    run_report,
)
from content_rewrite.domain.gate import GateFailure, after_metrics
from content_rewrite.domain.model import ModelConfigError, ModelOutputError, ModelTimeoutError
from content_rewrite.domain.plan import PlanError, PlanStepLimitError
from content_rewrite.domain.store import Store
from content_rewrite.domain.tools import TOOL_STEP_LIMIT, TOOL_VERSION, ToolRegistry

app = FastAPI(title="多平台改写", version=__version__)
PACKAGE_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_PATH = REPO_ROOT / "examples" / "content-rewrite-case.json"
templates = Jinja2Templates(directory=str(PACKAGE_ROOT / "templates"))


def _store() -> Store:
    return Store()


def _sample() -> dict[str, Any]:
    return json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))


def _sample_text() -> str:
    return SAMPLE_PATH.read_text(encoding="utf-8")


def _tools() -> list[dict[str, Any]]:
    case = _sample()
    facts = _facts_of(case)
    facts["case_id"] = case["case_id"]
    return ToolRegistry(facts).describe()


def _load(report_id: str) -> dict[str, Any]:
    store = _store()
    try:
        record = store.get(report_id)
    finally:
        store.close()
    if record is None:
        raise HTTPException(status_code=404, detail=f"unknown report: {report_id}")
    return record


def _counts() -> tuple[dict[str, int], dict[str, int], list[dict[str, Any]]]:
    store = _store()
    try:
        return store.counts(), store.agent_stats(), store.history(12)
    finally:
        store.close()


def _translate(exc: Exception) -> HTTPException:
    if isinstance(exc, KeyError):
        return HTTPException(status_code=404, detail="unknown report")
    if isinstance(
        exc,
        (
            CaseValidationError,
            EditRejectedError,
            GateFailure,
            ModelOutputError,
            PlanError,
            PlanStepLimitError,
        ),
    ):
        return HTTPException(status_code=422, detail=str(exc))
    if isinstance(exc, ModelConfigError):
        return HTTPException(status_code=503, detail=str(exc))
    if isinstance(exc, ModelTimeoutError):
        return HTTPException(status_code=504, detail=str(exc))
    if isinstance(exc, (AlreadyConfirmedError, TamperError, AgentTamperError, AgentReplayError)):
        return HTTPException(status_code=409, detail=str(exc))
    return HTTPException(status_code=500, detail=str(exc))


def _render(request: Request, name: str, page: str, title: str, **extra: Any) -> HTMLResponse:
    counts, agent_stats, recent = _counts()
    context = {
        "request": request,
        "version": __version__,
        "title": title,
        "page": page,
        "counts": counts,
        "agent_stats": agent_stats,
        "recent": recent,
        "settings": settings_view(),
        "tool_step_limit": TOOL_STEP_LIMIT,
        "tool_version": TOOL_VERSION,
        **extra,
    }
    return templates.TemplateResponse(request=request, name=name, context=context)


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    return _render(request, "index.html", "home", "首页", stage="C · Agent 工具链")


@app.get("/workbench", response_class=HTMLResponse)
def workbench(request: Request) -> HTMLResponse:
    return _render(request, "workbench.html", "workbench", "工作台")


@app.get("/reports/page", response_class=HTMLResponse)
def reports_page(request: Request) -> HTMLResponse:
    _, _, items = _counts()
    return _render(request, "reports.html", "reports", "成稿库", items=items)


@app.get("/intake/page", response_class=HTMLResponse)
def intake_page(request: Request) -> HTMLResponse:
    return _render(
        request,
        "intake.html",
        "intake",
        "录入页面",
        sample_text=_sample_text(),
        sample_json=_sample_text(),
    )


@app.get("/agent/page", response_class=HTMLResponse)
def agent_page(request: Request) -> HTMLResponse:
    latest = None
    store = _store()
    try:
        for row in store.history(8):
            candidate = store.get(row["report_id"])
            if candidate and candidate.get("agent_plan"):
                latest = candidate
                break
    finally:
        store.close()
    return _render(
        request, "agent.html", "agent", "Agent 工作台", tools=_tools(), latest=latest
    )


@app.get("/settings/page", response_class=HTMLResponse)
def settings_page(request: Request) -> HTMLResponse:
    return _render(request, "settings.html", "settings", "BYOK 设置")


@app.get("/about", response_class=HTMLResponse)
def about(request: Request) -> HTMLResponse:
    return _render(request, "about.html", "about", "边界与可靠性")


@app.post("/intake")
def intake(case: dict[str, Any]) -> dict[str, Any]:
    try:
        return build_draft(case)
    except CaseValidationError as exc:
        raise _translate(exc) from exc


@app.get("/reports")
def list_reports(limit: int = 20) -> dict[str, Any]:
    store = _store()
    try:
        return {"items": store.history(limit), "agent": store.agent_stats()}
    finally:
        store.close()


@app.post("/reports")
def create_report(case: dict[str, Any]) -> dict[str, Any]:
    store = _store()
    try:
        record = run_report(case, store)
    except Exception as exc:  # noqa: BLE001 - translated to http status below
        raise _translate(exc) from exc
    finally:
        store.close()
    return {
        "report_id": record["report_id"],
        "version": record["version"],
        "status": record["status"],
        "platform_count": record["platform_count"],
        "body_total": record["body_total"],
        "gates_passed": record["gates_passed"],
        "gates_total": record["gates_total"],
    }


@app.get("/reports/{report_id}")
def get_report(report_id: str) -> dict[str, Any]:
    record = _load(report_id)
    return {
        "report_id": record["report_id"],
        "case_id": record["case_id"],
        "version": record["version"],
        "status": record["status"],
        "title": record["title"],
        "platform_count": record["platform_count"],
        "body_total": record["body_total"],
        "max_similarity": record["max_similarity"],
        "gates_passed": record["gates_passed"],
        "gates_total": record["gates_total"],
        "edits": record["edits"],
        "updated_at": record["updated_at"],
        "plan_sha256": record.get("plan_sha256", ""),
        "final_sha256": record.get("final_sha256", ""),
        "agent_plan": record.get("agent_plan", []),
    }


@app.get("/page", response_class=HTMLResponse)
def page(request: Request, report_id: str) -> HTMLResponse:
    record = _load(report_id)
    metrics = after_metrics(record["facts"], record["payload"])
    return _render(
        request,
        "card.html",
        "reports",
        record["report_id"],
        record=record,
        payload=record["payload"],
        metrics=metrics,
        gates=record["gates"],
        labels=spec.CHECK_LABELS,
    )


@app.get("/package/{report_id}", response_class=PlainTextResponse)
def package(report_id: str) -> PlainTextResponse:
    record = _load(report_id)
    return PlainTextResponse(record["package"])


@app.get("/platforms/{report_id}")
def platforms(report_id: str) -> dict[str, Any]:
    record = _load(report_id)
    metrics = after_metrics(record["facts"], record["payload"])
    return {
        "report_id": record["report_id"],
        "rows": [
            {
                "platform": row["platform"],
                "label": row["label"],
                "title_chars": row["title_chars"],
                "body_chars": row["body_chars"],
                "window": (row["profile"] or {}).get("body_range"),
                "hashtags": len(row["hashtags"]),
            }
            for row in metrics["rows"]
        ],
        "max_similarity": metrics["max_similarity"],
        "body_total": metrics["body_total"],
    }


@app.post("/edits")
def edit(payload: dict[str, Any]) -> dict[str, Any]:
    report_id = str(payload.get("report_id", ""))
    edits = payload.get("edits")
    if not report_id or not isinstance(edits, dict):
        raise HTTPException(status_code=422, detail="report_id and edits are required")
    store = _store()
    try:
        record = apply_edits(store, report_id, edits)
    except Exception as exc:  # noqa: BLE001 - translated to http status below
        raise _translate(exc) from exc
    finally:
        store.close()
    return {
        "report_id": record["report_id"],
        "version": record["version"],
        "gates_passed": record["gates_passed"],
        "gates_total": record["gates_total"],
    }


@app.post("/agent/run")
def agent_run(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    case = (payload or {}).get("case") if isinstance(payload, dict) else None
    case = case if isinstance(case, dict) else _sample()
    store = _store()
    try:
        record = run_agent_report(case, store)
    except Exception as exc:  # noqa: BLE001 - translated to http status below
        raise _translate(exc) from exc
    finally:
        store.close()
    return {
        "report_id": record["report_id"],
        "case_id": record["case_id"],
        "version": record["version"],
        "status": record["status"],
        "platform_count": record["platform_count"],
        "body_total": record["body_total"],
        "max_similarity": record["max_similarity"],
        "gates_passed": record["gates_passed"],
        "gates_total": record["gates_total"],
        "plan_sha256": record["plan_sha256"],
        "final_sha256": record["final_sha256"],
        "step_count": record["agent_summary"]["step_count"],
        "tool_calls": record["agent_summary"]["tool_calls"],
        "agent_plan": record["agent_plan"],
    }


@app.post("/api/agent")
def api_agent(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    return agent_run(payload)


@app.post("/agent/confirm")
def agent_confirm(payload: dict[str, Any]) -> dict[str, Any]:
    report_id = str(payload.get("report_id", ""))
    if not report_id:
        raise HTTPException(status_code=422, detail="report_id is required")
    store = _store()
    try:
        record = confirm_agent_report(store, report_id)
    except Exception as exc:  # noqa: BLE001 - translated to http status below
        raise _translate(exc) from exc
    finally:
        store.close()
    return {
        "report_id": record["report_id"],
        "status": record["status"],
        "version": record["version"],
    }


@app.get("/runs")
def runs(limit: int = 20) -> dict[str, Any]:
    store = _store()
    try:
        return {"agent": store.agent_stats(), "items": store.history(limit)}
    finally:
        store.close()


@app.post("/confirm")
def confirm(payload: dict[str, Any]) -> dict[str, Any]:
    report_id = str(payload.get("report_id", ""))
    if not report_id:
        raise HTTPException(status_code=422, detail="report_id is required")
    store = _store()
    try:
        record = store.get(report_id)
        if record is None:
            raise KeyError(report_id)
        if record.get("agent_plan"):
            record = confirm_agent_report(store, report_id)
        else:
            record = confirm_report(store, report_id)
    except Exception as exc:  # noqa: BLE001 - translated to http status below
        raise _translate(exc) from exc
    finally:
        store.close()
    return {"report_id": record["report_id"], "status": record["status"]}


@app.get("/settings")
def settings_json() -> dict[str, Any]:
    return settings_view()


@app.post("/settings")
def settings_save(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return save_settings(
            str(payload.get("base_url", "")),
            str(payload.get("model", "")),
            str(payload.get("api_key", "")),
        )
    except ModelConfigError as exc:
        raise _translate(exc) from exc


@app.post("/settings/probe")
def settings_probe() -> dict[str, Any]:
    return probe_saved()


@app.delete("/settings")
def settings_clear() -> dict[str, Any]:
    return clear_key()


@app.get("/sample")
def sample() -> dict[str, Any]:
    return _sample()


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok", "version": __version__, "policy": spec.POLICY_VERSION}
