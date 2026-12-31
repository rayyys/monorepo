# AskData · 指标口径字典

> **定位**：P7 做口径检索（RAG）与提示词注入的唯一口径来源。流程：按问题检索命中条目 → 拼进 prompt → 模型再写 SQL。本文没覆盖的，按 §0 默认规则走，不要自行发明口径。
> **适用表**：`orders(order_id, order_date, customer_id, origin_city, dest_city, cargo, weight_kg, is_carpool, freight, status)` · `customers(customer_id, customer_name, region, level)` · `cities(city, region)`（200 / 20 / 30 行，`order_date` 覆盖 2026-01-01 ~ 2026-12-30）
> **字段事实**：`order_date` 是 TEXT `'YYYY-MM-DD'`，可直接字符串比较；`is_carpool` 是 INTEGER（`1`=拼车、`0`=不拼车）；`status` 是英文枚举 `completed / cancelled / pending`；`freight` 单位元。
> **日期基准**：统一 `'now','localtime'`（SQLite 裸 `'now'` 是 UTC）。系统日期 2026-12-31 → 本月 2026-12、上月 2026-11、今年 2026，与 seed 年份一致。

## 0. 口径默认规则（总表）

| # | 歧义点 | 默认口径 | 用户明确说了才改 |
| --- | --- | --- | --- |
| 1 | 城市维度 | 单量 / 营收 / 拼车占比一律按**目的城市** `dest_city` | 「从哪发出 / 发货地 / 出发城市」→ `origin_city`（见 §1.9） |
| 2 | 时间范围 | 没说时间 → **全部数据**，不加日期条件 | 「上月 / 本月 / 今年 / 按月份 / 趋势」→ 见 §1.6 |
| 3 | 状态：单量类 | 单量、拼车单、拼车占比算**全部订单**，不筛 `status` | 「有效 / 已完成 / 成交」→ 才加 `status = 'completed'` |
| 4 | 状态：金额类 | 营收、平均运费 **只算** `status = 'completed'` | 「全部订单 / 含取消单」→ 去掉状态条件，并在标题或结论写明 |
| 5 | 排行 Top N | 未指定 N → `LIMIT 10`；客户排行按**营收**降序，城市排行按**单量**降序 | 点名指标（「单量最多的客户」）按点名指标；点名个数按个数 |
| 6 | 区域归属 | 「某区的客户 / 货主 / Top 客户」→ `customers.region`；只说「某区单量」也默认按客户区域，并在结论注明 | 「发往某区 / 某区的城市」→ `cities.region`（按 `dest_city`） |
| 7 | 占比 | 返回**百分数**（0–100），列名 `*_rate`，保留 1 位：`ROUND(100.0 * 分子 / 分母, 1)` | 要小数就去掉 `100.0`；`100.0` 不能写成 `100`（整数除法得 0） |
| 8 | 时间词 | 「上月 / 本月」= **自然月**（1 号到月末），不是「最近 30 天」 | 「最近 30 天」→ `date('now','localtime','-30 day')` |
| 9 | 金额展示 | `ROUND(SUM(freight), 2)`，单位元，列名 `revenue` | 问「万元」→ `/ 10000.0`，列名 `revenue_wan` |
| 10 | 城市名 | 用 `cities.city` 里的中文原名（如 `杭州`），不带「市」、不写拼音 | — |
| 11 | 空值 | 判空写 `IS NULL` / `IS NOT NULL`；聚合无行时 SQLite 返回 `NULL`，展示层兜底为 `—` | — |
| 12 | 「量」字 | 「量」= 单量 `COUNT(*)`；只有说「重量 / 吨数 / 货重」才用 `SUM(weight_kg)` | — |

## 1. 指标明细

### 1.1 单量 · `order_count`
- 定义：订单条数 `COUNT(*)`，**默认按目的城市** `dest_city` 分组；列别名固定 `city` / `order_count`（与 api.md 示例一致）。
- SQL：`SELECT dest_city AS city, COUNT(*) AS order_count FROM orders GROUP BY dest_city ORDER BY order_count DESC LIMIT 10;`
- 歧义：① 按发货城市 → 把 `dest_city` 换成 `origin_city`，别名仍叫 `city`；② 不筛 `status`（有效订单见 §1.5）；③「哪个城市最高」用 `LIMIT 1` 或 `10` 均可，结论取第一行；④ 不加 `GROUP BY` 时的总单量 → `SELECT COUNT(*) AS order_count FROM orders;`

