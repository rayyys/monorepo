"""mock_engine 单测：意图识别、相对时间、SQL 可执行、结论模板、拒绝写操作。"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest

SERVER_DIR = Path(__file__).resolve().parents[1]
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from app import mock_engine, sql_guard  # noqa: E402

TODAY = date(2026, 12, 31)

needs_db = pytest.mark.skipif(
    not (SERVER_DIR / "data" / "app.db").is_file(),
    reason="需要先运行 scripts/seed.py 生成 server/data/app.db",
)


# ---------------------------------------------------------------------------
# 意图 → 计划
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "question, intent, chart_type, x, y",
    [
        ("上个月哪个城市单量最高？", "city_rank", "bar", "city", ["order_count"]),
        ("各城市平均运费对比", "avg_freight", "bar", "city", ["avg_freight"]),
        ("按月份看营收趋势", "monthly", "line", "month", ["revenue"]),
        ("拼车订单占比多少？", "carpool", "pie", "carpool_type", ["order_count"]),
        ("华东区 Top 5 客户是谁？", "region_top_customers", "bar", "customer", ["revenue"]),
        ("发往杭州最多的货主是谁？", "city_top_customers", "bar", "customer", ["order_count"]),
        ("一共多少单", "total_orders", "number", None, ["order_count"]),
        ("总订单数是多少", "total_orders", "number", None, ["order_count"]),
        ("总营收是多少", "total_revenue", "number", None, ["revenue"]),
        ("总运费", "total_revenue", "number", None, ["revenue"]),
        ("今天天气怎么样？", "overview", "table", None, []),
        ("帮我随便看看", "overview", "table", None, []),
    ],
)
def test_build_intents(question, intent, chart_type, x, y):
    plan = mock_engine.build(question, today=TODAY)
    assert plan["intent"] == intent
    assert plan["chart"]["type"] == chart_type
    assert plan["chart"]["x"] == x
    assert plan["chart"]["y"] == y
    assert plan["sql"].upper().startswith("SELECT")
    assert plan["title"]


def test_build_all_samples_have_plans():
    intents = [mock_engine.build(q, today=TODAY)["intent"] for q in mock_engine.SAMPLE_QUESTIONS]
    assert intents == [
        "city_rank",
        "avg_freight",
        "monthly",
        "carpool",
        "region_top_customers",
        "city_top_customers",
    ]


@pytest.mark.parametrize(
    "question",
    ["把表删了", "把 orders 表删除", "帮我 drop table orders", "清空订单表", "update orders set freight=0", "新建一张表"],
)
def test_build_refuses_write_intent(question):
    plan = mock_engine.build(question, today=TODAY)
    assert plan["intent"] == "refuse"
    assert plan.get("error")
    assert "只读" in plan["error"]


# ---------------------------------------------------------------------------
# 相对时间动态计算
# ---------------------------------------------------------------------------
def test_last_month_uses_today_2026_12_31():
    plan = mock_engine.build("上个月哪个城市单量最高？", today=date(2026, 12, 31))
    assert "order_date >= '2026-11-01' AND order_date < '2026-12-01'" in plan["sql"]
    assert plan["title"].startswith("上月")
    assert plan["params"]["period_label"] == "上个月"


def test_last_month_crosses_year_boundary():
    plan = mock_engine.build("上月各城市订单数", today=date(2026, 1, 15))
    assert "order_date >= '2025-12-01' AND order_date < '2026-01-01'" in plan["sql"]


def test_this_month_and_this_year():
    plan = mock_engine.build("本月哪个城市订单量最高", today=date(2026, 12, 31))
    assert "order_date >= '2026-12-01' AND order_date < '2027-01-01'" in plan["sql"]

    plan = mock_engine.build("今年哪个城市单量最高", today=date(2026, 12, 31))
    assert "order_date >= '2026-01-01' AND order_date < '2027-01-01'" in plan["sql"]
    assert plan["title"].startswith("今年")


def test_city_rank_without_time_has_no_where():
    plan = mock_engine.build("哪个城市单量最高？", today=TODAY)
    assert plan["intent"] == "city_rank"
    assert "WHERE" not in plan["sql"]


# ---------------------------------------------------------------------------
# Top N / 城市 / 区域
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "question, expected",
    [
        ("华东区 Top 5 客户是谁？", 5),
        ("华东区top3客户", 3),
        ("华南区前 2 名客户", 2),
        ("华北区前三个货主", 3),
        ("西南区前十客户", 10),
        ("西北区客户排行", 5),
        ("东北区 Top 50 客户", 20),
    ],
)
def test_parse_top_n_and_region(question, expected):
    plan = mock_engine.build(question, today=TODAY)
    assert plan["intent"] == "region_top_customers"
    assert plan["params"]["top_n"] == expected
    assert f"LIMIT {expected}" in plan["sql"]
    assert "JOIN customers" in plan["sql"]


def test_region_is_filtered_in_sql():
    plan = mock_engine.build("华东区 Top 5 客户是谁？", today=TODAY)
    assert "c.region = '华东'" in plan["sql"]
    assert "华东" in plan["title"]


@pytest.mark.parametrize("city", ["杭州", "上海", "乌鲁木齐不存在", "成都", "西安"])
def test_city_destination_top_customers(city):
    plan = mock_engine.build(f"发往{city}最多的货主是谁？", today=TODAY)
    if city == "乌鲁木齐不存在":
        assert plan["intent"] == "overview"
        return
    assert plan["intent"] == "city_top_customers"
    assert f"o.dest_city = '{city}'" in plan["sql"]
    assert "JOIN customers" in plan["sql"]


def test_mock_sql_is_injection_safe():
    # 城市名只能来自白名单，问题里的危险内容不会进入 SQL
    plan = mock_engine.build("发往杭州'; DROP TABLE orders; --最多的货主", today=TODAY)
    assert plan["intent"] == "refuse"


# ---------------------------------------------------------------------------
# 结论模板
# ---------------------------------------------------------------------------
def test_summary_city_rank_template():
    plan = mock_engine.build("上个月哪个城市单量最高？", today=TODAY)
    text = mock_engine.summarize(plan, ["city", "order_count"], [["杭州", 12], ["上海", 10]])
    assert text == "上个月单量最高的城市是杭州（12 单），其次是上海（10 单）。"


def test_summary_city_rank_three_and_one_and_empty():
    plan = mock_engine.build("上个月哪个城市单量最高？", today=TODAY)
    text = mock_engine.summarize(plan, ["city", "order_count"], [["杭州", 12], ["上海", 10], ["北京", 8]])
    assert "杭州（12 单）" in text and "第三是北京（8 单）" in text
    one = mock_engine.summarize(plan, ["city", "order_count"], [["杭州", 12]])
    assert one == "上个月单量最高的城市是杭州（12 单）。"
    empty = mock_engine.summarize(plan, ["city", "order_count"], [])
    assert "没有查到" in empty


def test_summary_avg_freight_template():
    plan = mock_engine.build("各城市平均运费对比", today=TODAY)
    text = mock_engine.summarize(plan, ["city", "avg_freight"], [["杭州", 612.345], ["上海", 580.2], ["北京", 500]])
    assert "杭州（612.35 元）" in text and "其次是上海（580.20 元）" in text and "最低的是北京（500.00 元）" in text


def test_summary_monthly_template():
    plan = mock_engine.build("按月份看营收趋势", today=TODAY)
    rows = [["2026-01", 1000.0], ["2026-02", 3000.5], ["2026-03", 2000.0]]
    text = mock_engine.summarize(plan, ["month", "revenue"], rows)
    assert "2026-01 至 2026-03 共 3 个月" in text
    assert "6,000.50 元" in text
    assert "最高是 2026-02（3,000.50 元）" in text and "最低是 2026-01（1,000.00 元）" in text


def test_summary_carpool_template():
    plan = mock_engine.build("拼车订单占比多少？", today=TODAY)
    text = mock_engine.summarize(plan, ["carpool_type", "order_count"], [["整车", 130], ["拼车", 70]])
    assert "拼车订单 70 单，占 35.0%" in text and "整车订单 130 单，占 65.0%" in text


def test_summary_region_and_city_customers():
    plan = mock_engine.build("华东区 Top 5 客户是谁？", today=TODAY)
    rows = [["华辰物流", 12345.6, 12], ["鼎盛供应链", 8000.0, 9]]
    text = mock_engine.summarize(plan, ["customer", "revenue", "order_count"], rows)
    assert "华东区营收最高的货主是华辰物流（12,345.60 元）" in text
    assert "其次是鼎盛供应链（8,000.00 元）" in text
    assert "前 2 名合计营收 20,345.60 元" in text

    plan = mock_engine.build("发往杭州最多的货主是谁？", today=TODAY)
    text = mock_engine.summarize(plan, ["customer", "order_count", "revenue"], [["华辰物流", 8, 1000.0], ["鼎盛供应链", 6, 900.0]])
    assert text.startswith("发往杭州订单最多的货主是华辰物流（8 单），其次是鼎盛供应链（6 单）。")


def test_summary_totals_and_overview():
    plan = mock_engine.build("一共多少单", today=TODAY)
    assert mock_engine.summarize(plan, ["order_count"], [[200]]) == "目前一共有 200 单订单。"

    plan = mock_engine.build("总营收", today=TODAY)
    assert mock_engine.summarize(plan, ["revenue"], [[123456.7]]) == "已完成订单的总营收为 123,456.70 元。"

    plan = mock_engine.build("你好", today=TODAY)
    text = mock_engine.summarize(plan, ["order_count", "revenue", "avg_weight"], [[200, 1000.0, 350.25]])
    assert "本地演示模式" in text and "示例问题" in text
    assert "200 单" in text and "1,000.00 元" in text and "350.25 kg" in text


def test_summarize_never_raises_on_weird_rows():
    plan = mock_engine.build("按月份看营收趋势", today=TODAY)
    text = mock_engine.summarize(plan, ["month", "revenue"], [[None, "bad"]])
    assert isinstance(text, str) and text
    assert isinstance(mock_engine.summarize({}, [], []), str)
    assert isinstance(mock_engine.summarize({"intent": "city_rank", "params": {}}, [], []), str)


# ---------------------------------------------------------------------------
# 生成的 SQL 能通过 sql_guard 并在真实库里执行
# ---------------------------------------------------------------------------
@needs_db
@pytest.mark.parametrize(
    "question, expected_chart",
    [
        ("上个月哪个城市单量最高？", "bar"),
        ("各城市平均运费对比", "bar"),
        ("按月份看营收趋势", "line"),
        ("拼车订单占比多少？", "pie"),
        ("华东区 Top 5 客户是谁？", "bar"),
        ("发往杭州最多的货主是谁？", "bar"),
        ("一共多少单", "number"),
        ("总营收", "number"),
        ("随便问一句", "table"),
    ],
)
def test_mock_sql_validates_and_executes(question, expected_chart):
    plan = mock_engine.build(question, today=TODAY)
    final_sql, err = sql_guard.validate_sql(plan["sql"])
    assert err is None, err
    columns, rows, qerr = sql_guard.run_query(final_sql)
    assert qerr is None, qerr
    assert len(rows) > 0
    assert plan["chart"]["type"] == expected_chart
    # chart 的 x / y 必须存在于真实返回的列里
    if expected_chart in ("bar", "line", "pie"):
        assert plan["chart"]["x"] in columns
        assert all(y in columns for y in plan["chart"]["y"])
    elif expected_chart == "number":
        assert plan["chart"]["x"] is None
        assert plan["chart"]["y"][0] in columns


@needs_db
def test_carpool_pie_labels_are_carpool_and_full_truck():
    plan = mock_engine.build("拼车订单占比多少？", today=TODAY)
    final_sql, err = sql_guard.validate_sql(plan["sql"])
    assert err is None
    columns, rows, qerr = sql_guard.run_query(final_sql)
    assert qerr is None
    labels = {r[0] for r in rows}
    assert labels == {"拼车", "整车"}
    total = sum(r[1] for r in rows)
    assert total == 200


@needs_db
def test_mock_answer_full_pipeline():
    result = mock_engine.answer("上个月哪个城市单量最高？", today=TODAY)
    assert "error" not in result
    assert result["rows"]
    assert result["summary"].startswith("上个月单量最高的城市是")
    assert result["chart"]["type"] == "bar"
