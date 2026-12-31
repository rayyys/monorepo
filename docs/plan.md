# AskData · 项目计划书

v2.1 · 2026-12-31
仓库 `rayyys/monorepo` · 本地 `D:\26dtf\wb` · 分支 `main`

---

## 目录（大纲）

1. 项目定位
2. 最终演示清单
3. 技术选型
4. 架构与目录结构
5. 数据与表结构
6. 查询链路与契约
7. 阶段计划 P0–P7
8. 工程规范
9. 时间表
10. 明确不做
11. 风险与应对
12. 面试叙事
13. 协作约定
14. 变更记录

---

## 1. 项目定位

**一句话**：上传一张表，用大白话提问，它自己写查询、算数、出图、给结论。

**产品名**：AskData（自然语言数据分析台）。

**为什么不是「套壳对话」**：模型网页算不准数、看不到你的文件、画不出可交互的图。这里模型只干两件事——**写查询（SQL）**和**解释结果**；**计算和执行发生在你自己的 SQLite 里**，图表在你自己的页面上渲染。数据不出本机。

**三条目标**（按优先级）：

1. 学会把 LLM 接进一个真实的前后端系统，且 AI 只出现在该出现的位置
2. 打通 Vue3/TS 前端 + Python 后端 + SQL 的双端手感
3. 攒一个能演示、能讲、有 commit 历史的作品

不追求：多用户、权限、复杂 BI、线上部署。

---

## 2. 最终演示清单

| # | 演示 | 对应阶段 |
| --- | --- | --- |
| 1 | 上传一份 CSV → 自动建表并显示字段 | P1 |
| 2 | 问「上个月哪个城市单量最高」→ 出 SQL、表格、柱状图、一句话结论 | P3 / P4 |
| 3 | 追问「按月拆开，只看拼车」→ 上下文接得住、能下钻 | P5 |
| 4 | 故意问一个模型容易写错的 → 查询报错后自动重写一次并答对 | P4 |
| 5 | 让它查「华东区 Top 5 客户」→ 需要 JOIN 也能答对 | P5 |
| 6 | 在 Claude 里问「上个月单量最高的城市是哪个」→ 走 MCP 打到本地 | P6 |

---

## 3. 技术选型

| 层 | 选型 | 理由 / 备注 |
| --- | --- | --- |
| 前端 | Vue 3 + Vite + TypeScript | TS 从 P3 的类型定义开始是主力 |
| 图表 | ECharts 5（按需引入） | bar / line / pie 三种够用，其余退表格 |
| 后端 | Python 3.13 + FastAPI + uvicorn | 环境已装（3.13.14） |
| 模型调用 | `openai` SDK，DeepSeek base_url | 只传 schema 和问题，不传数据 |
| 数据 | SQLite（`server/data/app.db`） | 零部署；只读连接执行查询 |
| CSV 读取 | pandas（`read_csv` + `to_sql`） | 只用于导入与类型推断，不参与查询 |
| 校验 | pydantic v2 | 模型输出契约、SQL 守卫、图表规格 |
| 流式 | SSE（`StreamingResponse`） | 只用于「结论」这段文字 |
| 测试 | pytest | 优先测 sql_guard、chart 规格、eval |

**模型**：DeepSeek（`model=deepseek-chat`，`base_url=https://api.deepseek.com`）。备选：通义 `qwen-plus`、智谱 `glm-4-flash`。

**端口**：前端 `5173`，后端 `8000`，Vite proxy 把 `/api` 转到后端。

**依赖**（server，起步够用）：`fastapi`、`uvicorn[standard]`、`openai`、`pydantic`、`pandas`、`python-dotenv`、`httpx`。

---

## 4. 架构与目录结构

```
浏览器 (5173)
  └─ Vue3 + ECharts
        │  /api/*  (Vite proxy)
        ▼
     FastAPI (8000)
        ├─ /api/datasets   上传 CSV / 列表 / 预览
        ├─ /api/ask        提问 → 生成 SQL → 执行 → 结论
        ├─ sql_guard       只读校验（禁词 / 单语句 / LIMIT / 超时）
        ├─ SQLite app.db   只读连接
        └─ LLM API (DeepSeek)

MCP 客户端（Claude Desktop / Cursor）
  └─ stdio ──► server/mcp_server.py ──► 同一批工具函数
```

