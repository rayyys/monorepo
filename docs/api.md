# AskData · 接口契约 v1

Base URL：`http://127.0.0.1:8000`（开发期前端通过 Vite proxy 把 `/api` 转发到后端）
所有响应 `Content-Type: application/json; charset=utf-8`，除 SSE 接口外。

## 1. `GET /api/health`

```json
{ "status": "ok", "llm": "mock", "db": "app.db", "version": "0.1.0" }
```

- `llm`：`"mock"` 表示未配置 API Key，走内置演示引擎；`"deepseek"`（或配置的模型名）表示接真实模型

## 2. `GET /api/datasets`

```json
{
  "datasets": [
    {
      "table": "orders",
      "label": "订单表",
      "rows": 200,
      "columns": ["order_id", "order_date", "customer_id", "origin_city", "dest_city", "cargo", "weight_kg", "is_carpool", "freight", "status"]
    },
    { "table": "customers", "label": "客户表", "rows": 20, "columns": ["customer_id", "customer_name", "region", "level"] },
    { "table": "cities", "label": "城市表", "rows": 30, "columns": ["city", "region"] }
  ]
}
```

## 3. `GET /api/samples`

```json
{
  "samples": [
    "上个月哪个城市单量最高？",
    "各城市平均运费对比",
    "按月份看营收趋势",
    "拼车订单占比多少？",
    "华东区 Top 5 客户是谁？",
    "发往杭州最多的货主是谁？"
  ]
}
```

## 4. `POST /api/ask`

请求体：

```json
{ "question": "上个月哪个城市单量最高？", "history": [{ "question": "…", "sql": "…" }] }
```

`history` 可选，默认 `[]`（只带最近 3 轮即可）。

成功响应（HTTP 200）：

```json
{
  "ok": true,
  "question": "上个月哪个城市单量最高？",
  "sql": "SELECT dest_city AS city, COUNT(*) AS order_count FROM orders WHERE order_date >= '2026-11-01' AND order_date < '2026-12-01' GROUP BY dest_city ORDER BY order_count DESC LIMIT 10",
  "title": "上月各城市单量排行",
  "chart": { "type": "bar", "x": "city", "y": ["order_count"] },
  "columns": ["city", "order_count"],
  "rows": [["杭州", 12], ["上海", 10]],
  "row_count": 2,
  "summary": "上个月单量最高的城市是杭州，共 12 单；其次是上海，10 单。",
  "source": "mock",
  "elapsed_ms": 182
}
```

失败响应（HTTP 200，`ok=false`）：

```json
{ "ok": false, "question": "…", "error": "人话解释", "sql": null, "title": "", "chart": null, "columns": [], "rows": [], "row_count": 0, "summary": "", "source": "mock", "elapsed_ms": 10 }
```

约定：

- `chart.type` ∈ `"bar" | "line" | "pie" | "table" | "number"`
- `chart.x`：分类轴字段（`number`/`table` 时为 `null`）
- `chart.y`：数值字段数组（1 个或多个）
- `rows` 里的值必须能直接进 ECharts（数字/字符串/`null`）
- `source`：`"mock"` 或配置的模型名

## 5. `POST /api/ask/stream`（SSE）

请求体同 `/api/ask`。响应头 `Content-Type: text/event-stream`，事件序列：

```
event: meta
data: {"ok":true,"question":"…","sql":"…","title":"…","chart":{…},"columns":[…],"rows":[…],"row_count":10,"source":"mock","elapsed_ms":120}

event: delta
data: {"text":"上个月"}

event: delta
data: {"text":"单量最高的是杭州"}

event: done
data: {"ok":true}
```

出错时发 `event: error`，`data: {"ok":false,"error":"人话解释"}`，随后流结束。

- 前端若 SSE 失败，回退调用 `POST /api/ask` 拿完整结果。

## 6. 数据集（三张表）

```sql
orders(order_id TEXT PK, order_date TEXT 'YYYY-MM-DD', customer_id TEXT, origin_city TEXT, dest_city TEXT,
       cargo TEXT, weight_kg REAL, is_carpool INTEGER, freight REAL, status TEXT)
customers(customer_id TEXT PK, customer_name TEXT, region TEXT, level TEXT)
cities(city TEXT PK, region TEXT)
```

seed：`orders` 200 行（2026-01-01 ~ 2026-12-30）、`customers` 20 行、`cities` 30 行，随机种子固定保证可复现。

## 7. 静态资源

构建产物 `web/dist` 存在时，FastAPI 在 `/api` 路由之后挂载静态站点（`/` 返回 `index.html`，其余路径回退到 `index.html`）。
