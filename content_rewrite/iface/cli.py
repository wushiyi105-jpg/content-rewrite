"""Typer command line for content_rewrite."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from content_rewrite import __version__
from content_rewrite.domain.engine import (
    AlreadyConfirmedError,
    CaseValidationError,
    EditRejectedError,
    TamperError,
    apply_edits,
    build_draft,
    confirm_report,
    load_case,
    run_report,
)
from content_rewrite.domain.gate import GateFailure
from content_rewrite.domain.model import (
    ModelConfigError,
    ModelHTTPError,
    ModelOutputError,
    ModelTimeoutError,
)
from content_rewrite.domain.store import Store

app = typer.Typer(help="多平台改写：一稿多投适配器")
console = Console()

EXIT_INPUT = 2
EXIT_CONFIG = 3
EXIT_TIMEOUT = 4
EXIT_OUTPUT = 5
EXIT_EDIT = 6
EXIT_MISSING = 7
EXIT_LOCKED = 8


def _fail(code: int, message: str) -> None:
    console.print(f"[red]{message}[/red]")
    raise typer.Exit(code)


@app.command()
def intake(
    input_path: Annotated[Path, typer.Option("--input", "-i", exists=True, dir_okay=False)],
    out: Annotated[Path, typer.Option("--out", "-o", dir_okay=False)],
) -> None:
    """Validate a case and write a model-pending draft."""
    try:
        draft = build_draft(load_case(input_path))
    except (CaseValidationError, json.JSONDecodeError, OSError) as exc:
        _fail(EXIT_INPUT, f"输入无效：{exc}")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(draft, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    console.print(f"[green]已写出草稿：{out}[/green]")
    console.print("状态：model_pending（尚未调用模型）")


@app.command()
def run(
    input_path: Annotated[Path, typer.Option("--input", "-i", exists=True, dir_okay=False)],
    db: Annotated[Path | None, typer.Option("--db", dir_okay=False)] = None,
) -> None:
    """Call the runtime model once and store a gated package."""
    try:
        case = load_case(input_path)
    except (json.JSONDecodeError, OSError) as exc:
        _fail(EXIT_INPUT, f"输入无效：{exc}")
    store = Store(db)
    try:
        record = run_report(case, store)
    except CaseValidationError as exc:
        _fail(EXIT_INPUT, f"输入无效：{exc}")
    except ModelConfigError as exc:
        _fail(EXIT_CONFIG, f"模型未配置：{exc}")
    except ModelTimeoutError as exc:
        _fail(EXIT_TIMEOUT, f"模型超时：{exc}")
    except ModelHTTPError as exc:
        _fail(EXIT_OUTPUT, f"模型返回错误：{exc}")
    except ModelOutputError as exc:
        _fail(EXIT_OUTPUT, f"模型输出非法：{exc}")
    except GateFailure as exc:
        _fail(EXIT_OUTPUT, f"门禁未通过：{exc}")
    finally:
        store.close()
    console.print(f"[green]成稿包：{record['report_id']}[/green]")
    console.print(
        f"平台 {record['platform_count']} 个，合计正文 {record['body_total']} 字，"
        f"门禁 {record['gates_passed']}/{record['gates_total']}"
    )


@app.command(name="show")
def show(
    report_id: Annotated[str, typer.Option("--report-id")],
    db: Annotated[Path | None, typer.Option("--db", dir_okay=False)] = None,
) -> None:
    """Print a stored report."""
    with Store(db) as store:
        record = store.get(report_id)
    if record is None:
        _fail(EXIT_MISSING, f"未找到：{report_id}")
    console.print(record["report"])


@app.command()
def export(
    report_id: Annotated[str, typer.Option("--report-id")],
    out: Annotated[Path, typer.Option("--out", "-o", dir_okay=False)],
    fmt: Annotated[str, typer.Option("--format")] = "txt",
    db: Annotated[Path | None, typer.Option("--db", dir_okay=False)] = None,
) -> None:
    """Export a stored report (md) or package (txt)."""
    with Store(db) as store:
        record = store.get(report_id)
    if record is None:
        _fail(EXIT_MISSING, f"未找到：{report_id}")
    if fmt not in {"md", "txt"}:
        _fail(EXIT_INPUT, "format 只能是 md 或 txt")
    content = record["report"] if fmt == "md" else record["package"]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(content, encoding="utf-8")
    console.print(f"[green]已导出 {fmt}：{out}[/green]")


@app.command()
def revise(
    report_id: Annotated[str, typer.Option("--report-id")],
    edits_path: Annotated[Path, typer.Option("--edits", exists=True, dir_okay=False)],
    db: Annotated[Path | None, typer.Option("--db", dir_okay=False)] = None,
) -> None:
    """Apply manual title/body edits and re-run all gates."""
    try:
        edits = json.loads(edits_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        _fail(EXIT_EDIT, f"改稿文件非法：{exc}")
    with Store(db) as store:
        try:
            record = apply_edits(store, report_id, edits)
        except KeyError:
            _fail(EXIT_MISSING, f"未找到：{report_id}")
        except AlreadyConfirmedError as exc:
            _fail(EXIT_LOCKED, f"已确认，锁定：{exc}")
        except EditRejectedError as exc:
            _fail(EXIT_EDIT, f"改稿被拒：{exc}")
    console.print(f"[green]已改稿：v{record['version']}[/green]")


@app.command()
def confirm(
    report_id: Annotated[str, typer.Option("--report-id")],
    db: Annotated[Path | None, typer.Option("--db", dir_okay=False)] = None,
) -> None:
    """Confirm a package after verifying proof hash and gates."""
    with Store(db) as store:
        try:
            record = confirm_report(store, report_id)
        except KeyError:
            _fail(EXIT_MISSING, f"未找到：{report_id}")
        except AlreadyConfirmedError as exc:
            _fail(EXIT_LOCKED, f"已确认：{exc}")
        except TamperError as exc:
            _fail(EXIT_OUTPUT, f"报告被篡改：{exc}")
        except GateFailure as exc:
            _fail(EXIT_OUTPUT, f"门禁未通过：{exc}")
    console.print(f"[green]已确认：{record['report_id']}[/green]")


@app.command()
def history(
    limit: Annotated[int, typer.Option("--limit")] = 10,
    db: Annotated[Path | None, typer.Option("--db", dir_okay=False)] = None,
) -> None:
    """List recent packages."""
    with Store(db) as store:
        rows = store.history(limit)
    for row in rows:
        console.print(
            f"{row['report_id']} v{row['version']} {row['status']} "
            f"platforms={row['platform_count']} body={row['body_total']} "
            f"gates={row['gates_passed']}/{row['gates_total']}"
        )
    console.print(f"合计 {len(rows)} 条")


@app.command()
def doctor() -> None:
    """Report package and sample availability."""
    sample = Path(__file__).resolve().parents[2] / "examples" / "content-rewrite-case.json"
    console.print(f"package=content_rewrite version={__version__}")
    console.print(f"sample={'ok' if sample.exists() else 'missing'} path={sample}")
    if not sample.exists():
        raise typer.Exit(1)


if __name__ == "__main__":
    app()