建议目录：

```
web/
├─ src/
│  ├─ App.vue
│  ├─ api.ts
│  ├─ types.ts
│  └─ components/
│     ├─ AskBox.vue
│     ├─ SqlBlock.vue
│     ├─ ResultTable.vue
│     └─ ResultChart.vue
├─ vite.config.ts
└─ package.json

server/
├─ app/
│  ├─ main.py          # FastAPI 入口
│  ├─ llm.py           # 模型调用封装
│  ├─ nl2sql.py        # 提示词、契约、重试
│  ├─ sql_guard.py     # SQL 安全校验
│  ├─ charts.py        # 图表规格校验
│  ├─ tools.py         # P5 工具函数
│  ├─ schemas.py       # pydantic 模型
│  └─ data/app.db
├─ scripts/seed.py     # 生成演示数据
├─ mcp_server.py       # P6 才加
├─ requirements.txt
└─ .venv/

docs/
├─ roadmap.md
├─ plan.md
├─ metrics.md          # P7 指标口径
└─ logs/               # P0.md、P1.md …
```

---

## 5. 数据与表结构

演示数据（`scripts/seed.py` 生成，写死随机种子保证可复现）：

| 表 | 行数 | 字段 |
| --- | --- | --- |
| `orders` | 200 | `order_id` TEXT PK、`order_date` DATE（2026 年内）、`customer_id` TEXT、`origin_city` TEXT、`dest_city` TEXT、`cargo` TEXT、`weight_kg` REAL、`is_carpool` INTEGER、`freight` REAL、`status` TEXT（completed / cancelled / pending） |
| `customers` | 20 | `customer_id` TEXT PK、`customer_name` TEXT、`region` TEXT（华东/华南/华北…）、`level` TEXT（A/B/C） |
| `cities` | 30 | `city` TEXT PK、`region` TEXT |

设计要点：

- `orders` 有 2026 全年数据 → 「上个月」「按季度」「环比」都有得问
- `orders.customer_id` 关联 `customers` → 「华东区 Top 5 客户」需要 JOIN
- 城市字段分 `origin_city` / `dest_city` → 可以问「发往杭州最多的货主」
- 用户上传的 CSV 同样导入成表（表名 = 文件名规范化），P1 起支持

**指标口径**（P7 的 RAG 素材，先写文档再实现）：

- 单量 = `COUNT(*)`
- 营收 = `SUM(freight)`
- 上月 = 自然月，按 `order_date` 落在上个月
- 拼车 = `is_carpool = 1`
- 有效订单 = `status = 'completed'`

---

## 6. 查询链路与契约

### 一次提问的完整链路

1. 用户提问 → 后端取「表结构摘要」：表名 + 字段 + 类型 + 每表 3 行样例值
2. 模型输出契约 JSON

```json
{
  "sql": "SELECT ...",
  "title": "上月各城市单量",
  "chart": { "type": "bar", "x": "city", "y": ["order_count"] },
  "summary": "待执行后生成"
}
```

3. `sql_guard` 校验 → 只读执行 → 拿到 rows
4. 把 rows 摘要发回模型 → 生成 1–2 句结论（流式）
5. 前端渲染：SQL 块 + 表格 + 图表 + 结论

### 安全规则（sql_guard，P4 落地）

- 只允许**单条** `SELECT` / `WITH` 开头
- 禁词（不区分大小写）：`insert` `update` `delete` `drop` `alter` `create` `attach` `detach` `pragma` `replace` `vacuum`
- 自动补 `LIMIT 200`（已有 LIMIT 且更小则保留）
- 执行超时 5 秒；只读连接（`?mode=ro`）
- 不通过 → 拒绝并说明原因；理由回给模型，最多重试 1 次

### 自愈

SQL 执行报错时，把 `原 SQL + 报错信息 + schema` 一起发回模型重写，**只重试 1 次**；再失败就老实告诉用户「我没查出来」。

### 图表规格

- `chart.type` ∈ `bar` / `line` / `pie` / `table` / `number`
- 模型只负责选型 + 指定 x/y 字段；**前端负责样式、配色、空值兜底**
- 选型不合规 → 降级为 `table`，不报错

---

## 7. 阶段计划

