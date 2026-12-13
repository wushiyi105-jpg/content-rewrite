# 多平台改写

一稿多投适配器：同一份原稿，按平台结构要求拆成公众号、小红书、微博等可发布成稿，字数与结构由程序核验。本仓是「内容/创作」场景的独立任务，不做通用聊天壳。

## 当前阶段

阶段 B：运行时模型参与核心任务，33 项程序门禁逐项判定。规则只做可复算的硬事实（原稿字数、段落、数字、链接、平台窗口、相似度），模型负责写各平台成稿与改动说明；任一硬指标越界整份退回。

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
```

CLI 退出码：`2` 输入非法、`3` 模型未配置、`4` 模型超时、`5` 模型输出或门禁失败、`6` 改稿被拒、`7` 未找到、`8` 已确认锁定。

## 接口

Web（11 个端点）：

- `GET /` 首页（成稿包数、已确认数、累计门禁项、最近 5 条）
- `POST /intake` 校验输入并返回 `model_pending` 草稿
- `GET|POST /reports` 列表 / 生成成稿包（POST 会调用一次模型）
- `GET /reports/{id}` 元信息；`GET /page?report_id=` 详情页
- `GET /package/{id}` 成稿包纯文本；`GET /platforms/{id}` 平台字数与相似度
- `POST /edits` 改稿（`titles` / `bodies` 两组，改后重跑 33 项门禁）
- `POST /confirm` 确认（校验报告哈希与全部门禁）
- `GET /sample` 样例；`GET /healthz` 健康检查

## 环境变量

| 变量 | 用途 |
| --- | --- |
| `CONTENT_REWRITE_MODEL_BASE_URL` | OpenAI 兼容端点（`/chat/completions`） |
| `CONTENT_REWRITE_MODEL_API_KEY` | Key，仅环境变量，不入库不入仓 |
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
    model.py      运行时模型调用与输出解析
    gate.py       33 项门禁逐项判定与指标复算
    render.py     8 节报告与成稿包渲染
    store.py      SQLite 落库
    engine.py     编排、改稿、确认、证据
  iface/          Typer CLI / FastAPI Web
  templates/      首页与详情页
examples/         合成输入
scripts/          合成证据脚本（stub 模型，不联网）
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
