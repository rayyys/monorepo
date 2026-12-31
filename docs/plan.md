# 发货单 Copilot · 项目计划书

v1.0 · 2026-12-31
仓库 `rayyys/monorepo` · 本地 `D:\26dtf\wb` · 分支 `main`

---

## 目录（大纲）

1. 项目定位
2. 最终演示清单
3. 技术选型
4. 架构与目录结构
5. 数据模型
6. 工具设计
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

**一句话**：把客户发来的一段乱消息，变成一张结构化的发货单草稿；让系统听得懂人话，也能被 AI 客户端直接调用。

按优先级的三条目标：

1. 学会把 LLM 接进一个**真实的前后端系统**，而不是聊天玩具
2. 打通 **Vue3/TS 前端 + Python 后端** 的双端手感
3. 攒一个**能讲、能演示、有 commit 历史**的作品

不追求：界面好看、高并发、上线运营、多用户。

---

## 2. 最终演示清单

做完后，下面五件事都要能现场演示：

| # | 演示 | 对应阶段 |
| --- | --- | --- |
| 1 | 粘贴一段聊天 → 生成发货单草稿卡片，缺失字段标红 | P3 |
| 2 | 输入「明天到杭州的拼车单有哪些」→ 模型查表回答，带单号 | P4 |
| 3 | 输入「把 SH-… 改成 300 公斤」→ 调工具改数据并回报校验结果 | P5 |
| 4 | 在 Claude 客户端里问「帮我查上海仓今天的发货单」→ 走 MCP 打到本地 | P6 |
| 5 | 问业务规则能引用原文回答（可选） | P7 |

---

## 3. 技术选型

| 层 | 选型 | 理由 / 备注 |
| --- | --- | --- |
| 前端 | Vue 3 + Vite + TypeScript | TS 必须用：P3 的类型定义是它的主场 |
| 后端 | Python 3.13 + FastAPI + uvicorn | 环境已装（`python --version` 3.13.14） |
| 模型调用 | `openai` SDK，DeepSeek 的 base_url | DeepSeek 完全兼容 OpenAI 接口格式 |
| 结构化校验 | pydantic v2 | FastAPI 自带，顺带用于工具参数校验 |
| 存储 | `server/data/orders.json` | 假数据起步；P4 后可选换 SQLite |
| UI 库 | 先不引入，原生 + 少量 CSS | 上 Element Plus 留到需要复杂表格时 |
| 测试 | pytest（只测工具函数和 schema） | P4 之后再加 |
| 部署 | 只做本地 | 不做 |

**模型**：DeepSeek（`model=deepseek-chat`，`base_url=https://api.deepseek.com`），便宜且够用。备选：通义 `qwen-plus`、智谱 `glm-4-flash`。

**端口约定**：前端 `5173`，后端 `8000`，Vite 配 proxy 把 `/api` 转到后端。

---

## 4. 架构与目录结构

```
浏览器
  └─ Vue3 (5173)
        │  /api/*  (Vite proxy)
        ▼
     FastAPI (8000)
        ├─► LLM API (DeepSeek)
        ├─► 工具函数（search_orders / validate / calc …）
        └─► orders.json

MCP 客户端（Claude Desktop / Cursor）
  └─ stdio/socket ──► server/mcp_server.py ──► 同一批工具函数
```

建议目录（P0 建起来，后面往里长）：

```
web/
├─ src/
│  ├─ App.vue
│  ├─ api.ts
│  └─ types.ts
├─ vite.config.ts
└─ package.json

server/
├─ app/
│  ├─ main.py          # FastAPI 入口
│  ├─ llm.py           # 模型调用封装
│  ├─ tools.py         # 工具函数
│  ├─ schemas.py       # pydantic 模型
│  └─ data/orders.json # 假数据
├─ mcp_server.py       # P6 才加
├─ requirements.txt
└─ .venv/

docs/
├─ roadmap.md
├─ plan.md
└─ logs/               # P0.md、P1.md … 每步一篇
```

---

## 5. 数据模型

### 发货单 `order`

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | string | 是 | 单号，`SH-YYYYMMDD-序号`，系统生成 |
| customer | string | 是 | 客户名称 |
| contact_phone | string | 否 | 联系电话 |
| origin | string | 是 | 发货城市，如「上海」 |
| destination | string | 是 | 收货城市，如「杭州」 |
| address | string | 是 | 详细收货地址 |
| cargo | string | 是 | 货物名称 |
| weight_kg | number | 是 | 重量（kg） |
| volume_m3 | number | 否 | 体积（m³） |
| pieces | integer | 否 | 件数 |
| pickup_date | string | 是 | 提货日期 `YYYY-MM-DD` |
| is_carpool | boolean | 否 | 是否拼车，默认 `false` |
| status | string | 是 | `draft` / `confirmed` / `dispatched` / `done` |
| remark | string | 否 | 备注 |
| created_at | string | 是 | ISO 时间 |

`orders.json` 初始放 15–20 条假数据，覆盖不同城市、日期、状态，方便 P4 查询。

