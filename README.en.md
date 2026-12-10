# 多平台改写

一稿多投适配器. This repository is an independent task tool for the "内容/创作" domain, not a generic chat wrapper.

## Stage

Stage A: original repository skeleton. The runtime model path is not implemented yet. The CLI and Web entry points currently validate input, summarize deterministic facts, and emit a `model_pending` draft only. Stage B will add the real model call, confirmation, persistence, and export.

## Core model task

> 按平台目标生成不同内容结构并验证字数事实

Formal artifact: 多平台成稿包

The model performs semantic judgement, evidence selection, attribution, routing, or generation. Amounts, ratios, thresholds, and eligibility are computed by code first and cannot be rewritten by the model. Missing model configuration, timeouts, invalid output, and unknown references keep an explicit failure state; they never fabricate success.

## Quick start

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
python -m content_rewrite intake --input examples/content-rewrite-case.json --out draft.json
uvicorn content_rewrite.iface.web:app --reload
```

## Author

Xiaomi · GitHub @wushiyi105-jpg · 17612850106
