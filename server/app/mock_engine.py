"""本地演示规则引擎（未配置 LLM_API_KEY 时使用）。

用正则 / 关键词把中文问题映射成一条只读 SQL，并给出标题、图表规格和中文结论模板，
保证没有 API Key 也能把「提问 → SQL → 表格 → 图表 → 结论」整条链路完整演示。

覆盖的意图（docs/api.md 的 6 条示例问题全部在内）：
1. 城市单量排行（上个月/上月/本月/今年 + 单量/订单数 + 城市）
2. 各城市平均运费对比
3. 按月营收趋势
4. 拼车订单占比
5. 区域 Top N 客户（按营收）
6. 发往某城市最多的货主
7. 总订单数
8. 总营收
9. 兜底：总体概览（本地演示模式提示）
另外：带「删 / 清空 / drop / update …」等写操作意图的问题直接拒绝（只读）。
"""
from __future__ import annotations

import re
from datetime import date

from . import sql_guard

SAMPLE_QUESTIONS: list[str] = [
    "上个月哪个城市单量最高？",
    "各城市平均运费对比",
    "按月份看营收趋势",
    "拼车订单占比多少？",
    "华东区 Top 5 客户是谁？",
    "发往杭州最多的货主是谁？",
]

REGIONS: list[str] = ["华东", "华南", "华北", "华中", "西南", "西北", "东北"]

# 数据库不可用（还没跑 seed.py）时的城市名兜底，保证规则引擎仍能识别城市
FALLBACK_CITIES: list[str] = [
    "上海", "杭州", "南京", "苏州", "宁波", "合肥", "无锡", "厦门", "福州", "青岛",
    "广州", "深圳", "东莞", "佛山", "南宁",
    "北京", "天津", "石家庄", "太原",
    "武汉", "长沙", "郑州",
    "成都", "重庆", "昆明", "贵阳",
    "西安", "兰州",
    "沈阳", "大连",
]

_DANGEROUS_RE = re.compile(
    r"删|清空|清掉|清除|抹掉|drop|delete|truncate|insert|update|alter|create|"
    r"修改|篡改|覆盖|写入|新增|插入|新建|建表|改表|改数据",
    re.IGNORECASE,
)

_CN_DIGITS = {
    "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
    "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
}


# ---------------------------------------------------------------------------
# 时间辅助
# ---------------------------------------------------------------------------
def shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    """月份加减：shift_month(2026, 1, -1) -> (2025, 12)。"""
    idx = year * 12 + (month - 1) + delta
    return idx // 12, idx % 12 + 1


def month_bounds(year: int, month: int) -> tuple[date, date]:
    """某自然月的半开区间 [start, end)。"""
    start = date(year, month, 1)
    ny, nm = shift_month(year, month, 1)
    return start, date(ny, nm, 1)


def _parse_period(question: str, today: date) -> tuple[str | None, str | None, str | None]:
    """识别相对时间，返回 (中文标签, 起始日, 结束日)；识别不了返回 (None, None, None)。"""
    if re.search(r"上个?月|上月", question):
        y, m = shift_month(today.year, today.month, -1)
        start, end = month_bounds(y, m)
        return "上个月", start.isoformat(), end.isoformat()
    if re.search(r"本月|这个月|当月", question):
        start, end = month_bounds(today.year, today.month)
        return "本月", start.isoformat(), end.isoformat()
    if re.search(r"今年|本年|全年", question):
        return "今年", date(today.year, 1, 1).isoformat(), date(today.year + 1, 1, 1).isoformat()
    if re.search(r"去年", question):
        return "去年", date(today.year - 1, 1, 1).isoformat(), date(today.year, 1, 1).isoformat()
    return None, None, None


# ---------------------------------------------------------------------------
# 实体识别辅助
# ---------------------------------------------------------------------------
def _known_cities() -> list[str]:
    try:
        _, rows, err = sql_guard.run_query("SELECT city FROM cities LIMIT 100")
        if not err and rows:
            names = [str(r[0]).strip() for r in rows if r and r[0]]
            if names:
                return names
    except Exception:
        pass
    return list(FALLBACK_CITIES)


