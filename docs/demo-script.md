# AskData · 5 分钟演示脚本

> 场景：面试 / 项目汇报现场演示。端口与接口以 [api.md](api.md) 为准（前端 `5173`、后端 `8000`、Base URL `http://127.0.0.1:8000`）。口播稿可直接照念，`[ ]` 是动作提示。

## 0. 准备（开演前 5 分钟）

```powershell
# 终端 1 · 后端 FastAPI :8000
cd D:\26dtf\wb\server
.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000
# 终端 2 · 前端 Vite :5173，/api 由 Vite proxy 转发到 8000
cd D:\26dtf\wb\web
npm run dev
```

- 命令以仓库实际入口为准（`server/app/main.py`、`web/package.json` 的 `dev` 脚本）；**不要改端口**，proxy 写死 8000。端口被占用先查：`netstat -ano | findstr :8000` → 结束对应 PID。
- 开演前检查四项：① `http://127.0.0.1:8000/api/health` 返回 `{"status":"ok","llm":"deepseek","db":"app.db",...}`；`llm` 为 `mock` 说明没读到 Key，走的是内置演示引擎；② `/api/datasets` 三张表 200 / 20 / 30 行；③ 浏览器 100% 缩放，结果区能完整出图；④ 六个问题提前各问一遍，避开冷启动。
- 离线形态：`.env` 不配 `LLM_API_KEY` 即走 `mock`（`docs/api.md` §1），SQL 与结果仍本地真跑——这本身就是兜底方案，不用临时改代码。

## 1. 节奏（共 5 分钟）

| 时间 | 内容 |
| --- | --- |
| 0:00–0:20 | 开场定位一句话 |
| 0:20–4:30 | 六条示例问题，每题约 40 秒（问 → 看 SQL → 看图表 → 一句结论） |
| 4:30–5:00 | 30 秒电梯演讲收口 |

时间被压缩时保 **Q1（基础）→ Q4（占比 / 选图）→ Q5（JOIN）**，其余口头带过。

## 2. 开场（20 秒）

