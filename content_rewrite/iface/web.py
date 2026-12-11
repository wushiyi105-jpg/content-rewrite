"""FastAPI entry point for content_rewrite."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.templating import Jinja2Templates

from content_rewrite import __version__
from content_rewrite.domain import spec
from content_rewrite.domain.engine import (
    AlreadyConfirmedError,
    CaseValidationError,
    EditRejectedError,
    TamperError,
    apply_edits,
    build_draft,
    confirm_report,
    run_report,
)
from content_rewrite.domain.gate import GateFailure, after_metrics
from content_rewrite.domain.model import ModelConfigError, ModelOutputError, ModelTimeoutError
from content_rewrite.domain.store import Store

app = FastAPI(title="多平台改写", version=__version__)
PACKAGE_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[2]
templates = Jinja2Templates(directory=str(PACKAGE_ROOT / "templates"))


def _store() -> Store:
    return Store()


def _load(report_id: str) -> dict[str, Any]:
    store = _store()
    try:
        record = store.get(report_id)
    finally:
        store.close()
    if record is None:
        raise HTTPException(status_code=404, detail=f"unknown report: {report_id}")
    return record


def _translate(exc: Exception) -> HTTPException:
    if isinstance(exc, KeyError):
        return HTTPException(status_code=404, detail="unknown report")
    if isinstance(exc, (CaseValidationError, EditRejectedError, GateFailure, ModelOutputError)):
        return HTTPException(status_code=422, detail=str(exc))
    if isinstance(exc, ModelConfigError):
        return HTTPException(status_code=503, detail=str(exc))
    if isinstance(exc, ModelTimeoutError):
        return HTTPException(status_code=504, detail=str(exc))
    if isinstance(exc, (AlreadyConfirmedError, TamperError)):
        return HTTPException(status_code=409, detail=str(exc))
    return HTTPException(status_code=500, detail=str(exc))


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    store = _store()
    try:
        counts = store.counts()
        recent = store.history(5)
    finally:
        store.close()
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "title": "多平台改写",
            "model_task": spec.MODEL_TASK,
            "artifact": spec.ARTIFACT_KIND,
            "counts": counts,
            "recent": recent,
            "stage": f"B · 运行时模型 + {len(spec.CHECK_LABELS)} 项门禁",
        },
    )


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
        return {"items": store.history(limit)}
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
    }


@app.get("/page", response_class=HTMLResponse)
def page(request: Request, report_id: str) -> HTMLResponse:
    record = _load(report_id)
    metrics = after_metrics(record["facts"], record["payload"])
    return templates.TemplateResponse(
        request=request,
        name="card.html",
        context={
            "record": record,
            "metrics": metrics,
            "gates": record["gates"],
            "labels": spec.CHECK_LABELS,
        },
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


@app.post("/confirm")
def confirm(payload: dict[str, Any]) -> dict[str, Any]:
    report_id = str(payload.get("report_id", ""))
    if not report_id:
        raise HTTPException(status_code=422, detail="report_id is required")
    store = _store()
    try:
        record = confirm_report(store, report_id)
    except Exception as exc:  # noqa: BLE001 - translated to http status below
        raise _translate(exc) from exc
    finally:
        store.close()
    return {"report_id": record["report_id"], "status": record["status"]}


@app.get("/sample")
def sample() -> dict[str, Any]:
    path = REPO_ROOT / "examples" / "content-rewrite-case.json"
    return json.loads(path.read_text(encoding="utf-8"))


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok", "version": __version__, "policy": spec.POLICY_VERSION}
