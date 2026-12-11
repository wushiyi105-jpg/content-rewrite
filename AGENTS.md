# AGENTS.md

本仓属于 `next40-20261210`，任务 ID `next40-36-content-rewrite-20261210`。

## 必读

1. `docs/PRODUCT_STANDARD.md`：立项与商用交付标准。
2. `docs/AI_CAPABILITIES.md`：本仓模型任务、规则边界与当前阶段。
3. `docs/BUILD_STATUS.md`：当前构建事实，不得把骨架写成完成。

## 工程入口

- CLI：`python -m content_rewrite run --input examples/content-rewrite-case.json`（需 `CONTENT_REWRITE_MODEL_*`）
- 只校验不调用模型：`python -m content_rewrite intake --input examples/content-rewrite-case.json --out draft.json`
- Web：`uvicorn content_rewrite.iface.web:app`
- 合成证据：`python scripts/ci_evidence.py`（本机 stub 端点，不联网、不用真实 Key）
- 测试：`pytest -q`
- 静态检查：`ruff check .`

## 硬约束

- 模型必须参与正式核心结果；规则只能完成可复算硬事实，不能假装模型成功。
- 字数、窗口、数字、链接、结构与相似度等硬条件不能被模型改写；模型声明与实测不符即整份退回。
- 无 Key、超时、非法输出、未知引用时保留失败状态和输入草稿。
- 不使用真实 Key 提交或截图；合成端点与真实模型效果分开记录。
- 不 fork、不导入第三方仓库历史、不复制成品改标。