def _find_city(question: str) -> str | None:
    """在问题里找最早出现的城市名（同位置取更长的名字）。"""
    best_pos: int | None = None
    best_city: str | None = None
    for name in _known_cities():
        pos = question.find(name)
        if pos == -1:
            continue
        if best_pos is None or pos < best_pos or (pos == best_pos and len(name) > len(best_city or "")):
            best_pos, best_city = pos, name
    return best_city


def _parse_top_n(question: str, default: int = 5) -> int:
    """解析「Top 5 / top5 / 前5 / 前五」里的 N，解析不了用默认值，限制在 1~20。"""
    m = re.search(r"(?:top|前)\s*([0-9]{1,3}|[一二两三四五六七八九十]{1,3})", question, re.IGNORECASE)
    if not m:
        return default
    raw = m.group(1)
    if raw.isdigit():
        n = int(raw)
    elif raw == "十":
        n = 10
    elif "十" in raw:
        left, _, right = raw.partition("十")
        n = (_CN_DIGITS.get(left, 1) if left else 1) * 10 + (_CN_DIGITS.get(right, 0) if right else 0)
    else:
        n = _CN_DIGITS.get(raw, default)
    return max(1, min(n, 20))


# ---------------------------------------------------------------------------
# 意图 → 查询计划
# ---------------------------------------------------------------------------
def _city_rank_plan(period: tuple[str | None, str | None, str | None]) -> dict:
    label, start, end = period
    where = f" WHERE order_date >= '{start}' AND order_date < '{end}'" if start and end else ""
    sql = (
        "SELECT dest_city AS city, COUNT(*) AS order_count "
        f"FROM orders{where} "
        "GROUP BY dest_city ORDER BY order_count DESC LIMIT 10"
    )
    prefix = {"上个月": "上月", "本月": "本月", "今年": "今年", "去年": "去年"}.get(label or "", "")
    return {
        "intent": "city_rank",
        "params": {"period_label": label},
        "sql": sql,
        "title": f"{prefix}各城市单量排行",
        "chart": {"type": "bar", "x": "city", "y": ["order_count"]},
    }


def _avg_freight_plan() -> dict:
    sql = (
        "SELECT dest_city AS city, ROUND(AVG(freight), 2) AS avg_freight "
        "FROM orders WHERE status = 'completed' "
        "GROUP BY dest_city ORDER BY avg_freight DESC LIMIT 10"
    )
    return {
        "intent": "avg_freight",
        "params": {},
        "sql": sql,
        "title": "各城市平均运费对比",
        "chart": {"type": "bar", "x": "city", "y": ["avg_freight"]},
    }


def _monthly_plan() -> dict:
    sql = (
        "SELECT substr(order_date, 1, 7) AS month, ROUND(SUM(freight), 2) AS revenue "
        "FROM orders WHERE status = 'completed' "
        "GROUP BY substr(order_date, 1, 7) ORDER BY month LIMIT 24"
    )
    return {
        "intent": "monthly",
        "params": {},
        "sql": sql,
        "title": "按月营收趋势",
        "chart": {"type": "line", "x": "month", "y": ["revenue"]},
    }


def _carpool_plan() -> dict:
    sql = (
        "SELECT CASE WHEN is_carpool = 1 THEN '拼车' ELSE '整车' END AS carpool_type, "
        "COUNT(*) AS order_count "
        "FROM orders GROUP BY is_carpool ORDER BY order_count DESC"
    )
    return {
        "intent": "carpool",
        "params": {},
        "sql": sql,
        "title": "拼车与整车订单占比",
        "chart": {"type": "pie", "x": "carpool_type", "y": ["order_count"]},
    }


def _region_top_customers_plan(region: str, top_n: int) -> dict:
    sql = (
        "SELECT c.customer_name AS customer, ROUND(SUM(o.freight), 2) AS revenue, COUNT(*) AS order_count "
        "FROM orders o JOIN customers c ON o.customer_id = c.customer_id "
        f"WHERE c.region = '{region}' AND o.status = 'completed' "
        f"GROUP BY c.customer_name ORDER BY revenue DESC LIMIT {top_n}"
    )
    return {
        "intent": "region_top_customers",
        "params": {"region": region, "top_n": top_n},
        "sql": sql,
        "title": f"{region}区 Top {top_n} 客户营收排行",
        "chart": {"type": "bar", "x": "customer", "y": ["revenue"]},
    }