> 「这是 AskData：上传一张表，用大白话提问，它自己写 SQL、在本地 SQLite 里算、出图、给结论。模型只做两件事——写查询、解释结果；数字不是它算的，数据也不出本机。[打开 http://127.0.0.1:5173] 我直接问六个问题。」

## 3. 六个问题（每题：问什么 / 预期看到什么）

**Q1 上个月哪个城市单量最高？**（`samples[0]`，今天 2026-12-31 → 上月 = 2026-11）
- 预期：SQL 含 `order_date >= '2026-11-01' AND order_date < '2026-12-01'`、`GROUP BY dest_city`、`ORDER BY order_count DESC LIMIT 10`；图表 `bar`（x=城市，y=单量）；结论点名第一名并带数值（示例数据：杭州 12 单，其次上海 10 单）。
- 口播：「SQL 可以展开看：按**目的城市**分组、只取 11 月这个自然月。数由 SQLite 算出来。」

**Q2 各城市平均运费对比**
- 预期：`ROUND(AVG(freight), 2) AS avg_freight`，`WHERE status = 'completed'`（默认只算有效单），`GROUP BY dest_city`；图表 `bar`；结论给出最高 / 最低城市及差距。
- 口播：「平均运费默认只算已完成订单，和营收同一口径；口径写在 `docs/metrics.md`，模型查口径，不靠猜。」

**Q3 按月份看营收趋势**
- 预期：`substr(order_date, 1, 7) AS month`、`SUM(freight) AS revenue`、`WHERE status = 'completed'`、`GROUP BY month ORDER BY month`；图表 `line`（x=月份 `'YYYY-MM'`，y=营收），2026-01 ~ 2026-12 共 12 个点；结论说峰值月和走势。
- 口播：「趋势题它自己换成折线图；月份取日期前 7 位，SQLite 没有 `DATE_FORMAT`。」

**Q4 拼车订单占比多少？**
- 预期：`SUM(CASE WHEN is_carpool = 1 THEN 1 ELSE 0 END)` ÷ `COUNT(*)`、`ROUND(100.0 * …, 1)`；图表 `pie`（拼车 / 非拼车）或 `number` 卡片；结论：拼车占比 xx.x%、共 N 单。分母是全部订单，不筛 status。
- 口播：「占比返回百分数、保留 1 位；这题看的是它选饼图而不是柱状图。」

**Q5 华东区 Top 5 客户是谁？**
- 预期：单表答不了，模型自己补 JOIN——`orders JOIN customers ON customer_id`、`WHERE c.region = '华东' AND o.status = 'completed'`、`GROUP BY c.customer_id, c.customer_name`、`ORDER BY revenue DESC LIMIT 5`；图表 `bar` 或 `table`（x=`customer_name`，y=`revenue`）；结论列出 Top 5 与第一名营收。
- 口播：「『华东区』按客户所属区域算，不是按城市；这里能看到它跨表查。」

**Q6 发往杭州最多的货主是谁？**
- 预期：`WHERE dest_city = '杭州'`（不是 `origin_city`），JOIN `customers` 取 `customer_name`，按单量降序（不筛 status）；图表 `bar` 或 `table`；结论点名货主 + 单量。
- 口播：「『发往杭州』用的是目的城市；问『从杭州发出』它会换 `origin_city`——两个字段、两种口径。」
- 加分追问（时间够再做，P5 能力）：接着输入「按月拆开，只看拼车」或「那上海呢？」——预期接得住上文，SQL 里出现 `is_carpool = 1` / `dest_city = '上海'`。

## 4. 30 秒电梯演讲词（收尾直接背）

> 「问数据最烦的不是没数据，是每问一次都得找人写 SQL、等半天。AskData 就干这一件事：把表导进来，用大白话问——『上个月哪个城市单量最高』——它自己写 SQL，在你本机的 SQLite 里算，然后给你一张图、一句结论。模型只干两件事：写查询、解释结果；数不是它算的，数据也不上传。里面有三个是我自己写的：只读 SQL 守卫，删表改表直接拦；SQL 写错会把报错回传给模型改一次；还有一个不依赖 LangChain 的手写 Agent 循环，能多步查、能追问。最后我做了 30 道题的评测，准确率 x/30（按实际报告填），不是『感觉挺准』。」

## 5. 面试怎么讲：3 个技术亮点 + 2 个追问

### 亮点 1 · 只读 SQL 守卫（`sql_guard`）
- 一句话：模型生成的 SQL 一律当**不可信输入**，过五道关才准执行。
- 细节：只读连接 `?mode=ro`；单语句且只允许 `SELECT` / `WITH` 开头；禁词 `insert update delete drop alter create attach detach pragma replace vacuum`（不区分大小写）；自动补 `LIMIT 200`（已有更小则保留）；执行超时 5 秒。不通过就拒绝，并把理由回给模型、最多重试 1 次。
- 现场可演：问「把表删了」→ 被拦 + 人话理由 + 页面不崩。

### 亮点 2 · 报错回传重试（自愈）
- 一句话：SQL 执行报错不是终点，而是把「原 SQL + SQLite 报错 + schema」再喂给模型改一次。
- 细节：**只重试 1 次**（防死循环、控成本）；第二次仍失败就返回 `ok:false` + 人话解释；`sql_guard` 拦截理由走同一条重试通道。
- 现场可演：故意问一道容易写错的（如中文别名、跨表聚合）→ 能看到两次 SQL，第二次成功。

### 亮点 3 · 手写 Agent 循环
- 一句话：不靠 LangChain，`while` 循环驱动模型调工具，直到它不再要工具。
- 细节：工具 `list_tables` / `describe_table` / `run_sql` / `make_chart`（function calling schema）；每轮把 `tool_calls` 逐个执行、结果按 `tool_call_id` 对应 append 回 `messages`；`max_steps = 6`；工具结果截断防 token 爆；多轮追问靠 `session_id → messages`，只带最近 3 轮。
- 现场可演：Q5 的 JOIN、Q6 后的追问。

### 追问 1：「为什么不用 LangChain / 向量库？」
- 骨架：链路只有「写 SQL → 执行 → 解释 / 选图」三步，我要每一步可见、可断点、可测；手写循环几十行，出问题时看一眼 `messages` 就知道卡在哪，框架反而多一层抽象。口径检索先用关键词 / BM25 把 `docs/metrics.md` 的条目挑出来拼进 prompt，几十条口径用不上向量库——等 eval 证明检索是瓶颈再上，而不是先上。
- 收一句：不是排斥框架，是这个规模下自己写一遍收益更高。

### 追问 2：「模型写错 SQL / 算错数怎么办？准确率多少？」
- 骨架（四层）：① 入口——schema 精简 + 每表 3 行样例值 + 口径文档注入；② 过程——只读守卫 + 报错回传重试 1 次；③ 兜底——重试仍失败就 `ok:false` + 人话原因，绝不编数；④ 度量——30 题 eval（问题 + 标准 SQL / 标准答案），脚本自动跑，报 `x/30`，并给「加口径前 / 后」对比。
- 收一句：数字是 SQLite 算的，模型不碰计算；它犯错是可观测、可回退的。
- 备用追问「SSE 断了怎么办」：后端发 `event: error` 收尾，前端 SSE 失败回退调 `POST /api/ask` 拿完整结果。

## 6. 翻车了怎么办（3 条兜底）

1. **模型超时 / 限流 / 没网 / 一直转圈**：切 mock（清空 `server/.env` 的 `LLM_API_KEY` 重启后端，`/api/health` 的 `llm` 变 `mock`）。说法：「网络不稳，我切到内置离线演示引擎——SQL 和结果还是本地 SQLite 真跑的，只是『写 SQL』这一步换成了预置规则。」[展开 SQL 块，证明结果可复核] 提前在演练时走一遍这条切换路径，别第一次就在台上试。
2. **数字或口径被质疑（「为什么不算取消单」「这是哪个月的」）**：打开 SQL 块 + `docs/metrics.md` 对照。说法：「这里用的是文档里的默认口径——上月 = 上一个自然月、营收只算 `status='completed'`、城市按目的城市。要按全部订单，我把这个条件去掉重跑。」[现场重问一句验证]
3. **明显答错 / 返回 `ok:false`**：不现场 debug。说法：「这条没查出来，按设计重试一次还失败就直接告诉我原因，不会编一个数。我换一道确定能过的——『按月份看营收趋势』。」[换 Q3 继续] 结束后补一句：「刚才那条我记下了，回头确认是 SQL 还是口径的问题。」

> 总原则：不现场改代码、不反复重问同一句、不向面试官念报错堆栈；保节奏优先，问题记下来会后复现。
