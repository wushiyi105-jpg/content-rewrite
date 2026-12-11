"""Multi-platform package pipeline: facts, runtime model, gates, storage, evidence."""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from content_rewrite.domain import spec
from content_rewrite.domain.facts import (
    FactsError,
    compute_facts,
    count_chars,
    draft_text,
    sha256_text,
    split_paragraphs,
    trace_text,
)
from content_rewrite.domain.gate import GateFailure, after_metrics, run_gates
from content_rewrite.domain.model import (
    HttpTransport,
    ModelOutputError,
    build_messages,
    parse_output,
)
from content_rewrite.domain.render import render_package, render_report
from content_rewrite.domain.store import Store

ENV_EVIDENCE = "CONTENT_REWRITE_SYNTHETIC_EVIDENCE"
EDITABLE_GROUPS = ("titles", "bodies")


class CaseValidationError(ValueError):
    """Raised when an input case misses required facts or sources."""


class EditRejectedError(ValueError):
    """Raised when an edit targets an unknown platform/group or breaks a gate."""

    def __init__(self, message: str, gates: list[dict[str, Any]] | None = None) -> None:
        super().__init__(message)
        self.gates = gates or []


class AlreadyConfirmedError(RuntimeError):
    """Raised when a confirmed package is edited again."""


class TamperError(RuntimeError):
    """Raised when the stored package no longer matches its proof hash."""


