"""编排：问题 → SQL → 执行 → 结论（docs/plan.md 第 6 节、docs/api.md）。

两种模式：
- mock：未配置 LLM_API_KEY，走 mock_engine 规则引擎，结论用中文模板 + 结果行拼出来
- llm：配置了 Key，走 DeepSeek（OpenAI SDK）；SQL 校验不过或执行报错时把
  「原 SQL + 原因 + schema」回传给模型重写，只重试 1 次；仍失败返回 ok=false 与人话 error

对外：
- answer(question, history) -> dict（/api/ask 的完整响应）
- answer_stream(question, history) -> Iterator[str]（/api/ask/stream 的 SSE 事件流）
- fail_response(question, error) -> dict（兜底失败响应）
"""
from __future__ import annotations

import json
import re
import sys
import time
from datetime import date
from typing import Any, Iterator

from . import llm, mock_engine, sql_guard
from .schemas import AskResponse, ChartSpec, sanitize_chart

MAX_HISTORY_TURNS = 3
SUMMARY_PREVIEW_ROWS = 20

SAMPLE_QUESTIONS = mock_engine.SAMPLE_QUESTIONS

# ---------------------------------------------------------------------------
# 提示词
# ---------------------------------------------------------------------------
DDL = """CREATE TABLE cities (
  city TEXT PRIMARY KEY,        -- 城市名，如 '杭州'
  region TEXT                   -- 大区：华东/华南/华北/华中/西南/西北/东北
);
CREATE TABLE customers (
  customer_id TEXT PRIMARY KEY, -- 如 'C001'
  customer_name TEXT,           -- 中文公司名，如 '华辰物流'
  region TEXT,                  -- 大区
  level TEXT                    -- 客户等级：A/B/C
);
CREATE TABLE orders (
  order_id TEXT PRIMARY KEY,    -- 如 'SH-2026-0001'
  order_date TEXT,              -- 'YYYY-MM-DD'，2026 年内
  customer_id TEXT,             -- 关联 customers.customer_id
  origin_city TEXT,             -- 发货城市
  dest_city TEXT,               -- 收货城市（"发往某城市"用 dest_city）
  cargo TEXT,                   -- 服装/家电/日用品/食品/五金/建材/图书/3C数码
  weight_kg REAL,               -- 重量（kg）
  is_carpool INTEGER,           -- 1=拼车，0=整车
  freight REAL,                 -- 运费（元）
  status TEXT                   -- completed 已完成 / pending 待处理 / cancelled 已取消
);"""

PLAN_SYSTEM_TEMPLATE = """你是 AskData 的 SQL 分析师。用户用中文提问，你负责写出能在 SQLite 上直接执行的只读查询，并给出标题和图表规格。

【数据库表结构（SQLite）】
{ddl}

【每表样例行（各 3 行）】
{samples}

【指标口径】
- 单量 = COUNT(*)
- 营收 = SUM(freight)，口径为有效订单（status = 'completed'）
- 上月 = 自然月，order_date 落在上个月
- 拼车 = is_carpool = 1（否则是整车）
- 有效订单 = status = 'completed'
- "发往某城市 / 某城市单量" 用 dest_city；"从某城市发出" 用 origin_city

【SQLite 方言注意】
- order_date 是 TEXT（'YYYY-MM-DD'）：按月用 substr(order_date, 1, 7) 或 strftime('%Y-%m', order_date)；按季度用 substr(order_date, 6, 2)；不要写 DATE_FORMAT / EXTRACT / YEAR() / CONCAT 等 MySQL/PG 写法
- 只写单条 SELECT 或 WITH 查询；不要写分号；不要写注释
- 严禁 INSERT / UPDATE / DELETE / DROP / ALTER / CREATE / ATTACH / PRAGMA / REPLACE 等写操作
- 数值聚合用 ROUND(x, 2)；类型转换用 CAST(x AS REAL) / CAST(x AS INTEGER)；百分比用 ROUND(100.0 * a / b, 1)（SQLite 整数相除会截断，务必带 100.0 或 CAST）
- 中文别名要用双引号包起来（如 AS "城市"），但 chart 里的字段名必须和 SELECT 的列别名逐字一致；推荐用英文小写别名（如 city、order_count、revenue）
- 需要 Top N 时用 ORDER BY ... DESC LIMIT N；需要占比时注意分母不要为 0

【日期参照】
- 今天是 {today}
- "上个月" = {prev_month}，即 order_date >= '{prev_start}' AND order_date < '{prev_end}'（用半开区间）
- "本月" = {this_month}，即 order_date >= '{this_start}' AND order_date < '{this_end}'

【输出格式】
只输出一个 JSON 对象，不要输出解释文字，不要 markdown 代码块，形如：
{{"sql": "SELECT ...", "title": "简短中文标题", "chart": {{"type": "bar", "x": "city", "y": ["order_count"]}}}}

chart.type 只能取以下之一：
- "bar"：分类对比 / 排行（如各城市单量、Top N 客户）
- "line"：随时间变化的趋势（如按月营收）
- "pie"：占比构成（类别不超过 6 个，如拼车 vs 整车）
- "number"：单个汇总数字（如总订单数、总营收），x 为 null，y 只有一个字段
- "table"：明细列表或不确定怎么画时，x 为 null，y 为 []
chart.x 必须是 SELECT 结果中的一列别名；chart.y 必须是 SELECT 结果中的数值列别名数组（1 个或多个）。"""