### 业务规则（先写死在 `validate_shipment`，P7 再做成 RAG 文档）

- 重量 > 500 kg：超重，需专车，不可拼车
- 单票 > 30 kg 且 `is_carpool=true`：需要打托，否则不可拼车
- 提货日期早于今天：日期无效
- 货物名含禁运词（电池、液体、粉末等）：拒绝
- 必填字段缺失：列出缺失项

---

## 6. 工具设计

| 工具 | 用途 | 入参 | 返回 | 何时用 |
| --- | --- | --- | --- | --- |
| `search_orders` | 按条件查单 | `city?` `date?` `status?` `customer?` `min_weight?` | 摘要数组（≤10 条）+ 总数 | 用户问「有哪些 / 有多少」 |
| `get_order` | 查单条详情 | `id` | 完整字段 | 用户给了单号 |
| `validate_shipment` | 规则校验 | 草稿字段 | `{ ok, issues[] }` | 生成草稿后、改单后 |
| `calc_charge` | 估算运费 | `origin` `destination` `weight_kg` `volume_m3` `is_carpool` | `{ amount, breakdown }` | 用户问「多少钱」 |
| `create_draft_order` | 新建草稿（P5 加，需用户确认） | 草稿字段 | `{ id }` | 用户明确说「帮我建单」 |

原则：

- 每个工具**只做一件事**，参数写清类型和必填项
- 工具的 docstring/description 会直接给模型看，要写成「什么时候用」而不是「这是什么」
- 写操作（建单、改单）必须先经过用户确认，P5 才开放

---

## 7. 阶段计划

> 每步完成标准：**能演示的东西 + git tag + 一篇 `docs/logs/pX.md`**。缺一不算过。

### P0 — 空壳跑通（1 天）

**目标**：Vue 能调用 FastAPI，链路先通，不管多丑。

- `npm create vite@latest web -- --template vue-ts`，装依赖，起 5173
- `server/app/main.py` 写 `POST /api/chat`，返回固定文案（假回复）
- `vite.config.ts` 配 proxy：`/api` → `http://127.0.0.1:8000`
- 页面：一个 textarea + 按钮 + 结果区
- 验收：输入任意文字点发送，页面显示「收到：xxx（P0 假回复）」
- 常见坑：端口占用；uvicorn 启动目录不对；proxy 的 rewrite 写错
- 产出：tag `p0`

### P1 — 接上真模型（2 天）

**目标**：真模型回答出现在页面上。

- 申请 DeepSeek Key → 写入 `server/.env`（`LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL`）
- `llm.py`：用 `openai` SDK 调 `chat.completions`
- system prompt 定角色：「你是发货单助手，回答简洁」
- 错误处理：key 错、限流、超时 → 返回可读的中文提示
- 验收：真回答；把 key 改错能看到友好报错而不是白屏
- 常见坑：`.env` 被提交（`.gitignore` 已挡）；`base_url` 多/少斜杠；模型名写错
- 产出：tag `p1`

### P2 — 流式输出（1–2 天）

**目标**：字一个个蹦出来，且能中途停止。

- 后端 `StreamingResponse`，media_type `text/event-stream`
- 前端 `fetch` + `ReadableStream` 手写解析（顺便练）
- 加「停止生成」按钮（`AbortController`）
- 验收：逐字输出；点停止立刻断
- 常见坑：SSE 一行被拆到两个 chunk；Vite proxy 缓冲；忘记 flush
- 产出：tag `p2`

### P3 — 结构化输出（2–3 天）

**目标**：一段乱消息 → 一张发货单草稿 JSON + 缺失字段清单。

