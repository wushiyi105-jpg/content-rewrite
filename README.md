# 多平台改写

一稿多投适配器：同一份原稿，按平台结构要求拆成公众号、小红书、微博等可发布成稿，字数与结构由程序核验。本仓是「内容/创作」场景的独立任务，不做通用聊天壳。

## 当前阶段

阶段 C：在阶段 B 的 33 项门禁之上，增加运行时 Agent 工具链。模型先查 7 个只读工具（总览、平台详情、段落详情、事实矩阵、相似度指南、结构详情、改写候选），再交多平台终稿；最多 5 步，final 前至少成功调用两个不同工具。确认时重新计算每个 observation 的 sha256 与全部门禁，摘要不一致即拒绝。BYOK 设置写本机 SQLite，Key 本地加密且只回显后四位。

## 核心模型任务

> 按平台目标生成不同内容结构并验证字数事实

正式产物：多平台成稿包

## 硬事实口径（程序先算，模型不得改写）

| 项目 | 口径 |
| --- | --- |
| 字数 | 汉字逐字计 1，`[A-Za-z0-9]` 连续 token 计 1，标点/空白/符号不计 |
| 平台结构 | 每个平台固定的分节标签与顺序（如公众号 引子/背景/要点/行动） |
| 平台窗口 | 每个平台各自的标题字数、正文字数、话题标签数量区间 |
| 数字保真 | 原稿数字 token 必须出现在每个平台正文；不得新增原稿没有的数字 |
| 链接策略 | 允许外链的平台必须原样保留原稿链接；不允许外链的平台正文不得出现链接 |
| 差异化 | 跨平台正文二元组相似度 ≤ 0.75，各平台标题互不重复 |
| 事实回显 | 模型必须回显程序测算的原稿硬事实，逐项比对，改一个数即失败 |

## 快速开始

```bash
python -m venv .venv
. .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

# 1) 校验输入、看硬事实（不调用模型）
python -m content_rewrite intake --input examples/content-rewrite-case.json --out draft.json

# 2) 调用运行时模型生成成稿包（需要 CONTENT_REWRITE_MODEL_* 三个必填变量）
python -m content_rewrite run --input examples/content-rewrite-case.json

# 3) 查看 / 导出 / 改稿 / 确认
python -m content_rewrite show --report-id CRW-XXXXXXXXXXXX
python -m content_rewrite export --report-id CRW-XXXXXXXXXXXX --out package.txt --format txt
python -m content_rewrite revise --report-id CRW-XXXXXXXXXXXX --edits edits.json
python -m content_rewrite confirm --report-id CRW-XXXXXXXXXXXX

uvicorn content_rewrite.iface.web:app --reload
# Agent 跑样例：POST /agent/run；确认：POST /agent/confirm
# BYOK：浏览器打开 /settings/page，保存后仅在本机 SQLite 生效
```

CLI 退出码：`2` 输入非法、`3` 模型未配置、`4` 模型超时、`5` 模型输出或门禁失败、`6` 改稿被拒、`7` 未找到、`8` 已确认锁定。

## 接口

Web（26 个端点，8 个页面）：

- 页面：`/` 首页、`/workbench` 工作台、`/reports/page` 成稿库、`/intake/page` 录入、`/agent/page` Agent、`/page?report_id=` 详情、`/settings/page` BYOK、`/about` 边界
- `POST /intake` 校验输入并返回 `model_pending` 草稿
- `GET|POST /reports` 列表 / 生成成稿包（POST 会调用一次模型）
- `GET /reports/{id}` 元信息；`GET /package/{id}` 成稿包纯文本；`GET /platforms/{id}` 平台字数与相似度
- `POST /edits` 改稿（`titles` / `bodies` 两组，改后重跑 33 项门禁）
- `POST /agent/run` 或 `POST /api/agent` 走 tool-or-final 计划并落库
- `POST /agent/confirm` Agent 确认（重放工具观察 + 重算门禁）
- `GET /runs` Agent 统计与记录；`POST /confirm` 兼容普通确认
- `GET|POST|DELETE /settings` 读取 / 保存 / 清空 BYOK；`POST /settings/probe` 连通测试
- `GET /sample` 样例；`GET /healthz` 健康检查

## 环境变量

| 变量 | 用途 |
| --- | --- |
| `CONTENT_REWRITE_MODEL_BASE_URL` | OpenAI 兼容端点（`/chat/completions`） |
| `CONTENT_REWRITE_MODEL_API_KEY` | Key；可经 BYOK 页加密写入本机 SQLite，不入仓、不进日志 |
| `CONTENT_REWRITE_MODEL_NAME` | 模型名 |
| `CONTENT_REWRITE_MODEL_TIMEOUT` | 单次请求超时秒数，默认 30 |
| `CONTENT_REWRITE_DB` | SQLite 路径，默认 `build/content-rewrite.sqlite3` |
| `CONTENT_REWRITE_SYNTHETIC_EVIDENCE` | 合成证据输出路径（CI 用） |

## 输入样例

`examples/content-rewrite-case.json` 是合成样例：虚拟产品「青柚协作」的一条产品更新，要发公众号、小红书、微博三个平台。它只用于门禁与合成证据，不代表真实发布记录。

## 目录

```text
content_rewrite/
  domain/
    spec.py       平台画像、窗口、33 项门禁说明
    facts.py      原稿硬事实测算（字数/段落/数字/链接/锚点）
    model.py      运行时模型调用、输出解析与连通探测
    gate.py       33 项门禁逐项判定与指标复算
    tools.py      7 个只读事实工具与稳定观测摘要
    plan.py       tool-or-final 计划、步数上限与工具重放
    agent.py      Agent 运行、确认、重放与篡改拒绝
    ai_settings.py  BYOK 单行设置、本地加密与掩码
    render.py     8 节报告与成稿包渲染
    store.py      SQLite 落库（含 Agent 计划摘要）
    engine.py     编排、改稿、确认、证据
  iface/          Typer CLI / FastAPI Web（26 端点）
  templates/      8 个页面 + base
examples/         合成输入
scripts/          合成证据、Agent 证据与 UI 种子脚本（stub 模型，不联网）
docs/             产品标准、能力边界、构建状态
tests/            契约 / 事实 / 模型 / 门禁 / 流程测试
```

## 开发边界

- Python 3.10+；依赖见 `pyproject.toml`（运行与 dev 分开）。
- 不在仓库内提交真实 Key；`.env.example` 只列变量名。
- 合成证据用本机 stub 端点跑真实 HTTP 路径，真实模型效果另行记录。
- 商用标准见 `docs/PRODUCT_STANDARD.md`，能力边界见 `docs/AI_CAPABILITIES.md`。

## 作者

Seraphina Quinn · GitHub @wushiyi105-jpg · MarlysVervaeke@outlook.com
