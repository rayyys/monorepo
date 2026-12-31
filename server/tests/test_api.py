"""FastAPI 冒烟测试：health / datasets / samples / ask / ask/stream，以及危险输入不炸。"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

SERVER_DIR = Path(__file__).resolve().parents[1]
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from app import db, llm, main  # noqa: E402
from app.main import app, mount_static  # noqa: E402

needs_db = pytest.mark.skipif(
    not db.DB_PATH.is_file(),
    reason="需要先运行 scripts/seed.py 生成 server/data/app.db",
)

SAMPLE_QUESTIONS = [
    "上个月哪个城市单量最高？",
    "各城市平均运费对比",
    "按月份看营收趋势",
    "拼车订单占比多少？",
    "华东区 Top 5 客户是谁？",
    "发往杭州最多的货主是谁？",
]
EXPECTED_CHART_TYPES = ["bar", "bar", "line", "pie", "bar", "bar"]


@pytest.fixture()
def client(monkeypatch):
    """清掉 LLM_API_KEY，保证测试稳定走 mock 模式。"""
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    return TestClient(app)


def parse_sse(text: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for block in text.replace("\r\n", "\n").split("\n\n"):
        if not block.strip():
            continue
        name, data = None, None
        for line in block.split("\n"):
            if line.startswith("event:"):
                name = line[len("event:") :].strip()
            elif line.startswith("data:"):
                data = json.loads(line[len("data:") :].strip())
        events.append((name, data))
    return events


# ---------------------------------------------------------------------------
# GET /api/health
# ---------------------------------------------------------------------------
def test_health(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["llm"] == "mock"
    assert body["db"] == "app.db"
    assert body["version"] == "0.1.0"


def test_health_reports_model_when_key_configured(client, monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    monkeypatch.setenv("LLM_MODEL", "deepseek-chat")
    body = client.get("/api/health").json()
    assert body["llm"] == "deepseek-chat"
    assert llm.is_llm_configured() is True


def test_cors_headers_for_vite_origins(client):
    for origin in ("http://localhost:5173", "http://127.0.0.1:5173"):
        resp = client.get("/api/health", headers={"Origin": origin})
        assert resp.headers.get("access-control-allow-origin") == origin
    resp = client.get("/api/health", headers={"Origin": "http://evil.example.com"})
    assert resp.headers.get("access-control-allow-origin") is None


# ---------------------------------------------------------------------------
# GET /api/datasets
# ---------------------------------------------------------------------------
@needs_db
def test_datasets(client):
    resp = client.get("/api/datasets")
    assert resp.status_code == 200
    datasets = resp.json()["datasets"]
    assert [d["table"] for d in datasets] == ["orders", "customers", "cities"]
    assert [d["label"] for d in datasets] == ["订单表", "客户表", "城市表"]
    assert [d["rows"] for d in datasets] == [200, 20, 30]
    assert datasets[0]["columns"] == [
        "order_id",
        "order_date",
        "customer_id",
        "origin_city",
        "dest_city",
        "cargo",
        "weight_kg",
        "is_carpool",
        "freight",
        "status",
    ]
    assert datasets[1]["columns"] == ["customer_id", "customer_name", "region", "level"]
    assert datasets[2]["columns"] == ["city", "region"]


@needs_db
def test_datasets_counts_are_realtime(client, tmp_path, monkeypatch):
    # 指向一个临时库：行数应实时反映库里的 count，而不是写死的 200
    temp = tmp_path / "mini.db"
    conn = sqlite3.connect(str(temp))
    conn.execute("CREATE TABLE orders (order_id TEXT)")
    conn.execute("CREATE TABLE customers (customer_id TEXT)")
    conn.execute("CREATE TABLE cities (city TEXT)")
    conn.executemany("INSERT INTO orders VALUES (?)", [("a",), ("b",), ("c",)])
    conn.commit()
    conn.close()
    monkeypatch.setattr(db, "DB_PATH", temp.resolve())

    datasets = client.get("/api/datasets").json()["datasets"]
    assert datasets[0]["rows"] == 3
    assert datasets[1]["rows"] == 0
    assert datasets[2]["rows"] == 0
    assert datasets[0]["columns"] == ["order_id"]


# ---------------------------------------------------------------------------
# GET /api/samples
# ---------------------------------------------------------------------------
def test_samples(client):
    resp = client.get("/api/samples")
    assert resp.status_code == 200
    assert resp.json() == {"samples": SAMPLE_QUESTIONS}


# ---------------------------------------------------------------------------
# POST /api/ask：6 条示例问题逐条冒烟
# ---------------------------------------------------------------------------
@needs_db
@pytest.mark.parametrize("index", range(len(SAMPLE_QUESTIONS)))
def test_ask_samples(client, index):
    question = SAMPLE_QUESTIONS[index]
    resp = client.post("/api/ask", json={"question": question})
    assert resp.status_code == 200
    body = resp.json()

    assert body["ok"] is True, body
    assert body["question"] == question
    assert isinstance(body["sql"], str) and body["sql"].upper().startswith("SELECT")
    assert "LIMIT" in body["sql"].upper()
    assert body["title"]
    assert body["columns"]
    assert isinstance(body["rows"], list) and len(body["rows"]) > 0
    assert body["row_count"] == len(body["rows"])
    assert body["summary"]
    assert body["source"] == "mock"
    assert isinstance(body["elapsed_ms"], int) and body["elapsed_ms"] >= 0
    assert "error" not in body

    chart = body["chart"]
    assert chart["type"] == EXPECTED_CHART_TYPES[index]
    assert chart["type"] in {"bar", "line", "pie", "table", "number"}
    if chart["type"] in {"bar", "line", "pie"}:
        assert chart["x"] in body["columns"]
        assert len(chart["y"]) >= 1
        assert all(y in body["columns"] for y in chart["y"])
    else:
        assert chart["x"] is None

    # 每一行都是 JSON 安全的基础类型
    for row in body["rows"]:
        assert len(row) == len(body["columns"])
        for value in row:
            assert value is None or isinstance(value, (str, int, float))


@needs_db
def test_ask_does_not_mutate_database(client):
    before = client.get("/api/datasets").json()["datasets"][0]["rows"]
    client.post("/api/ask", json={"question": "把表删了"})
    client.post("/api/ask", json={"question": "总营收"})
    after = client.get("/api/datasets").json()["datasets"][0]["rows"]
    assert before == after == 200


@needs_db
def test_ask_totals_and_fallback(client):
    body = client.post("/api/ask", json={"question": "一共多少单"}).json()
    assert body["ok"] is True
    assert body["chart"] == {"type": "number", "x": None, "y": ["order_count"]}
    assert body["rows"] == [[200]]
    assert "200" in body["summary"]

    body = client.post("/api/ask", json={"question": "总营收是多少"}).json()
    assert body["ok"] is True
    assert body["chart"]["type"] == "number"
    assert len(body["rows"]) == 1 and body["rows"][0][0] > 0

    body = client.post("/api/ask", json={"question": "你好，随便聊聊"}).json()
    assert body["ok"] is True
    assert body["chart"]["type"] == "table"
    assert body["chart"]["x"] is None
    assert "本地演示模式" in body["summary"]


@needs_db
def test_ask_with_history(client):
    history = [
        {"question": "上个月哪个城市单量最高？", "sql": "SELECT 1"},
        {"question": "那杭州呢", "sql": "SELECT 2"},
        {"question": "只看拼车", "sql": "SELECT 3"},
        {"question": "按月拆开", "sql": "SELECT 4"},
    ]
    resp = client.post("/api/ask", json={"question": "发往杭州最多的货主是谁？", "history": history})
    assert resp.status_code == 200
    assert resp.json()["ok"] is True

    # history 缺省 / 为 null 也可以
    assert client.post("/api/ask", json={"question": "总营收"}).json()["ok"] is True
    assert client.post("/api/ask", json={"question": "总营收", "history": None}).json()["ok"] is True
    assert client.post("/api/ask", json={"question": "总营收", "history": []}).json()["ok"] is True


@pytest.mark.parametrize("payload", [{}, {"question": ""}, {"question": "   "}, {"question": None}])
def test_ask_rejects_empty_question(client, payload):
    resp = client.post("/api/ask", json=payload)
    assert resp.status_code == 422


# ---------------------------------------------------------------------------
# 危险输入：不抛 500，返回人话错误
# ---------------------------------------------------------------------------
@needs_db
@pytest.mark.parametrize(
    "question",
    [
        "把表删了",
        "把 orders 表删掉",
        "DROP TABLE orders",
        "delete from orders where 1=1",
        "帮我清空数据库",
        "update orders set freight = 0",
        "; DROP TABLE orders; --",
    ],
)
def test_ask_dangerous_input_returns_friendly_error(client, question):
    resp = client.post("/api/ask", json={"question": question})
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is False
    assert body["error"]
    assert body["sql"] is None
    assert body["chart"] is None
    assert body["columns"] == []
    assert body["rows"] == []
    assert body["row_count"] == 0
    assert body["summary"] == ""
    assert body["source"] == "mock"
    assert isinstance(body["elapsed_ms"], int)


@needs_db
def test_dangerous_input_still_returns_200_via_stream(client):
    resp = client.post("/api/ask/stream", json={"question": "把表删了"})
    assert resp.status_code == 200
    events = parse_sse(resp.text)
    assert events == [("error", {"ok": False, "error": events[0][1]["error"]})]
    assert "只读" in events[0][1]["error"]


# ---------------------------------------------------------------------------
# POST /api/ask/stream（SSE）
# ---------------------------------------------------------------------------
@needs_db
def test_stream_emits_meta_delta_done(client):
    question = "上个月哪个城市单量最高？"
    with client.stream("POST", "/api/ask/stream", json={"question": question}) as resp:
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/event-stream")
        assert resp.headers["cache-control"] == "no-cache"
        assert resp.headers["x-accel-buffering"] == "no"
        text = "".join(resp.iter_text())

    events = parse_sse(text)
    names = [name for name, _ in events]
    assert names[0] == "meta"
    assert names[-1] == "done"
    assert "delta" in names
    assert names.count("delta") >= 2
    assert "error" not in names

    meta = events[0][1]
    assert meta["ok"] is True
    assert meta["question"] == question
    assert meta["source"] == "mock"
    assert meta["chart"]["type"] == "bar"
    assert meta["rows"] and meta["row_count"] == len(meta["rows"])
    assert isinstance(meta["elapsed_ms"], int)
    assert events[-1][1] == {"ok": True}

    deltas = [data["text"] for name, data in events if name == "delta"]
    assert all(1 <= len(t) <= 4 for t in deltas)  # mock 模式按 3~4 个字切块

    # delta 拼起来 == /api/ask 的完整 summary
    full = client.post("/api/ask", json={"question": question}).json()
    assert "".join(deltas) == full["summary"]
    assert meta["sql"] == full["sql"]


@needs_db
def test_stream_with_history(client):
    payload = {
        "question": "拼车订单占比多少？",
        "history": [{"question": "上个月哪个城市单量最高？", "sql": "SELECT 1"}],
    }
    with client.stream("POST", "/api/ask/stream", json=payload) as resp:
        text = "".join(resp.iter_text())
    events = parse_sse(text)
    assert events[0][0] == "meta"
    assert events[0][1]["chart"]["type"] == "pie"
    assert events[-1] == ("done", {"ok": True})


# ---------------------------------------------------------------------------
# 静态站点挂载（web/dist 存在才挂）
# ---------------------------------------------------------------------------
def test_mount_static_spa_fallback(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html>askdata-index</html>", encoding="utf-8")
    (dist / "assets").mkdir()
    (dist / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")

    mini = FastAPI()

    @mini.get("/api/ping")
    def ping():
        return {"pong": True}

    assert mount_static(mini, dist) is True
    c = TestClient(mini)
    assert c.get("/api/ping").json() == {"pong": True}
    assert "askdata-index" in c.get("/").text
    assert "askdata-index" in c.get("/orders/123").text  # 前端路由回退 index.html
    assert c.get("/assets/app.js").status_code == 200
    assert c.get("/api/not-exist").status_code == 404  # /api 下的未知路径不返回 HTML


def test_mount_static_skips_when_dist_missing(tmp_path):
    mini = FastAPI()
    assert mount_static(mini, tmp_path / "no-such-dist") is False


def test_api_routes_registered_before_static_mount():
    paths = {getattr(r, "path", "") for r in app.routes}
    assert {"/api/health", "/api/datasets", "/api/samples", "/api/ask", "/api/ask/stream"} <= paths
    # 当前仓库没有 web/dist 时不应挂载根路径
    if not (SERVER_DIR.parent / "web" / "dist" / "index.html").is_file():
        assert "/" not in paths
    _ = main  # 保持导入被使用


# ---------------------------------------------------------------------------
# LLM 模式编排（打桩 llm.chat_json / llm.chat_stream，不访问网络）
# ---------------------------------------------------------------------------
GOOD_PLAN = {
    "sql": "SELECT dest_city AS city, COUNT(*) AS order_count FROM orders GROUP BY dest_city ORDER BY order_count DESC LIMIT 5",
    "title": "各城市单量排行",
    "chart": {"type": "bar", "x": "city", "y": ["order_count"]},
}


def _stub_llm(monkeypatch, plans, summary_pieces=("杭州最多，", "共 25 单。")):
    """把 llm.chat_json 换成按顺序吐出 plans 的桩；记录每次调用的 user prompt。"""
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    monkeypatch.setenv("LLM_MODEL", "deepseek-chat")
    calls: list[dict] = []
    queue = list(plans)

    def fake_chat_json(system, user):
        calls.append({"system": system, "user": user})
        item = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(item, Exception):
            raise item
        return item

    def fake_chat_stream(system, user):
        calls.append({"system": system, "user": user, "stream": True})
        if isinstance(summary_pieces, Exception):
            raise summary_pieces
        for piece in summary_pieces:
            yield piece

    monkeypatch.setattr(llm, "chat_json", fake_chat_json)
    monkeypatch.setattr(llm, "chat_stream", fake_chat_stream)
    return calls


@needs_db
def test_llm_mode_happy_path(client, monkeypatch):
    calls = _stub_llm(monkeypatch, [GOOD_PLAN])
    body = client.post("/api/ask", json={"question": "哪个城市单量最高？"}).json()

    assert body["ok"] is True
    assert body["source"] == "deepseek-chat"
    assert body["sql"] == GOOD_PLAN["sql"]
    assert body["title"] == "各城市单量排行"
    assert body["chart"] == {"type": "bar", "x": "city", "y": ["order_count"]}
    assert body["columns"] == ["city", "order_count"]
    assert len(body["rows"]) == 5
    assert body["summary"] == "杭州最多，共 25 单。"

    # 第一次调用是生成计划，第二次是生成结论；提示词里带 schema / 样例 / 当前问题 / 结果
    plan_call, summary_call = calls
    assert "CREATE TABLE orders" in plan_call["system"]
    assert "华辰物流" in plan_call["system"] or "杭州" in plan_call["system"]  # 每表 3 行样例
    assert "哪个城市单量最高？" in plan_call["user"]
    assert "json" in plan_call["user"].lower()
    assert summary_call.get("stream") is True
    assert GOOD_PLAN["sql"] in summary_call["user"]
    assert body["rows"][0][0] in summary_call["user"]


@needs_db
def test_llm_mode_passes_recent_history_into_prompt(client, monkeypatch):
    calls = _stub_llm(monkeypatch, [GOOD_PLAN])
    history = [
        {"question": f"历史问题{i}", "sql": f"SELECT {i}"} for i in range(1, 6)
    ]
    client.post("/api/ask", json={"question": "那杭州呢？", "history": history})
    plan_user = calls[0]["user"]
    assert "历史问题1" not in plan_user  # 只带最近 3 轮
    assert "历史问题3" in plan_user and "历史问题4" in plan_user and "历史问题5" in plan_user
    assert "那杭州呢？" in plan_user


@needs_db
def test_llm_mode_retries_once_on_sql_error(client, monkeypatch):
    bad_plan = {"sql": "SELECT bad_col AS x FROM orders", "title": "坏 SQL", "chart": {"type": "bar", "x": "x", "y": ["x"]}}
    calls = _stub_llm(monkeypatch, [bad_plan, GOOD_PLAN])
    body = client.post("/api/ask", json={"question": "哪个城市单量最高？"}).json()

    assert body["ok"] is True
    assert body["sql"] == GOOD_PLAN["sql"]
    assert body["title"] == "各城市单量排行"
    # 1 次计划 + 1 次重写 + 1 次结论
    assert len(calls) == 3
    repair_user = calls[1]["user"]
    assert "bad_col" in repair_user
    assert "no such column" in repair_user
    assert "CREATE TABLE orders" in calls[1]["system"]  # schema 随 system 一起回传


@needs_db
def test_llm_mode_gives_up_after_one_retry(client, monkeypatch):
    bad_plan = {"sql": "SELECT bad_col AS x FROM orders", "title": "坏 SQL", "chart": {"type": "bar", "x": "x", "y": ["x"]}}
    calls = _stub_llm(monkeypatch, [bad_plan])
    body = client.post("/api/ask", json={"question": "哪个城市单量最高？"}).json()

    assert body["ok"] is False
    assert body["error"]
    assert "没查出来" in body["error"] or "失败" in body["error"]
    assert body["sql"] is None and body["rows"] == [] and body["chart"] is None
    assert body["source"] == "deepseek-chat"
    # 只重试 1 次：2 次 chat_json（初稿 + 重写），没有第三次
    assert len(calls) == 2


@needs_db
def test_llm_mode_guard_rejection_is_sent_back_for_rewrite(client, monkeypatch):
    evil_plan = {"sql": "DROP TABLE orders", "title": "删表", "chart": {"type": "table"}}
    calls = _stub_llm(monkeypatch, [evil_plan, GOOD_PLAN])
    body = client.post("/api/ask", json={"question": "哪个城市单量最高？"}).json()

    assert body["ok"] is True
    assert body["sql"] == GOOD_PLAN["sql"]
    assert len(calls) == 3
    assert "DROP TABLE orders" in calls[1]["user"]
    assert "安全校验" in calls[1]["user"]


@needs_db
def test_llm_mode_dangerous_sql_never_executes(client, monkeypatch):
    evil_plan = {"sql": "DROP TABLE orders", "title": "删表", "chart": {"type": "table"}}
    _stub_llm(monkeypatch, [evil_plan])
    body = client.post("/api/ask", json={"question": "删表"}).json()
    assert body["ok"] is False
    # 表还在
    assert client.get("/api/datasets").json()["datasets"][0]["rows"] == 200


@needs_db
def test_llm_mode_invalid_chart_degrades_to_table(client, monkeypatch):
    plan = dict(GOOD_PLAN, chart={"type": "radar", "x": "city", "y": ["order_count"]})
    _stub_llm(monkeypatch, [plan])
    body = client.post("/api/ask", json={"question": "哪个城市单量最高？"}).json()
    assert body["ok"] is True
    assert body["chart"] == {"type": "table", "x": None, "y": []}

    plan2 = dict(GOOD_PLAN, chart={"type": "bar", "x": "no_such_col", "y": ["order_count"]})
    _stub_llm(monkeypatch, [plan2])
    body2 = client.post("/api/ask", json={"question": "哪个城市单量最高？"}).json()
    assert body2["ok"] is True
    assert body2["chart"]["type"] == "table"

    plan3 = dict(GOOD_PLAN, chart={"type": "bar", "x": "city", "y": ["missing_y"]})
    _stub_llm(monkeypatch, [plan3])
    body3 = client.post("/api/ask", json={"question": "哪个城市单量最高？"}).json()
    assert body3["ok"] is True
    assert body3["chart"]["type"] == "table"

    plan4 = dict(GOOD_PLAN, chart=None)
    _stub_llm(monkeypatch, [plan4])
    body4 = client.post("/api/ask", json={"question": "哪个城市单量最高？"}).json()
    assert body4["ok"] is True
    assert body4["chart"]["type"] == "table"


@needs_db
def test_llm_mode_plan_call_failure_returns_friendly_error(client, monkeypatch):
    _stub_llm(monkeypatch, [RuntimeError("connection reset")])
    resp = client.post("/api/ask", json={"question": "哪个城市单量最高？"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is False
    assert "模型调用失败" in body["error"]
    assert body["sql"] is None
    assert body["source"] == "deepseek-chat"


@needs_db
def test_llm_mode_summary_failure_uses_fallback_text(client, monkeypatch):
    _stub_llm(monkeypatch, [GOOD_PLAN], summary_pieces=RuntimeError("stream broken"))
    body = client.post("/api/ask", json={"question": "哪个城市单量最高？"}).json()
    assert body["ok"] is True
    assert body["summary"] == "查询完成，共返回 5 行结果。"


@needs_db
def test_llm_mode_stream_forwards_model_deltas(client, monkeypatch):
    _stub_llm(monkeypatch, [GOOD_PLAN], summary_pieces=("杭州最多，", "共 25 单。"))
    with client.stream("POST", "/api/ask/stream", json={"question": "哪个城市单量最高？"}) as resp:
        assert resp.headers["content-type"].startswith("text/event-stream")
        text = "".join(resp.iter_text())
    events = parse_sse(text)
    assert [name for name, _ in events] == ["meta", "delta", "delta", "done"]
    assert events[0][1]["source"] == "deepseek-chat"
    assert events[0][1]["chart"]["type"] == "bar"
    assert [data["text"] for name, data in events if name == "delta"] == ["杭州最多，", "共 25 单。"]


@needs_db
def test_llm_mode_stream_plan_failure_emits_error_event(client, monkeypatch):
    _stub_llm(monkeypatch, [RuntimeError("timeout")])
    with client.stream("POST", "/api/ask/stream", json={"question": "哪个城市单量最高？"}) as resp:
        text = "".join(resp.iter_text())
    events = parse_sse(text)
    assert len(events) == 1
    assert events[0][0] == "error"
    assert events[0][1]["ok"] is False
    assert events[0][1]["error"]
