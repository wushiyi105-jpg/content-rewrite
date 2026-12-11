"""Synthetic evidence run: stub model, gates, determinism and failure modes."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from content_rewrite.domain import spec  # noqa: E402
from content_rewrite.domain.engine import build_draft, run_report  # noqa: E402
from content_rewrite.domain.facts import compute_facts, sha256_text  # noqa: E402
from content_rewrite.domain.gate import GateFailure, after_metrics  # noqa: E402
from content_rewrite.domain.model import ModelConfigError, build_messages  # noqa: E402
from content_rewrite.domain.store import Store  # noqa: E402
from tests.fixture_model import StubModel, build_output  # noqa: E402

BUILD = ROOT / "build"
CASE_PATH = ROOT / "examples" / "content-rewrite-case.json"
ENV_NAMES = (
    "CONTENT_REWRITE_MODEL_BASE_URL",
    "CONTENT_REWRITE_MODEL_API_KEY",
    "CONTENT_REWRITE_MODEL_NAME",
    "CONTENT_REWRITE_MODEL_TIMEOUT",
)


def load_case() -> dict[str, Any]:
    return json.loads(CASE_PATH.read_text(encoding="utf-8"))


def main() -> int:
    BUILD.mkdir(parents=True, exist_ok=True)
    case = load_case()
    facts = compute_facts(case)
    draft = build_draft(case)
    summary: dict[str, Any] = {
        "policy": spec.POLICY_VERSION,
        "schema_version": spec.SCHEMA_VERSION,
        "draft_status": draft["status"],
        "platforms": facts["platforms"],
        "source": {
            "title_chars": facts["source_title_chars"],
            "body_chars": facts["source_body_chars"],
            "paragraph_count": facts["source_paragraph_count"],
        },
        "counts": facts["counts"],
        "anchors": facts["anchors"],
    }

    with StubModel() as stub:
        for name, value in (
            ("CONTENT_REWRITE_MODEL_BASE_URL", stub.base_url),
            ("CONTENT_REWRITE_MODEL_API_KEY", "synthetic-key"),
            ("CONTENT_REWRITE_MODEL_NAME", "synthetic-model"),
            ("CONTENT_REWRITE_MODEL_TIMEOUT", "10"),
        ):
            os.environ[name] = value
        store_path = BUILD / "ci-content-rewrite.sqlite3"
        if store_path.exists():
            store_path.unlink()
        with Store(store_path) as store:
            record = run_report(case, store)
        second_path = BUILD / "ci-content-rewrite-2.sqlite3"
        if second_path.exists():
            second_path.unlink()
        with Store(second_path) as store:
            again = run_report(case, store)

        summary.update(
            {
                "report_id": record["report_id"],
                "http_requests": len(stub.requests),
                "gates": {"passed": record["gates_passed"], "total": record["gates_total"]},
                "platform_count": record["platform_count"],
                "body_total": record["body_total"],
                "max_similarity": round(record["max_similarity"], 4),
                "platform_chars": [
                    {
                        "platform": row["platform"],
                        "title_chars": row["title_chars"],
                        "body_chars": row["body_chars"],
                        "window": (row["profile"] or {}).get("body_range"),
                    }
                    for row in after_metrics(facts, record["payload"])["rows"]
                ],
                "report_bytes": len(record["report"].encode("utf-8")),
                "package_bytes": len(record["package"].encode("utf-8")),
                "report_sha256": record["proof"],
                "package_sha256": sha256_text(record["package"]),
                "deterministic": record["report"] == again["report"]
                and record["package"] == again["package"]
                and record["report_id"] == again["report_id"],
            }
        )

        payload = json.loads(build_messages(facts)[-1]["content"])
        broken = build_output(payload)
        weibo = next(item for item in broken["platforms"] if item["platform"] == "weibo")
        weibo["sections"][1]["text"] = weibo["sections"][1]["text"].replace("48 小时内", "两天内")

        class BrokenTransport:
            def complete(self, messages: list[dict[str, str]]) -> str:  # noqa: ARG002
                return json.dumps(broken, ensure_ascii=False)

        failed_gate = ""
        try:
            run_report(case, Store(BUILD / "ci-content-rewrite-broken.sqlite3"),
                       transport=BrokenTransport())
        except GateFailure as exc:
            hit = [item["gate"] for item in exc.gates if not item["passed"]]
            failed_gate = ",".join(hit)
        summary["gate_failure"] = failed_gate

        for name in ENV_NAMES:
            os.environ.pop(name, None)
        missing = ""
        try:
            run_report(case, Store(BUILD / "ci-content-rewrite-3.sqlite3"))
        except ModelConfigError:
            missing = "ModelConfigError"
        summary["missing_config"] = missing

    (BUILD / "sheet.md").write_text(record["report"], encoding="utf-8")
    (BUILD / "package.txt").write_text(record["package"], encoding="utf-8")
    (BUILD / "draft.json").write_text(
        json.dumps(draft, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