### 1.2 营收 · `revenue`
- 定义：运费合计 `SUM(freight)`，**只算 `status = 'completed'`**；列名 `revenue`，`ROUND(..., 2)`。
- SQL：`SELECT ROUND(SUM(freight), 2) AS revenue FROM orders WHERE status = 'completed';`
- 歧义：①「收入 / 销售额 / 运费总额 / 金额」一律映射到营收，不要另造指标；② 库里没有成本字段，**算不了利润 / 毛利**，被问到要直说；③「运费最高的一单」是 `ORDER BY freight DESC LIMIT 1`，不是 `SUM`；④ 分组时 `GROUP BY` 的列就是 `chart.x`，金额列就是 `chart.y`。

### 1.3 平均运费 · `avg_freight`
- 定义：`ROUND(AVG(freight), 2)`，**默认只算 completed**（与营收同口径，避免取消单、待处理单拉低均值）；列名 `avg_freight`。
- SQL：`SELECT dest_city AS city, ROUND(AVG(freight), 2) AS avg_freight FROM orders WHERE status = 'completed' GROUP BY dest_city ORDER BY avg_freight DESC;`
- 歧义：① `AVG` 自动忽略 `NULL`，不必手写 `WHERE freight IS NOT NULL`；②「平均」= 按单算术平均，不是按重量加权；③「单公斤运费 / 每公斤多少钱」= `ROUND(SUM(freight) / SUM(weight_kg), 2)`（总量相除，不是 `AVG(freight / weight_kg)`）；④ 只有用户说「全部订单的平均运费」才去掉 status；结论里带一句「已只算已完成订单」。

### 1.4 拼车单 / 拼车占比 · `carpool_orders` / `carpool_rate`
- 定义：拼车单 = `is_carpool = 1` 的订单数；拼车占比 = 拼车单 ÷ 全部订单 × 100（百分数，1 位小数）。
```sql
SELECT SUM(CASE WHEN is_carpool = 1 THEN 1 ELSE 0 END) AS carpool_orders,
       COUNT(*) AS order_count,
       ROUND(100.0 * SUM(CASE WHEN is_carpool = 1 THEN 1 ELSE 0 END) / COUNT(*), 1) AS carpool_rate
FROM orders;
-- 饼图版：拼车 / 非拼车各一行
SELECT CASE WHEN is_carpool = 1 THEN '拼车' ELSE '非拼车' END AS carpool_type, COUNT(*) AS order_count FROM orders GROUP BY carpool_type;
```
- 歧义：① 默认分母是**全部订单**（不筛 status），分子分母的 `WHERE` 必须同条件（限定「杭州」两边都限定）；② 图表：只问占比 → `pie`（用饼图版 SQL）或 `number`；按城市看占比 → `bar`，`y` 用 `carpool_rate`；③ `is_carpool` 是 0/1 整数，不要和 `'是'/'否'` 比较。

### 1.5 有效订单 · `valid_orders`
- 定义：`status = 'completed'` 的订单；有效单量 `COUNT(*)`、有效营收 `SUM(freight)`、有效订单占比 = 有效单量 ÷ 全部单量 × 100。
- SQL：`SELECT COUNT(*) AS valid_orders FROM orders WHERE status = 'completed';`；有效订单占比：`SELECT ROUND(100.0 * SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) / COUNT(*), 1) AS valid_rate FROM orders;`
- 歧义：① 状态是英文枚举，**不要**拿中文「已完成」去比较；②「取消单 / 取消率」把上面占比式里的 `'completed'` 换成 `'cancelled'`，其余照抄；③ `pending` 是待处理，既不算有效也不算取消；④「有效」只加状态条件，不改时间、城市口径。

### 1.6 上月 / 本月 / 今年（按 `order_date` 动态写法）
```sql
-- 上月 = 上一个自然月：先回到月初、再减 1 个月。今天 2026-12-31 → 2026-11-01 ~ 2026-12-01
order_date >= date('now','localtime','start of month','-1 month')
AND order_date <  date('now','localtime','start of month')
-- 本月
order_date >= date('now','localtime','start of month')
AND order_date <  date('now','localtime','start of month','+1 month')
-- 今年
strftime('%Y', order_date) = strftime('%Y', 'now','localtime')
-- 按月趋势（x = month，'YYYY-MM' 字符串，配 line 图）
SELECT substr(order_date, 1, 7) AS month, ROUND(SUM(freight), 2) AS revenue
FROM orders WHERE status = 'completed' GROUP BY month ORDER BY month;
-- 用户点名月份 / 年份才写死：substr(order_date, 1, 7) = '2026-11'（11 月）；substr(order_date, 1, 4) = '2026'
```
- 歧义：①「上月」= 上一个自然月，不是「最近 30 天」；② **不要写 `date('now','localtime','-1 month')` 或 `strftime('%Y-%m','now','localtime','-1 month')`**：今天 12-31 减 1 个月得 `2026-11-31`，SQLite 归一化成 `2026-12-01`，上月会错成本月；必须 `'start of month'` 在前、`'-1 month'` 在后；③ SQLite 没有 `DATE_FORMAT` / `MONTH()`，按月用 `substr(order_date,1,7)` 或 `strftime('%Y-%m', order_date)`；④ 用户没说年份就别写死，动态算出来为空就如实说「该时间段没有数据」。