> 每步完成标准：**能演示的东西 + git tag（`p0`…）+ 一篇 `docs/logs/pX.md`**。缺一不算过。

### P0 — 空壳跑通（1 天）

**目标**：Vue 能问到 FastAPI，页面能出「假 SQL + 假表格」，链路先通。

- `npm create vite@latest web -- --template vue-ts`，装依赖
- `scripts/seed.py` 生成 200 条假订单 + 20 客户 + 城市表写入 `app.db`
- `POST /api/ask` 返回固定 JSON（假 sql + 假 rows）
- 前端：提问框 + 结果区（SQL 块 + 表格）
- `vite.config.ts` 配 proxy：`/api` → `http://127.0.0.1:8000`
- 验收：输入任意问题 → 显示一段假 SQL 和一张假表格
- 坑：端口占用；`app.db` 路径用绝对路径（相对 cwd 会飘）；proxy rewrite 写错
- 产出：tag `p0`

### P1 — 模型写 SQL，后端执行（2–3 天）

**目标**：模型看着 schema 写出能跑的 SQL，后端执行，前端渲染真结果。

- 申请 DeepSeek Key → 写入 `server/.env`（`LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL`）
- `llm.py` 调 `chat.completions`；prompt 给 DDL + 每表 3 行样例
- 模型输出 SQL 文本 → 剥掉 ```sql 包裹 → 执行 → 返回 rows
- 前端渲染真表格
- 验收：问「上个月哪个城市单量最高」拿到真结果；再换 2 个不同问题也能跑通
- 坑：模型猜错字段名；SQLite 日期函数是 `strftime` / `date()`；中文别名；`IS NULL` 用错
- 产出：tag `p1`

### P2 — 流式结论（1–2 天）

**目标**：拿完结果后，那 1–2 句结论逐字蹦出来。

- 后端 `StreamingResponse`，media_type `text/event-stream`
- 前端 `fetch` + `ReadableStream` 解析；加「停止」按钮（`AbortController`）
- 验收：结论逐字出现；点停止立刻断
- 坑：SSE 一行被拆到两个 chunk；Vite proxy 缓冲；忘记 flush
- 产出：tag `p2`

### P3 — 结构化输出（2–3 天）

**目标**：一次调用稳定返回合法的 `{sql, title, chart}`。

- `schemas.py` 定义 `AnswerPlan`（pydantic）
- 用 JSON 输出模式或提示词约定 + pydantic 校验 + 失败重试一次
- 前端接 `title`，图表先只占位
- 验收：连问 5 个问题，每次都能拿到合法 JSON；失败时有降级提示
- 坑：```json 包裹；`chart` 里字段名对不上真实结果列的别名
- 产出：tag `p3`

### P4 — 图表渲染 + SQL 安全自愈（3–5 天）

**目标**：结果自动出图；危险查询被拦；写错的 SQL 能自己改对。

- ECharts 渲染 bar / line / pie；类型不认识退表格
- `sql_guard.py`：单语句、SELECT/WITH、禁词、LIMIT、超时、只读连接
- 执行报错 → `原 SQL + 报错 + schema` 回传模型重写一次
- 验收：问 5 个不同类型的问题图表选型合理；问「把表删了」被拒绝且说清原因；故意问一道难的能看到重试
- 坑：别名含中文/空格要反引号；`WITH` 别误杀；ECharts 容器无高度不显示
- 产出：tag `p4`

### P5 — 手写 Agent 循环 + 多轮下钻（3–5 天）

**目标**：一句话触发多步；能接着追问。

- 工具化：`list_tables` / `describe_table` / `run_sql` / `make_chart`（function calling schema）
- 手写 while 循环：调模型 → 若 `tool_calls` → 执行 → 结果 append 回 `messages` → 再调 → 直到没有工具调用；`max_steps = 6`
- 会话历史：`session_id → messages`；支持「按月拆开」「只看拼车」「那杭州呢」
- 验收：「华东区 Top 5 客户」需要 JOIN 能答对；追问能接上上文
- 坑：`tool_call_id` 必须对应；工具结果太长要截断；历史不截断会爆 token
- 产出：tag `p5`

### P6 — MCP 暴露能力（1–2 天）

**目标**：Claude / Cursor 能直接调你的数据。