def _city_top_customers_plan(city: str) -> dict:
    sql = (
        "SELECT c.customer_name AS customer, COUNT(*) AS order_count, ROUND(SUM(o.freight), 2) AS revenue "
        "FROM orders o JOIN customers c ON o.customer_id = c.customer_id "
        f"WHERE o.dest_city = '{city}' "
        "GROUP BY c.customer_name ORDER BY order_count DESC, revenue DESC LIMIT 5"
    )
    return {
        "intent": "city_top_customers",
        "params": {"city": city},
        "sql": sql,
        "title": f"发往{city}的货主排行",
        "chart": {"type": "bar", "x": "customer", "y": ["order_count"]},
    }


def _total_orders_plan() -> dict:
    return {
        "intent": "total_orders",
        "params": {},
        "sql": "SELECT COUNT(*) AS order_count FROM orders",
        "title": "总订单数",
        "chart": {"type": "number", "x": None, "y": ["order_count"]},
    }


def _total_revenue_plan() -> dict:
    return {
        "intent": "total_revenue",
        "params": {},
        "sql": "SELECT ROUND(SUM(freight), 2) AS revenue FROM orders WHERE status = 'completed'",
        "title": "总营收（已完成订单）",
        "chart": {"type": "number", "x": None, "y": ["revenue"]},
    }


def _overview_plan() -> dict:
    sql = (
        "SELECT COUNT(*) AS order_count, ROUND(SUM(freight), 2) AS revenue, "
        "ROUND(AVG(weight_kg), 1) AS avg_weight "
        "FROM orders WHERE status = 'completed'"
    )
    return {
        "intent": "overview",
        "params": {},
        "sql": sql,
        "title": "数据概览",
        "chart": {"type": "table", "x": None, "y": []},
    }


_REFUSE_PLAN = {
    "intent": "refuse",
    "params": {},
    "sql": "",
    "title": "",
    "chart": None,
    "error": "为了数据安全，我只做只读查询，不能删除、修改或新建数据表。试试问：「上个月哪个城市单量最高？」",
}


def build(question: str, today: date | None = None) -> dict:
    """把自然语言问题映射成查询计划。

    返回 {intent, params, sql, title, chart}（refuse 时额外带 error）。
    """
    today = today or date.today()
    q = (question or "").strip()
    if not q:
        return _overview_plan()

    # 0) 写操作意图：直接拒绝
    if _DANGEROUS_RE.search(q):
        return dict(_REFUSE_PLAN)

    # 1) 拼车 / 整车占比
    if re.search(r"拼车|整车|carpool", q, re.IGNORECASE):
        return _carpool_plan()

    # 2) 平均运费（要在「按月趋势」「城市单量」之前判断）
    if re.search(r"运费|运价|均价", q) and re.search(r"平均|均价|均值|对比|比较|高低", q):
        return _avg_freight_plan()

    # 3) 按月营收趋势
    if re.search(r"营收|收入|销售额|营业额|流水|业绩|运费", q) and re.search(
        r"按月|按月份|分月|逐月|每月|月度|月份|各月|趋势", q
    ):
        return _monthly_plan()

    # 4) 区域 Top N 客户（JOIN customers）
    region = next((r for r in REGIONS if r in q), None)
    if region and re.search(r"客户|货主|公司|企业", q):
        return _region_top_customers_plan(region, _parse_top_n(q, 5))

    # 5) 发往某城市最多的货主（JOIN customers）
    if re.search(r"货主|客户|公司|企业", q):
        city = _find_city(q)
        if city:
            return _city_top_customers_plan(city)

    # 6) 城市单量排行（相对时间动态计算）
    if re.search(r"城市|哪个城|哪些城|目的地", q) and re.search(r"单量|订单数|订单量|单数|订单|多少单|几单", q):
        return _city_rank_plan(_parse_period(q, today))

    # 7) 总营收
    money = r"(?:营收|收入|运费|销售额|营业额)"
    total_prefix = r"(?:总|一共|总共|累计|合计|总计)"
    if re.search(
        rf"{total_prefix}[^，。？?]{{0,6}}{money}|{money}[^，。？?]{{0,6}}(?:总共|一共|合计|总计|是多少|多少)",
        q,
    ):
        return _total_revenue_plan()

    # 8) 总订单数
    if re.search(
        r"订单总数|总订单数|总订单量|总单量|总单数|多少单|几单|一共有?多少|总共多少|"
        r"一共.{0,4}订单|总共.{0,4}订单|多少订单|多少笔",
        q,
    ):
        return _total_orders_plan()

    # 9) 兜底：总体概览
    return _overview_plan()