- `schemas.py` 定义 `ShipmentDraft`（pydantic）
- 用 JSON 输出模式（`response_format`）或提示词约定 + pydantic 校验 + 失败重试一次
- 日期换算：「明天」按当前日期转成 `YYYY-MM-DD`
- 前端把 JSON 渲染成「草稿卡片 / 表单」，缺的字段标红
- 验收：粘贴一段真人口吻的聊天，得到草稿 + 明确的缺失项
- 常见坑：模型吐 ```json 包裹；字段幻觉（编造地址）；数值字段回了字符串
- 产出：tag `p3`

### P4 — 工具调用（3–5 天）★ 分水岭

**目标**：模型自己决定查表，答案来自真实数据。

- `tools.py` 实现 `search_orders` / `get_order` / `validate_shipment` / `calc_charge`
- 写工具 JSON Schema（名字、描述、参数），随请求发给模型
- 后端循环：调模型 → 若有 `tool_calls` → 执行 → 结果 append 回 `messages` → 再调 → 直到没有 `tool_calls`
- `max_steps = 5` 防死循环；记录每次工具调用
- 前端显示「正在调用 查单…」等过程
- 验收：问「明天到杭州的拼车单有哪些」→ 模型查表回答，带单号；把 `max_steps` 改成 1 能看到"没查就答"的差别
- 常见坑：`tool_call_id` 没对上；助手消息里带 `tool_calls` 却没把对应结果塞回去；模型给中文参数
- 产出：tag `p4`

### P5 — 手写 Agent 循环 + 多轮（3–5 天）

**目标**：一句话能触发多步；能接着追问。

- 会话历史：`session_id → messages`（先内存 dict / 本地 json）
- 串联场景：「查明天到杭州的拼车单，算总重，看能不能拼」→ 2–3 次工具调用
- 加 `create_draft_order`，但执行前必须让用户点确认
- 上下文管理：太长就截断/摘要；单条工具结果太大也截断
- 验收：一句话触发 ≥2 次工具调用且结果正确；追问「那上海的呢」能接上
- 常见坑：历史没带上导致失忆；工具结果塞太满涨 token；死循环
- 产出：tag `p5`

### P6 — MCP 暴露能力（1–2 天）

**目标**：Claude / Cursor 能直接调你的系统。

- 用官方 Python SDK（`mcp`，FastMCP 写法）写 `server/mcp_server.py`，stdio 模式
- 暴露 3 个工具：`search_orders`、`get_order`、`validate_shipment`，复用 `tools.py`
- 在 Claude Desktop 的 `%APPDATA%\Claude\claude_desktop_config.json` 里加 `mcpServers` 配置，指向 `.venv` 里的 python
- 验收：在客户端里问「查一下明天的拼车单」能返回本地数据
- 常见坑：解释器路径写错（要用 `.venv\Scripts\python.exe`）；日志必须走 stderr，否则污染 stdio 协议
- 产出：tag `p6`

### P7 — RAG + Eval（可选，2–4 天）

**目标**：能引用规则原文回答，且能证明它答得对。

- `docs/rules.md` 写成体系化业务规则（体积、拼车、禁运、计费）
- 切块 300–500 字带标题；检索先用 BM25/关键词或向量，不急着上向量库
- eval：20 条问答测试集，逐条判断是否答对 + 是否引对条款
- 验收：问「多少公斤以上不能拼车」→ 答对并引用原文；eval 通过率可报数
- 常见坑：检索质量比模型重要；别为了「用向量库」而用向量库
- 产出：tag `p7`

---

## 8. 工程规范

- **分支**：`main` 常绿；功能开短分支 `feat/p3-structured-output`，合并后删
- **提交**：Conventional Commits，例 `feat(server): 支持工具调用循环`
- **tag**：每个阶段一个 `p0`…`p7`
- **日志**：每步一篇 `docs/logs/pX.md`，模板：

```
# P0 日志
日期：
做了什么：
卡在哪 / 怎么解决：
一句话理解：
下一步：
```

- **环境变量**：只写 `.env`，`.env.example` 入库、只留变量名

---

## 9. 时间表

按每周 10–15 小时估算，约 4–6 周：

| 周 | 内容 | 里程碑 |
| --- | --- | --- |
| 第 1 周 | P0 · P1 · P2 | 真模型能流式说话 |
| 第 2 周 | P3 · P4 | 分水岭：模型能查表答题 |
| 第 3 周 | P5 · P6 | 多步 Agent + MCP 接通 |
| 第 4 周 | P7 · 打磨 · 复盘 | 写 README、演示录屏、复盘文章 |

每周投入不足 10 小时，就把表拉长，别压缩验收。

---

## 10. 明确不做（第一版）

Docker、独立数据库服务（先用 JSON/SQLite）、登录鉴权、多用户、LangChain / LangGraph、向量数据库、UI 精修、线上部署。

---

## 11. 风险与应对

| 风险 | 应对 |
| --- | --- |
| 范围膨胀，UI 越做越花 | P0 只用原生样式；UI 精修放最后 |
| 卡在跨域 / SSE | 先用 Vite proxy；打开 Network 面板看原始响应 |
| Key 泄露 | 只放 `.env`，不入库；出错提示不打印 key |
| 模型输出不稳定 | pydantic 校验 + 一次重试 + 降级提示 |
| 又回到「看教程」 | 每步必须有 demo；只查官方文档和 API 参考 |
| 只在跟我说不做 | 每步提交 + tag 才算完成 |

---

## 12. 面试叙事

到时可以这么讲（也是项目的最短总结）：

> 「我做了个给发货单系统用的 AI 助手。最开始只是一个 Vue + FastAPI 的壳，后来接上大模型做流式；然后让它把一段客户聊天解析成发货单草稿；再往后是工具调用——模型自己决定去查订单表、跑规则校验，我在后端写了一个带步数上限的循环，不依赖框架；最后把能力用 MCP 暴露出去，Claude 能直接调我的系统。」

---

## 13. 协作约定

- 我给方向、拆任务、review 代码、答疑；**代码你写**（或你写主体，我补关键行）
- 卡住时：先贴报错 + 你的猜测，再问
- 每完成一步：我帮你 review，再给下一步的任务卡
- 不改已定的选型，除非有具体理由

---

## 14. 变更记录

| 日期 | 版本 | 变更 |
| --- | --- | --- |
| 2026-12-31 | v1.0 | 初稿 |