SUMMARY_SYSTEM = (
    "你是数据分析师 AskData。根据用户的问题、SQL 和查询结果，用中文写 1~2 句结论："
    "直接回答问题，点出最关键的数字（最高/最低/占比/趋势/合计），必要时做简单对比；"
    "只使用查询结果里出现的数字，不要编造；金额单位是元；"
    "不要复述或解释 SQL，不要输出 Markdown、列表、代码块，不要用引号包裹整段话，直接给结论正文。"
)


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------
def _log(message: str) -> None:
    print(f"[nl2sql] {message}", file=sys.stderr)


def _elapsed_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def _normalize_history(history: Any) -> list[dict]:
    """只保留最近 3 轮（question + sql）。"""
    if not history:
        return []
    if isinstance(history, dict):
        history = [history]
    out: list[dict] = []
    for turn in list(history)[-MAX_HISTORY_TURNS:]:
        if hasattr(turn, "model_dump"):
            turn = turn.model_dump()
        if not isinstance(turn, dict):
            continue
        question = str(turn.get("question") or "").strip()
        if not question:
            continue
        raw_sql = turn.get("sql")
        sql = str(raw_sql).strip()[:1500] if raw_sql else None
        out.append({"question": question[:300], "sql": sql})
    return out[-MAX_HISTORY_TURNS:]


def sample_rows_text(limit: int = 3) -> str:
    """每张表 3 行样例（拼进提示词，帮助模型理解字段取值）。"""
    lines: list[str] = []
    for table in ("orders", "customers", "cities"):
        columns, rows, err = sql_guard.run_query(f"SELECT * FROM {table} LIMIT {int(limit)}")
        if err or not columns:
            lines.append(f"{table}: （暂无样例数据）")
            continue
        lines.append(f"{table}（列：{', '.join(columns)}）")
        for row in rows:
            lines.append("  " + " | ".join(str(v) for v in row))
    return "\n".join(lines)


def build_system_prompt() -> str:
    today = date.today()
    py, pm = mock_engine.shift_month(today.year, today.month, -1)
    prev_start, prev_end = mock_engine.month_bounds(py, pm)
    this_start, this_end = mock_engine.month_bounds(today.year, today.month)
    return PLAN_SYSTEM_TEMPLATE.format(
        ddl=DDL,
        samples=sample_rows_text(),
        today=today.isoformat(),
        prev_month=f"{py:04d}-{pm:02d}",
        prev_start=prev_start.isoformat(),
        prev_end=prev_end.isoformat(),
        this_month=f"{today.year:04d}-{today.month:02d}",
        this_start=this_start.isoformat(),
        this_end=this_end.isoformat(),
    )


def build_plan_user_prompt(question: str, history: list[dict]) -> str:
    parts: list[str] = []
    if history:
        parts.append("【最近对话（用于理解“那…呢”“按月拆开”“只看拼车”等追问）】")
        for i, turn in enumerate(history, start=1):
            parts.append(f"{i}. 问：{turn.get('question', '')}")
            if turn.get("sql"):
                parts.append(f"   上轮 SQL：{turn['sql']}")
        parts.append("")
    parts.append(f"【当前问题】\n{question}")
    parts.append("请只输出 JSON。")
    return "\n".join(parts)


def build_summary_user_prompt(question: str, sql: str, columns: list[str], rows: list[list]) -> str:
    preview = rows[:SUMMARY_PREVIEW_ROWS]
    lines = [
        f"问题：{question}",
        f"SQL：{sql}",
        f"查询结果（共 {len(rows)} 行，展示前 {len(preview)} 行）：",
        "列：" + json.dumps(columns, ensure_ascii=False),
    ]
    for row in preview:
        lines.append(json.dumps(row, ensure_ascii=False)[:600])
    lines.append("请用中文写 1~2 句结论：")
    return "\n".join(lines)


def _fallback_summary(rows: list[list]) -> str:
    return f"查询完成，共返回 {len(rows or [])} 行结果。"


def _clean_summary(text: str) -> str:
    text = (text or "").strip()
    text = re.sub(r"^```[a-zA-Z0-9_-]*\s*|\s*```$", "", text).strip()
    text = re.sub(r"\s+", " ", text)
    return text