def load_case(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise CaseValidationError("case root must be a JSON object")
    return data


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise CaseValidationError(f"{field} must be a non-empty string")
    return value.strip()


def validate_case(case: dict[str, Any]) -> None:
    for field in ("case_id", "title", "context", "facts", "sources"):
        if field not in case:
            raise CaseValidationError(f"missing field: {field}")
    for field in ("case_id", "title", "context"):
        _text(case[field], field)
    if not isinstance(case["facts"], dict) or not case["facts"]:
        raise CaseValidationError("facts must be a non-empty object")
    if not isinstance(case["sources"], list) or not case["sources"]:
        raise CaseValidationError("sources must be a non-empty array")
    for index, source in enumerate(case["sources"]):
        if not isinstance(source, dict):
            raise CaseValidationError(f"sources[{index}] must be an object")
        _text(source.get("name"), f"sources[{index}].name")
        _text(source.get("version"), f"sources[{index}].version")


def canonical_digest(case: dict[str, Any]) -> str:
    payload = json.dumps(case, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _facts_of(case: dict[str, Any]) -> dict[str, Any]:
    try:
        return compute_facts(case)
    except FactsError as exc:
        raise CaseValidationError(str(exc)) from exc


def build_draft(case: dict[str, Any]) -> dict[str, Any]:
    validate_case(case)
    facts = _facts_of(case)
    return {
        "schema_version": spec.SCHEMA_VERSION,
        "case_id": case["case_id"].strip(),
        "status": "model_pending",
        "stage": "bootstrap",
        "artifact_kind": spec.ARTIFACT_KIND,
        "model_task": spec.MODEL_TASK,
        "input_sha256": canonical_digest(case),
        "hard_fact_summary": {
            "source_title_chars": facts["source_title_chars"],
            "source_body_chars": facts["source_body_chars"],
            "source_paragraph_count": facts["source_paragraph_count"],
            "platforms": facts["counts"]["platforms"],
            "numbers": facts["counts"]["numbers"],
            "links": facts["counts"]["links"],
        },
        "platforms": facts["profiles"],
        "anchors": facts["anchors"],
        "source_refs": [{"id": item["id"], "name": item["name"]} for item in facts["sources"]],
        "notice": (
            "阶段 A 只做输入校验与硬事实测算；正式成稿包必须由运行时模型生成，"
            f"经 {len(spec.CHECK_LABELS)} 项门禁校验后才可确认保存。"
        ),
    }


def _report_id(case: dict[str, Any], facts: dict[str, Any]) -> str:
    seed = canonical_digest(case) + ":" + sha256_text(draft_text(facts))
    return spec.REPORT_PREFIX + sha256_text(seed)[:12].upper()


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _stored_facts(facts: dict[str, Any]) -> dict[str, Any]:
    payload = json.loads(json.dumps(facts, ensure_ascii=False))
    payload["draft_sha256"] = sha256_text(trace_text(facts))
    return payload


def _write_evidence(record: dict[str, Any]) -> None:
    target = os.environ.get(ENV_EVIDENCE, "").strip()
    if not target:
        return
    path = Path(target)
    path.parent.mkdir(parents=True, exist_ok=True)
    metrics = after_metrics(record["facts"], record["payload"])
    payload = {
        "report_id": record["report_id"],
        "case_id": record["case_id"],
        "http_requests": 1,
        "policy": spec.POLICY_VERSION,
        "counts": record["facts"]["counts"],
        "source": {
            "title_chars": record["facts"]["source_title_chars"],
            "body_chars": record["facts"]["source_body_chars"],
            "paragraph_count": record["facts"]["source_paragraph_count"],
        },
        "platforms": [
            {
                "platform": row["platform"],
                "title_chars": row["title_chars"],
                "body_chars": row["body_chars"],
                "window": (row["profile"] or {}).get("body_range", []),
                "hashtags": len(row["hashtags"]),
            }
            for row in metrics["rows"]
        ],
        "max_similarity": metrics["max_similarity"],
        "body_total": metrics["body_total"],
        "gates": {"passed": record["gates_passed"], "total": record["gates_total"]},
        "bytes": {
            "report": len(record["report"].encode("utf-8")),
            "package": len(record["package"].encode("utf-8")),
        },
        "digests": {
            "input_sha256": record["input_sha256"],
            "draft_sha256": record["facts"]["draft_sha256"],
            "report_sha256": record["proof"],
            "package_sha256": sha256_text(record["package"]),
        },
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _record_from(
    case: dict[str, Any],
    facts: dict[str, Any],
    output: dict[str, Any],
    report_id: str,
    version: int = 1,
) -> dict[str, Any]:
    metrics = after_metrics(facts, output)
    report = render_report(facts, output, [], report_id)
    gates = run_gates(facts, output, report)
    if not all(item["passed"] for item in gates):
        raise GateFailure(gates)
    report = render_report(facts, output, gates, report_id)
    return {
        "report_id": report_id,
        "case_id": case["case_id"].strip(),
        "title": facts["goal"],
        "input_sha256": canonical_digest(case),
        "version": version,
        "status": "draft",
        "platform_count": metrics["platform_count"],
        "body_total": metrics["body_total"],
        "max_similarity": metrics["max_similarity"],
        "gates_passed": sum(1 for item in gates if item["passed"]),
        "gates_total": len(gates),
        "payload": output,
        "facts": _stored_facts(facts),
        "gates": gates,
        "report": report,
        "package": render_package(facts, output),
        "proof": sha256_text(report),
        "edits": [],
        "updated_at": _now(),
    }


def run_report(
    case: dict[str, Any],
    store: Store,
    transport: Any | None = None,
) -> dict[str, Any]:
    validate_case(case)
    facts = _facts_of(case)
    if transport is None:
        transport = HttpTransport()
    content = transport.complete(build_messages(facts))
    output = parse_output(content)
    record = _record_from(case, facts, output, _report_id(case, facts))
    store.save(record)
    _write_evidence(record)
    return record


def _sync_claims(output: dict[str, Any]) -> None:
    for item in output["platforms"]:
        body = "\n\n".join(
            str(section.get("text", "")).strip()
            for section in item.get("sections", [])
            if isinstance(section, dict) and str(section.get("text", "")).strip()
        )
        item["char_claims"] = {
            "title_chars": count_chars(str(item.get("title", ""))),
            "body_chars": count_chars(body),
        }


def apply_edits(store: Store, report_id: str, edits: dict[str, Any]) -> dict[str, Any]:
    record = store.get(report_id)
    if record is None:
        raise KeyError(report_id)
    if record["status"] == "confirmed":
        raise AlreadyConfirmedError("confirmed packages are locked")
    if not isinstance(edits, dict) or not edits:
        raise EditRejectedError("edits must be a non-empty object")
    unknown = [key for key in edits if key not in EDITABLE_GROUPS]
    if unknown:
        raise EditRejectedError("groups not editable: " + ", ".join(unknown))
    output = json.loads(json.dumps(record["payload"], ensure_ascii=False))
    by_platform = {item["platform"]: item for item in output["platforms"]}
    for group, values in edits.items():
        if not isinstance(values, dict) or not values:
            raise EditRejectedError(f"{group} must be a non-empty object")
        for platform, value in values.items():
            if platform not in by_platform:
                raise EditRejectedError(f"unknown platform: {platform}")
            if not isinstance(value, str) or not value.strip():
                raise EditRejectedError(f"{group}.{platform} must be a non-empty string")
            item = by_platform[platform]
            if group == "titles":
                item["title"] = value.strip()
                continue
            paragraphs = split_paragraphs(value)
            structure = spec.PLATFORM_STRUCTURES[platform]
            if len(paragraphs) != len(structure):
                raise EditRejectedError(
                    f"{platform} body needs {len(structure)} sections, got {len(paragraphs)}"
                )
            item["sections"] = [
                {"label": label, "text": text}
                for label, text in zip(structure, paragraphs, strict=True)
            ]
    _sync_claims(output)
    report = render_report(record["facts"], output, [], report_id)
    gates = run_gates(record["facts"], output, report)
    failed = [item for item in gates if not item["passed"]]
    if failed:
        raise EditRejectedError(
            "edit breaks gates: " + ", ".join(item["gate"] for item in failed), gates
        )
    report = render_report(record["facts"], output, gates, report_id)
    metrics = after_metrics(record["facts"], output)
    record.update(
        {
            "version": record["version"] + 1,
            "payload": output,
            "gates": gates,
            "gates_passed": sum(1 for item in gates if item["passed"]),
            "gates_total": len(gates),
            "report": report,
            "package": render_package(record["facts"], output),
            "proof": sha256_text(report),
            "platform_count": metrics["platform_count"],
            "body_total": metrics["body_total"],
            "max_similarity": metrics["max_similarity"],
            "updated_at": _now(),
        }
    )
    record["edits"].append(
        {"version": record["version"], "groups": sorted(edits), "note": "手动改稿"}
    )
    store.save(record)
    return record


def confirm_report(store: Store, report_id: str) -> dict[str, Any]:
    record = store.get(report_id)
    if record is None:
        raise KeyError(report_id)
    if record["status"] == "confirmed":
        raise AlreadyConfirmedError("package already confirmed")
    if sha256_text(record["report"]) != record["proof"]:
        raise TamperError("report was modified outside the pipeline")
    failed = [item for item in record["gates"] if not item["passed"]]
    if failed or len(record["gates"]) != len(spec.CHECK_LABELS):
        raise GateFailure(record["gates"])
    record["status"] = "confirmed"
    record["updated_at"] = _now()
    store.save(record)
    return record


__all__ = [
    "AlreadyConfirmedError",
    "CaseValidationError",
    "EditRejectedError",
    "ModelOutputError",
    "TamperError",
    "apply_edits",
    "build_draft",
    "canonical_digest",
    "confirm_report",
    "load_case",
    "run_report",
    "validate_case",
]