# ---------------------------------------------------------------------------
# 中文结论模板（用查询结果的行拼出来）
# ---------------------------------------------------------------------------
def _fmt_money(value) -> str:
    try:
        return f"{float(value):,.2f}"
    except (TypeError, ValueError):
        return str(value)


def _fmt_count(value) -> str:
    if isinstance(value, bool):
        return str(int(value))
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else f"{value:g}"
    try:
        f = float(value)
        return str(int(f)) if f.is_integer() else f"{f:g}"
    except (TypeError, ValueError):
        return str(value)


def _fmt_plain(value) -> str:
    if value is None:
        return "—"
    try:
        return f"{float(value):.4f}".rstrip("0").rstrip(".")
    except (TypeError, ValueError):
        return str(value)


def _sum_city_rank(params: dict, rows: list[list]) -> str:
    label = params.get("period_label") or ""
    if not rows:
        return f"{label or '当前'}没有查到订单记录，换个时间范围试试？"
    parts = [f"{r[0]}（{_fmt_count(r[1])} 单）" for r in rows[:3]]
    if len(parts) == 1:
        return f"{label}单量最高的城市是{parts[0]}。"
    if len(parts) == 2:
        return f"{label}单量最高的城市是{parts[0]}，其次是{parts[1]}。"
    return f"{label}单量最高的城市是{parts[0]}，其次是{parts[1]}，第三是{parts[2]}。"


def _sum_avg_freight(params: dict, rows: list[list]) -> str:
    if not rows:
        return "没有查到有效订单的运费数据。"
    text = f"平均运费最高的城市是{rows[0][0]}（{_fmt_money(rows[0][1])} 元）"
    if len(rows) >= 2:
        text += f"，其次是{rows[1][0]}（{_fmt_money(rows[1][1])} 元）"
    text += "。"
    if len(rows) >= 3:
        text += f"平均运费最低的是{rows[-1][0]}（{_fmt_money(rows[-1][1])} 元）。"
    return text


def _sum_monthly(params: dict, rows: list[list]) -> str:
    if not rows:
        return "没有查到已完成订单的营收数据。"
    first, last = str(rows[0][0]), str(rows[-1][0])
    total = sum(float(r[1] or 0) for r in rows)
    top = max(rows, key=lambda r: float(r[1] or 0))
    low = min(rows, key=lambda r: float(r[1] or 0))
    return (
        f"{first} 至 {last} 共 {len(rows)} 个月，已完成订单营收合计 {_fmt_money(total)} 元；"
        f"最高是 {top[0]}（{_fmt_money(top[1])} 元），最低是 {low[0]}（{_fmt_money(low[1])} 元）。"
    )


def _sum_carpool(params: dict, rows: list[list]) -> str:
    data = {str(r[0]): float(r[1] or 0) for r in rows}
    total = sum(data.values())
    if total <= 0:
        return "没有查到订单记录。"
    carpool = data.get("拼车", 0.0)
    whole = data.get("整车", 0.0)
    return (
        f"拼车订单 {_fmt_count(carpool)} 单，占 {carpool / total * 100:.1f}%；"
        f"整车订单 {_fmt_count(whole)} 单，占 {whole / total * 100:.1f}%。"
    )