# ---------------------------------------------------------------------------
# 响应构造
# ---------------------------------------------------------------------------
def _failure(question: str, error: str, source: str, started: float) -> dict:
    return {
        "ok": False,
        "question": question,
        "error": error,
        "sql": None,
        "title": "",
        "chart": None,
        "columns": [],
        "rows": [],
        "row_count": 0,
        "summary": "",
        "source": source,
        "elapsed_ms": _elapsed_ms(started),
    }


def fail_response(question: str, error: str) -> dict:
    """给接口层兜底用的失败响应（ok=false，字段与 docs/api.md 一致）。"""
    return _failure((question or "").strip(), error, llm.source_name(), time.perf_counter())


# ---------------------------------------------------------------------------
# mock 模式
# ---------------------------------------------------------------------------
def _mock_prepare(question: str) -> dict:
    plan = mock_engine.build(question)
    if plan.get("intent") == "refuse":
        return {"ok": False, "mode": "mock", "error": plan.get("error") or "只支持只读查询。"}
    final_sql, err = sql_guard.validate_sql(plan.get("sql") or "")
    if err:
        return {"ok": False, "mode": "mock", "error": f"SQL 未通过安全校验：{err}"}
    columns, rows, query_err = sql_guard.run_query(final_sql)
    if query_err:
        return {"ok": False, "mode": "mock", "error": f"查询执行失败：{query_err}"}
    return {
        "ok": True,
        "mode": "mock",
        "sql": final_sql,
        "title": plan.get("title") or "查询结果",
        "chart": sanitize_chart(plan.get("chart"), columns),
        "columns": columns,
        "rows": rows,
        "plan": plan,
    }


# ---------------------------------------------------------------------------
# LLM 模式
# ---------------------------------------------------------------------------
def _coerce_plan(data: Any) -> dict:
    """把模型返回的 dict 规整成 {sql, title, chart(raw)}；缺少 sql 视为无效。"""
    if not isinstance(data, dict):
        raise ValueError("模型返回的不是 JSON 对象")
    sql = data.get("sql")
    if not isinstance(sql, str) or not sql.strip():
        raise ValueError("模型输出缺少 sql 字段")
    title = data.get("title")
    chart = data.get("chart")
    return {
        "sql": sql,
        "title": str(title).strip() if isinstance(title, str) else "",
        "chart": chart if isinstance(chart, dict) else {},
    }


def _llm_plan(system: str, question: str, history: list[dict]) -> dict:
    data = llm.chat_json(system, build_plan_user_prompt(question, history))
    return _coerce_plan(data)


def _llm_repair(
    system: str,
    question: str,
    history: list[dict],
    bad_sql: str,
    kind: str,
    detail: str,
) -> dict:
    """自愈：把「原 SQL + 报错原因 + 表结构（已在 system 里）」回传模型重写一次。"""
    if kind == "校验":
        reason = f"上一条 SQL 没有通过安全校验：{detail}"
    else:
        reason = f"上一条 SQL 在 SQLite 上执行报错：{detail}"
    user = "\n".join(
        [
            build_plan_user_prompt(question, history),
            "",
            "【上一条 SQL 有问题，请对照表结构重写】",
            "上一次输出的 SQL：",
            bad_sql or "(空)",
            reason,
            "请修正后重新输出完整 JSON（只输出 JSON，不要 markdown 代码块）。",
        ]
    )
    data = llm.chat_json(system, user)
    return _coerce_plan(data)


def _llm_prepare(question: str, history: list[dict]) -> dict:
    system = build_system_prompt()
    plan = _llm_plan(system, question, history)

    last_kind, last_detail = "校验", ""
    for attempt in (1, 2):
        raw_sql = plan.get("sql") or ""
        final_sql, err = sql_guard.validate_sql(raw_sql)
        if err:
            kind, detail = "校验", err
        else:
            columns, rows, query_err = sql_guard.run_query(final_sql)
            if not query_err:
                return {
                    "ok": True,
                    "mode": "llm",
                    "sql": final_sql,
                    "title": plan.get("title") or "查询结果",
                    "chart": sanitize_chart(plan.get("chart"), columns),
                    "columns": columns,
                    "rows": rows,
                    "plan": plan,
                }
            kind, detail = "执行", query_err

        last_kind, last_detail = kind, detail
        if attempt == 1:
            # 只重试 1 次：把原 SQL + 报错 + schema 发回模型
            plan = _llm_repair(system, question, history, raw_sql, kind, detail)

    return {
        "ok": False,
        "mode": "llm",
        "error": f"我没查出来：生成的 SQL {last_kind}失败（{last_detail}）。可以换个问法再试试。",
    }