- `server/mcp_server.py` 用官方 Python SDK（FastMCP 写法），stdio 模式，暴露 `ask_data` / `run_sql` / `list_tables`
- Claude Desktop 的 `%APPDATA%\Claude\claude_desktop_config.json` 加 `mcpServers`，解释器指向 `.venv\Scripts\python.exe`
- 验收：客户端里问「上个月单量最高的城市」能返回本地数据
- 坑：解释器路径写错；日志走 stderr，别污染 stdio
- 产出：tag `p6`

### P7 — 指标口径 RAG + Eval（2–4 天）

**目标**：口径说清楚，准确率拿数字说话。

- `docs/metrics.md` 写全指标口径（见第 5 节）
- 检索：先关键词/BM25 或直接按问题挑口径段拼进 prompt，不急着上向量库
- eval：30 条问题（问题 + 标准答案/标准 SQL），脚本自动跑，输出准确率报告
- 验收：报告给出 `x/30`；加口径前后有对比
- 踩坑：标准答案要逐题人工核对，别偷懒
- 产出：tag `p7`

---

## 8. 工程规范

- **分支**：`main` 常绿；功能开短分支 `feat/p3-structured-output`，合完删
- **提交**：Conventional Commits，例 `feat(server): 支持 SQL 报错回传重试`
- **tag**：每阶段一个 `p0`…`p7`
- **日志**：每步一篇 `docs/logs/pX.md`，模板：

```
# P1 日志
日期：
做了什么：
卡在哪 / 怎么解决：
一句话理解：
下一步：
```

- **环境变量**：只写 `.env`；`.env.example` 入库只留变量名

---

## 9. 时间表

按每周 10–15 小时估算，约 4–6 周：

| 周 | 内容 | 里程碑 |
| --- | --- | --- |
| 第 1 周 | P0 · P1 · P2 | 模型写 SQL、真表格、流式结论 |
| 第 2 周 | P3 · P4 | 图表 + 安全守卫 + 自愈 |
| 第 3 周 | P5 · P6 | 多步下钻 + MCP 接通 |
| 第 4 周 | P7 · 复盘 | 30 题 eval 报告、README、演示录屏 |

投入不足 10 小时/周就把表拉长，别压验收。

---

## 10. 明确不做（第一版）

多用户与权限、拖拽建模/定时报表等 BI 功能、向量数据库起步、LangChain / LangGraph、Docker、线上部署、移动端、UI 精修。

---

## 11. 风险与应对

| 风险 | 应对 |
| --- | --- |
| 模型写错 SQL | 精简 schema + 每表 3 行样例 + 报错回传重试 + eval 量化 |
| SQL 注入 / 误删 | 只读连接 + 禁词 + 单语句 + LIMIT + 超时 |
| 图表样式难看 | 固定一套配色与布局，模型只管选型 |
| 范围膨胀 | 只做「提问 → 表 → 图」，不做仪表盘搭建 |
| 又滑回看教程 | 每步必须有 demo；只查官方文档 |
| 只在跟我说不做 | 每步提交 + tag 才算完成 |

---

## 12. 面试叙事

> 「我做了个本地跑的自然语言数据分析台：上传一张表，用大白话问数，它自己写 SQL、执行、出图、给结论。模型只负责写查询和解释，计算和绘图都在本地 SQLite 和页面上跑——数据不出本机。里面有只读 SQL 守卫、报错自动重写一次、多步工具调用循环，不依赖框架；最后把能力用 MCP 暴露出去，Claude 能直接调我的数据。我还做了 30 题的 eval，能报准确率。」

---

## 13. 协作约定

- 我给方向、拆任务、review 代码、答疑；**代码你写**（或你写主体，我补关键行）
- 卡住时：先贴报错 + 你的猜测，再问
- 每完成一步：我 review，再给下一步任务卡
- 不改已定选型，除非有具体理由

---

## 14. 变更记录

| 日期 | 版本 | 变更 |
| --- | --- | --- |
| 2026-12-31 | v1.0 | 初稿：发货单 Copilot |
| 2026-12-31 | v2.0 | 企划切换为自然语言数据分析台，发货单方向废弃 |
| 2026-12-31 | v2.1 | 项目名定为 AskData，统一替换文档中的旧名 |