def _sum_region_top_customers(params: dict, rows: list[list]) -> str:
    region = params.get("region", "")
    if not rows:
        return f"{region}区暂时没有查到已完成的有效订单。"
    parts = [f"{r[0]}（{_fmt_money(r[1])} 元）" for r in rows[:3]]
    head = f"{region}区营收最高的货主是{parts[0]}"
    if len(parts) >= 2:
        head += f"，其次是{parts[1]}"
    if len(parts) >= 3:
        head += f"，第三是{parts[2]}"
    total = sum(float(r[1] or 0) for r in rows)
    return f"{head}；前 {len(rows)} 名合计营收 {_fmt_money(total)} 元。"


def _sum_city_top_customers(params: dict, rows: list[list]) -> str:
    city = params.get("city", "")
    if not rows:
        return f"暂时没有查到发往{city}的订单。"
    parts = [f"{r[0]}（{_fmt_count(r[1])} 单）" for r in rows[:3]]
    head = f"发往{city}订单最多的货主是{parts[0]}"
    if len(parts) >= 2:
        head += f"，其次是{parts[1]}"
    if len(parts) >= 3:
        head += f"，第三是{parts[2]}"
    return head + "。"


def _sum_total_orders(params: dict, rows: list[list]) -> str:
    if not rows or rows[0][0] is None:
        return "当前没有订单数据。"
    return f"目前一共有 {_fmt_count(rows[0][0])} 单订单。"


def _sum_total_revenue(params: dict, rows: list[list]) -> str:
    if not rows or rows[0][0] is None:
        return "已完成订单的营收为 0 元。"
    return f"已完成订单的总营收为 {_fmt_money(rows[0][0])} 元。"


def _sum_overview(params: dict, rows: list[list]) -> str:
    tip = (
        f"当前是本地演示模式（未配置 LLM_API_KEY），试试示例问题，比如「{SAMPLE_QUESTIONS[0]}」。"
    )
    if rows and len(rows[0]) >= 3 and rows[0][0] is not None:
        n, revenue, avg_weight = rows[0][0], rows[0][1], rows[0][2]
        return (
            f"{tip}数据概览：有效订单 {_fmt_count(n)} 单，总营收 {_fmt_money(revenue)} 元，"
            f"平均重量 {_fmt_plain(avg_weight)} kg。"
        )
    return tip


_SUMMARIZERS = {
    "city_rank": _sum_city_rank,
    "avg_freight": _sum_avg_freight,
    "monthly": _sum_monthly,
    "carpool": _sum_carpool,
    "region_top_customers": _sum_region_top_customers,
    "city_top_customers": _sum_city_top_customers,
    "total_orders": _sum_total_orders,
    "total_revenue": _sum_total_revenue,
    "overview": _sum_overview,
}


def summarize(plan: dict, columns: list[str], rows: list[list]) -> str:
    """根据查询计划 + 结果行拼出中文结论（模板 + 结果行）。"""
    plan = plan or {}
    rows = rows or []
    intent = str(plan.get("intent") or "overview")
    params = plan.get("params") or {}
    try:
        fn = _SUMMARIZERS.get(intent, _sum_overview)
        return fn(params, rows)
    except Exception:
        return f"查询完成，共返回 {len(rows)} 行结果。"


def answer(question: str, today: date | None = None) -> dict:
    """便捷入口：完整跑一遍「问题 → SQL → 执行 → 结论」，返回 {sql,title,chart,summary,...}。"""
    plan = build(question, today=today)
    if plan.get("intent") == "refuse":
        return {
            "sql": "",
            "title": "",
            "chart": None,
            "summary": "",
            "error": plan.get("error"),
        }
    final_sql, err = sql_guard.validate_sql(plan["sql"])
    if err:
        return {"sql": plan["sql"], "title": plan.get("title", ""), "chart": plan.get("chart"), "summary": "", "error": err}
    columns, rows, qerr = sql_guard.run_query(final_sql)
    if qerr:
        return {"sql": final_sql, "title": plan.get("title", ""), "chart": plan.get("chart"), "summary": "", "error": qerr}
    return {
        "sql": final_sql,
        "title": plan.get("title", ""),
        "chart": plan.get("chart"),
        "columns": columns,
        "rows": rows,
        "summary": summarize(plan, columns, rows),
    }