def _prepare(question: str, history: list[dict]) -> dict:
    if not llm.is_llm_configured():
        return _mock_prepare(question)
    try:
        return _llm_prepare(question, history)
    except Exception as exc:
        _log(f"LLM 调用失败: {exc!r}")
        return {
            "ok": False,
            "mode": "llm",
            "error": "模型调用失败，请检查网络或 server/.env 里的 API Key 配置后再试。",
        }


def _llm_summary(question: str, sql: str, columns: list[str], rows: list[list]) -> str:
    """第二次调用生成结论（流式收集完整文本，1~2 句中文）。"""
    user = build_summary_user_prompt(question, sql, columns, rows)
    try:
        pieces = list(llm.chat_stream(SUMMARY_SYSTEM, user))
        text = _clean_summary("".join(pieces))
        if text:
            return text
    except Exception as exc:
        _log(f"生成结论失败: {exc!r}")
    return _fallback_summary(rows)


# ---------------------------------------------------------------------------
# 对外：同步回答
# ---------------------------------------------------------------------------
def answer(question: str, history: Any = None) -> dict:
    """一次提问的完整链路，返回 /api/ask 的响应 dict。任何异常都转成 ok=false。"""
    started = time.perf_counter()
    source = llm.source_name()
    q = (question or "").strip()
    try:
        prep = _prepare(q, _normalize_history(history))
        if not prep.get("ok"):
            return _failure(q, prep.get("error") or "查询失败。", source, started)

        if prep["mode"] == "mock":
            summary = mock_engine.summarize(prep["plan"], prep["columns"], prep["rows"])
        else:
            summary = _llm_summary(q, prep["sql"], prep["columns"], prep["rows"])

        return AskResponse(
            ok=True,
            question=q,
            sql=prep["sql"],
            title=prep["title"],
            chart=prep["chart"],
            columns=prep["columns"],
            rows=prep["rows"],
            row_count=len(prep["rows"]),
            summary=summary,
            source=source,
            elapsed_ms=_elapsed_ms(started),
        ).model_dump()
    except Exception as exc:  # 兜底：任何意外都不让接口 500
        _log(f"answer 处理失败: {exc!r}")
        return _failure(q, "后端处理出错了，请稍后再试。", source, started)


# ---------------------------------------------------------------------------
# 对外：SSE 流式回答
# ---------------------------------------------------------------------------
def _sse(event: str, data: dict) -> str:
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"event: {event}\ndata: {payload}\n\n"


def _chunk_text(text: str, sizes: tuple[int, ...] = (3, 4)):
    """把结论文本按 3~4 个字切块（mock 模式模拟流式）。"""
    text = text or ""
    i, k = 0, 0
    while i < len(text):
        size = sizes[k % len(sizes)]
        yield text[i : i + size]
        i += size
        k += 1


def answer_stream(question: str, history: Any = None) -> Iterator[str]:
    """SSE 事件流：meta → delta* → done；出错时发 error 后结束。

    - mock 模式：结论按 3~4 个字切块，每块 sleep 0.02s 模拟流式
    - LLM 模式：用 chat_stream 逐段转发
    """
    started = time.perf_counter()
    source = llm.source_name()
    q = (question or "").strip()

    try:
        prep = _prepare(q, _normalize_history(history))
    except Exception as exc:
        _log(f"stream 准备阶段失败: {exc!r}")
        yield _sse("error", {"ok": False, "error": "后端处理出错了，请稍后再试。"})
        return

    if not prep.get("ok"):
        yield _sse("error", {"ok": False, "error": prep.get("error") or "查询失败。"})
        return

    columns: list[str] = prep["columns"]
    rows: list[list] = prep["rows"]
    chart: ChartSpec = prep["chart"]
    meta = {
        "ok": True,
        "question": q,
        "sql": prep["sql"],
        "title": prep["title"],
        "chart": chart.model_dump(),
        "columns": columns,
        "rows": rows,
        "row_count": len(rows),
        "source": source,
        "elapsed_ms": _elapsed_ms(started),
    }
    yield _sse("meta", meta)

    produced = False
    try:
        if prep["mode"] == "mock":
            summary = mock_engine.summarize(prep["plan"], columns, rows)
            for chunk in _chunk_text(summary):
                produced = True
                yield _sse("delta", {"text": chunk})
                time.sleep(0.02)
        else:
            user = build_summary_user_prompt(q, prep["sql"], columns, rows)
            for piece in llm.chat_stream(SUMMARY_SYSTEM, user):
                if not piece:
                    continue
                produced = True
                yield _sse("delta", {"text": piece})
    except Exception as exc:
        _log(f"流式结论中断: {exc!r}")
        if not produced:
            yield _sse("delta", {"text": _fallback_summary(rows)})

    yield _sse("done", {"ok": True})
