# 多平台改写

One draft, many platforms: split a single source draft into publish-ready versions for WeChat, Xiaohongshu, Weibo, LinkedIn and short-video scripts, with character counts and structure verified by code. This repository is an independent task tool for the "内容/创作" domain, not a generic chat wrapper.

## Stage

Stage B: the runtime model is part of the core task and 33 program gates decide pass/fail. Code only computes deterministic facts (source length, paragraphs, numbers, links, platform windows, similarity); the model writes platform drafts and the change log. Any hard constraint violation rejects the whole package.

## Core model task

> 按平台目标生成不同内容结构并验证字数事实

Formal artifact: 多平台成稿包

## Deterministic facts (computed by code, never rewritten by the model)

| Item | Rule |
| --- | --- |
| Character count | one per CJK character, one per latin/number token; punctuation and spaces are not counted |
| Platform structure | fixed section labels and order per platform |
| Platform windows | per-platform title length, body length and hashtag count ranges |
| Number fidelity | every source number must appear in every platform body; no new numbers |
| Link policy | platforms that allow links must keep the source link; platforms that do not must contain no link |
| Differentiation | cross-platform body bigram similarity ≤ 0.75, titles must differ |
| Fact echo | the model must echo the measured source facts; any mismatch fails |

## Quick start

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"

python -m content_rewrite intake --input examples/content-rewrite-case.json --out draft.json
python -m content_rewrite run --input examples/content-rewrite-case.json   # needs CONTENT_REWRITE_MODEL_*
python -m content_rewrite export --report-id CRW-XXXXXXXXXXXX --out package.txt --format txt
uvicorn content_rewrite.iface.web:app --reload
```

CLI exit codes: `2` invalid input, `3` model not configured, `4` model timeout, `5` invalid model output or gate failure, `6` edit rejected, `7` not found, `8` already confirmed.

## Author

Seraphina Quinn · GitHub @wushiyi105-jpg · MarlysVervaeke@outlook.com
