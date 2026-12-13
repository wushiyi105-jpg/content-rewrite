"""SQLite persistence for content_rewrite."""
from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any

ENV_DB = "CONTENT_REWRITE_DB"
DEFAULT_DB = Path("build") / "content-rewrite.sqlite3"

SCHEMA = """
CREATE TABLE IF NOT EXISTS content_packages (
    report_id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL,
    title TEXT NOT NULL,
    input_sha256 TEXT NOT NULL,
    version INTEGER NOT NULL,
    status TEXT NOT NULL,
    platform_count INTEGER NOT NULL,
    body_total INTEGER NOT NULL,
    max_similarity REAL NOT NULL,
    gates_passed INTEGER NOT NULL,
    gates_total INTEGER NOT NULL,
    payload TEXT NOT NULL,
    facts TEXT NOT NULL,
    gates TEXT NOT NULL,
    report TEXT NOT NULL,
    package TEXT NOT NULL,
    proof TEXT NOT NULL,
    edits TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    agent_plan TEXT NOT NULL DEFAULT '[]',
    plan_sha256 TEXT NOT NULL DEFAULT '',
    final_sha256 TEXT NOT NULL DEFAULT ''
);
"""


def default_db_path() -> Path:
    return Path(os.environ.get(ENV_DB, str(DEFAULT_DB)))


class Store:
    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path else default_db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self._migrate()
        self.conn.commit()

    def _migrate(self) -> None:
        columns = {
            row["name"]
            for row in self.conn.execute("PRAGMA table_info(content_packages)").fetchall()
        }
        for name, ddl in (
            ("agent_plan", "agent_plan TEXT NOT NULL DEFAULT '[]'"),
            ("plan_sha256", "plan_sha256 TEXT NOT NULL DEFAULT ''"),
            ("final_sha256", "final_sha256 TEXT NOT NULL DEFAULT ''"),
        ):
            if name not in columns:
                self.conn.execute(f"ALTER TABLE content_packages ADD COLUMN {ddl}")

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def save(self, record: dict[str, Any]) -> None:
        self.conn.execute(
            """
            INSERT INTO content_packages (
                report_id, case_id, title, input_sha256, version, status, platform_count,
                body_total, max_similarity, gates_passed, gates_total, payload, facts,
                gates, report, package, proof, edits, updated_at,
                agent_plan, plan_sha256, final_sha256
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(report_id) DO UPDATE SET
                title=excluded.title,
                version=excluded.version,
                status=excluded.status,
                platform_count=excluded.platform_count,
                body_total=excluded.body_total,
                max_similarity=excluded.max_similarity,
                gates_passed=excluded.gates_passed,
                gates_total=excluded.gates_total,
                payload=excluded.payload,
                gates=excluded.gates,
                report=excluded.report,
                package=excluded.package,
                proof=excluded.proof,
                edits=excluded.edits,
                updated_at=excluded.updated_at,
                agent_plan=excluded.agent_plan,
                plan_sha256=excluded.plan_sha256,
                final_sha256=excluded.final_sha256
            """,
            (
                record["report_id"],
                record["case_id"],
                record["title"],
                record["input_sha256"],
                record["version"],
                record["status"],
                record["platform_count"],
                record["body_total"],
                record["max_similarity"],
                record["gates_passed"],
                record["gates_total"],
                json.dumps(record["payload"], ensure_ascii=False),
                json.dumps(record["facts"], ensure_ascii=False),
                json.dumps(record["gates"], ensure_ascii=False),
                record["report"],
                record["package"],
                record["proof"],
                json.dumps(record.get("edits", []), ensure_ascii=False),
                record["updated_at"],
                json.dumps(record.get("agent_plan", []), ensure_ascii=False),
                record.get("plan_sha256", ""),
                record.get("final_sha256", ""),
            ),
        )
        self.conn.commit()

    def get(self, report_id: str) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT * FROM content_packages WHERE report_id = ?", (report_id,)
        ).fetchone()
        if row is None:
            return None
        return {
            "report_id": row["report_id"],
            "case_id": row["case_id"],
            "title": row["title"],
            "input_sha256": row["input_sha256"],
            "version": row["version"],
            "status": row["status"],
            "platform_count": row["platform_count"],
            "body_total": row["body_total"],
            "max_similarity": row["max_similarity"],
            "gates_passed": row["gates_passed"],
            "gates_total": row["gates_total"],
            "payload": json.loads(row["payload"]),
            "facts": json.loads(row["facts"]),
            "gates": json.loads(row["gates"]),
            "report": row["report"],
            "package": row["package"],
            "proof": row["proof"],
            "edits": json.loads(row["edits"]),
            "updated_at": row["updated_at"],
            "agent_plan": json.loads(row["agent_plan"]),
            "plan_sha256": row["plan_sha256"],
            "final_sha256": row["final_sha256"],
        }

    def history(self, limit: int = 20) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            """
            SELECT report_id, case_id, title, version, status, platform_count, body_total,
                   max_similarity, gates_passed, gates_total, updated_at
            FROM content_packages ORDER BY updated_at DESC LIMIT ?
            """,
            (int(limit),),
        ).fetchall()
        return [dict(row) for row in rows]

    def counts(self) -> dict[str, int]:
        total = self.conn.execute("SELECT COUNT(*) FROM content_packages").fetchone()[0]
        confirmed = self.conn.execute(
            "SELECT COUNT(*) FROM content_packages WHERE status = 'confirmed'"
        ).fetchone()[0]
        checks = self.conn.execute(
            "SELECT COALESCE(SUM(gates_total), 0) FROM content_packages"
        ).fetchone()[0]
        return {"packages": int(total), "confirmed": int(confirmed), "checks": int(checks)}

    def agent_stats(self) -> dict[str, int]:
        total = self.conn.execute("SELECT COUNT(*) FROM content_packages").fetchone()[0]
        planned = self.conn.execute(
            "SELECT COUNT(*) FROM content_packages WHERE agent_plan <> '[]'"
        ).fetchone()[0]
        confirmed = self.conn.execute(
            "SELECT COUNT(*) FROM content_packages "
            "WHERE status = 'confirmed' AND agent_plan <> '[]'"
        ).fetchone()[0]
        return {
            "agent_runs": int(planned),
            "agent_confirmed": int(confirmed),
            "packages": int(total),
        }


__all__ = ["DEFAULT_DB", "ENV_DB", "Store", "default_db_path"]