### 1.7 区域（7 大区）
- 取值：`华东、华南、华北、华中、西南、西北、东北`（以 `SELECT DISTINCT region FROM cities` 为准，`customers.region` 用同一套词表）。
- 两个来源别混：**客户区域**取 `customers.region`（`orders.customer_id = customers.customer_id`）；**城市区域**取 `cities.region`（按目的城市 `orders.dest_city = cities.city`，按发货城市则 `origin_city = cities.city`）。
```sql
-- 客户区域（「华东区客户贡献了多少营收」）
SELECT c.region, ROUND(SUM(o.freight), 2) AS revenue, COUNT(*) AS order_count
FROM orders o JOIN customers c ON c.customer_id = o.customer_id
WHERE o.status = 'completed' GROUP BY c.region ORDER BY revenue DESC;
-- 城市区域（「发往华东的单量」）
SELECT ci.region, COUNT(*) AS order_count
FROM orders o JOIN cities ci ON ci.city = o.dest_city
GROUP BY ci.region ORDER BY order_count DESC;
```
- 歧义：① 只说「华东区」→ 默认按客户区域 `customers.region`，结论注明「按客户所属区域」；②「发往华东 / 华东的城市」→ `cities.region` + `dest_city`；③ 不要用 `LIKE '%华东%'` 去猜；④ JOIN 后总单量比全表少，说明有城市名不在 `cities` 里，改 `LEFT JOIN` 并在结论里说明。

### 1.8 Top N 客户（按营收降序）
- 定义：按客户汇总 `SUM(freight)` 降序取前 N，`customer_name` 从 `customers` 取，**只算 completed**；未指定 N → 10。
```sql
SELECT c.customer_name, ROUND(SUM(o.freight), 2) AS revenue, COUNT(*) AS order_count
FROM orders o JOIN customers c ON c.customer_id = o.customer_id
WHERE o.status = 'completed'          -- 「华东区」再加 AND c.region = '华东'
GROUP BY c.customer_id, c.customer_name
ORDER BY revenue DESC, c.customer_id
LIMIT 5;
```
- 歧义：① `GROUP BY` 必须带 `c.customer_id`（防同名客户被合并），`ORDER BY` 带 `customer_id` 保证并列时顺序稳定；② 点名「单量最多 / 发单最多的客户」→ 按 `COUNT(*) AS order_count` 降序，且不筛 status；③「发往杭州最多的货主」→ 把 `WHERE` 换成 `o.dest_city = '杭州'`、按单量降序（不筛 status）；④ 图表：`bar`（x=`customer_name`，y=`revenue`），N ≤ 5 也可用 `table`。

### 1.9 目的城市 vs 发货城市
| 用户说法 | 用哪个字段 | 约定 |
| --- | --- | --- |
| 哪个城市单量最高 / 各城市 / 城市排行 / 发往 X / 目的地 | `dest_city` | **默认**，别名 `city` |
| 从 X 发出 / 发货地 / 出发城市 / 来源城市 / 发货城市 | `origin_city` | 只换字段，其余口径不变，别名仍 `city` |
| 线路 / 从哪到哪 | `origin_city \|\| '→' \|\| dest_city AS route` | 示例：`SELECT origin_city \|\| '→' \|\| dest_city AS route, COUNT(*) AS order_count FROM orders GROUP BY route ORDER BY order_count DESC LIMIT 10;` |
| 「出发和到达都算」 | 不能把两列相加 | 会重复计数；分开统计两次，并在结论里说明 |

## 2. 高频衍生指标（问到了才用，其余口径同 §0）

| 指标 | 表达式 | 状态过滤 |
| --- | --- | --- |
| 货运量 / 总重量 | `ROUND(SUM(weight_kg), 1) AS total_weight_kg`（kg；要吨：`ROUND(SUM(weight_kg) / 1000.0, 2) AS total_weight_t`） | completed |
| 单公斤运费 | `ROUND(SUM(freight) / SUM(weight_kg), 2) AS freight_per_kg` | completed |
| 按客户等级汇总 | JOIN `customers`，`GROUP BY customers.level`（取值 A / B / C） | 金额类 completed |

## 3. 维护约定
- 改口径先改本文，再改 prompt 与 eval 标准答案（`plan.md` 第 5 节只做摘要）；P7 eval 的 30 条标准 SQL 要能逐条标出对应编号（如「§1.6 + §1.1」），标不出来说明口径缺条，先补本文再写题。
